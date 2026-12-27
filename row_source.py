"""Qt-free row-source seam for statement import (Local AI Slice 0).

This module is deliberately free of Qt, ledger writes and model calls. It is
the injection point described in ``concepts_brief_local_ai.md`` (Slice 0):
the PDF importer asks a *row source* for parsed rows and diagnostics instead
of calling ``parser_integration.parse_statement_to_transactions`` directly.

The shipped default is :class:`DeterministicRowSource`, which delegates to the
existing deterministic parser and preserves its ``(rows, diagnostics)``
contract exactly. :class:`ModelRowSource` is the local-model adapter (Local AI
Slice 3a): unconfigured (no runtime, no config) its ``parse`` still raises
:class:`RowSourceNotConfigured` rather than inventing rows; configured it
lazily builds a :class:`model_runtime.ModelRuntime` and calls
``model_extract.extract_with_model`` (imported lazily, so the
``positional_extract`` -> ``row_source`` import order never cycles).
:func:`build_model_row_source` is the one factory for a configured source
(``None`` when the config is absent/invalid/disabled).

The :class:`PageText` / :class:`SourceSpan` pair is the span layer a future
extractor must return: a span selects source *characters*, never money. The
model may point at source text; the application still parses every digit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Protocol, runtime_checkable

from parser_integration import UnsupportedStatementError, parse_statement_to_transactions

__all__ = [
    "DeterministicRowSource",
    "ModelRowSource",
    "PageText",
    "RowParser",
    "RowSource",
    "RowSourceNotConfigured",
    "SourceSpan",
    "build_model_row_source",
    "build_row_source",
]


#: Callable shape of the existing statement parser: (path, ledger, bank,
#: statement_type) -> (rows, diagnostics). Keyword names mirror
#: :func:`parser_integration.parse_statement_to_transactions`.
RowParser = Callable[..., tuple[list[dict], dict]]


def _require_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    return value


def _require_non_negative(value: Any, name: str) -> int:
    value = _require_int(value, name)
    if value < 0:
        raise ValueError(f"{name} must be non-negative, got {value}")
    return value


@dataclass(frozen=True, slots=True)
class PageText:
    """Extracted text of one statement page, for span resolution.

    ``page`` is a zero-based page index (matching the PDF page the text came
    from). ``start_offset`` records where this page's text starts inside the
    concatenated document text; it is carried for callers that need a
    document-global position and is validated, but :meth:`SourceSpan.resolve`
    applies page-local offsets.
    """

    page: int
    text: str
    start_offset: int = 0

    def __post_init__(self) -> None:
        _require_non_negative(self.page, "page")
        if not isinstance(self.text, str):
            raise ValueError(f"text must be a string, got {type(self.text).__name__}")
        _require_non_negative(self.start_offset, "start_offset")


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """A half-open ``[start, end)`` character range on one statement page.

    A span selects source text only. It can never carry an amount or a
    description, so resolving one cannot alter what the ledger posts.
    """

    page: int
    start: int
    end: int

    def __post_init__(self) -> None:
        _require_non_negative(self.page, "page")
        _require_non_negative(self.start, "start")
        _require_non_negative(self.end, "end")
        if self.start > self.end:
            raise ValueError(
                f"start ({self.start}) must not be greater than end ({self.end})")

    def resolve(self, pages: Iterable[PageText] | PageText) -> str:
        """Return the source characters this span selects.

        ``pages`` is one :class:`PageText` or an iterable of them. The first
        page whose ``page`` matches is used, and ``start``/``end`` are offsets
        within that page's ``text``. Raises :class:`ValueError` when the page
        is not present or when the span runs past the end of its text.
        """
        if isinstance(pages, PageText):
            candidates: Iterable[PageText] = (pages,)
        else:
            candidates = pages

        match: PageText | None = None
        for page in candidates:
            if not isinstance(page, PageText):
                raise ValueError(
                    "pages must contain PageText instances, got "
                    f"{type(page).__name__}")
            if page.page == self.page:
                match = page
                break

        if match is None:
            raise ValueError(f"no page {self.page} among the supplied pages")
        if self.end > len(match.text):
            raise ValueError(
                f"span end {self.end} is past the end of page {self.page} "
                f"(text length {len(match.text)})")
        return match.text[self.start:self.end]


@runtime_checkable
class RowSource(Protocol):
    """Produces parsed statement rows plus diagnostics for one file.

    The contract is exactly the existing parser contract: ``parse`` returns
    ``(rows, diagnostics)`` where rows are ledger-ready import lines. A source
    is read-only and performs no ledger writes.
    """

    def parse(
        self,
        path: str,
        ledger: Any,
        bank: str | None = None,
        statement_type: str = "auto",
    ) -> tuple[list[dict], dict]:
        """Return ``(rows, diagnostics)`` for the statement at ``path``."""
        ...


class RowSourceNotConfigured(RuntimeError):
    """A requested row source exists but is not usable in this build."""


class DeterministicRowSource:
    """Row source backed by the shipped deterministic statement parser.

    ``parser`` is injectable for tests. When omitted, :meth:`parse` looks up
    :func:`parser_integration.parse_statement_to_transactions` at call time,
    so a monkeypatched module attribute is honoured. The parser's
    ``(rows, diagnostics)`` return value is passed through unchanged.
    """

    #: Producer identity recorded on ``FileRecord.producer`` when the parser's
    #: diagnostics carry no ``producer`` key (Local AI Slice 2b-1).  The
    #: parser's ``(rows, diagnostics)`` return value is passed through
    #: unchanged.
    producer_name = "deterministic"

    def __init__(self, parser: RowParser | None = None):
        self._parser = parser

    @property
    def parser(self) -> RowParser:
        return self._parser or parse_statement_to_transactions

    def parse(
        self,
        path: str,
        ledger: Any,
        bank: str | None = None,
        statement_type: str = "auto",
    ) -> tuple[list[dict], dict]:
        rows, diagnostics = self.parser(
            path, ledger, bank=bank, statement_type=statement_type)
        return rows, diagnostics


class ModelRowSource:
    """Local-model row source (Local AI Slice 3a; replaces the Slice 0 placeholder).

    Unconfigured (no ``runtime`` and no ``config``) it raises
    :class:`RowSourceNotConfigured` with a message that keeps the Slice 0
    "not configured" contract, so ``build_row_source("model")`` still returns
    the absent adapter.  Configured, :meth:`parse` lazily builds a
    :class:`model_runtime.ModelRuntime` on first use (the child itself starts
    on the first request), calls
    :func:`model_extract.extract_with_model`, and maps a
    :class:`model_runtime.ModelFailure` to
    ``UnsupportedStatementError(error.message, code=error.code)`` so the
    chain's per-file failure carries the ``MODEL_*`` code and the one
    user-visible message; a model failure is never a ``LAYOUT_UNRESOLVED``.

    ``last_diagnostics`` is the ``(rows, diagnostics)`` pair of the last parse
    (on a failure: ``([], diagnostics)`` with the model timing/memory attached
    by ``extract_with_model``); the harness is its only reader.  Two
    consecutive start failures disable the source for the remainder of the run:
    later ``parse`` calls raise ``MODEL_UNAVAILABLE`` without spawning (a
    start failure is a runtime failure whose ``last_failure_phase`` is
    ``"start"``; a request failure or a success resets the counter).  ``close``
    kills the child and resets the runtime state.
    """

    producer_name = "model"

    def __init__(self, runtime=None, config=None, cancel=None, notify=None):
        self._runtime = runtime
        self._config = config
        self._cancel = cancel
        self._notify = notify
        self.last_diagnostics: tuple[list[dict], dict] | None = None
        self.disabled = False
        self._disabled = False
        self._start_failures = 0
        self.model_name = getattr(runtime, "model_id", None) or "local-model"

    @property
    def runtime(self):
        """The underlying runtime, built lazily from ``config`` on first use."""
        return self._runtime

    def _get_runtime(self):
        if self._runtime is None:
            if self._config is None:  # pragma: no cover - guarded by parse
                raise RowSourceNotConfigured(
                    "Model row source is not configured: no local model "
                    "runtime or config was supplied.")
            from model_runtime import ModelRuntime

            self._runtime = ModelRuntime(
                self._config, cancel=self._cancel, notify=self._notify)
        return self._runtime

    def _notify_stage(self, message: str) -> None:
        if self._notify is None:
            return
        try:
            self._notify(message)
        except Exception:
            pass

    def parse(
        self,
        path: str,
        ledger: Any,
        bank: str | None = None,
        statement_type: str = "auto",
    ) -> tuple[list[dict], dict]:
        self.last_diagnostics = None
        if self._runtime is None and self._config is None:
            raise RowSourceNotConfigured(
                "Model row source is not configured: this build ships no local "
                "model, so no extraction can run. Use the deterministic row "
                "source instead."
            )
        # Lazy imports: positional_extract imports row_source at module import,
        # so model_extract/model_runtime are never imported at row_source import
        # time (no import cycle).
        import model_extract
        from model_runtime import MODEL_MESSAGES, ModelFailure

        if self._disabled or self.disabled:
            raise UnsupportedStatementError(
                MODEL_MESSAGES["MODEL_UNAVAILABLE"],
                code="MODEL_UNAVAILABLE")
        runtime = self._get_runtime()
        # "Checking local model…" is emitted before a start is needed (the
        # "Loading local model…" / "Reading <file>…" stages are emitted by the
        # runtime and extract_with_model).
        if getattr(runtime, "state", None) != "ready":
            self._notify_stage("Checking local model…")
        try:
            rows, diagnostics = model_extract.extract_with_model(
                path, ledger, runtime, bank=bank,
                statement_type=statement_type, cancel=self._cancel,
                notify=self._notify)
        except ModelFailure as error:
            diagnostics = getattr(error, "diagnostics", None)
            self.last_diagnostics = (
                ([], diagnostics) if isinstance(diagnostics, dict) else None)
            phase = getattr(runtime, "last_failure_phase", None)
            if phase == "start":
                self._start_failures += 1
                if self._start_failures >= 2:
                    self._disabled = True
                    self.disabled = True
            elif phase == "request":
                self._start_failures = 0
            # phase "cancel": the run is stopping; leave the counter unchanged.
            message = getattr(error, "message", None) or MODEL_MESSAGES.get(
                error.code, str(error))
            raise UnsupportedStatementError(message, code=error.code) from error
        self._start_failures = 0
        self.last_diagnostics = (rows, diagnostics)
        return rows, diagnostics

    def close(self) -> None:
        """Kill the child and reset the runtime state; idempotent."""
        runtime = self._runtime
        self._runtime = None
        if runtime is not None:
            close = getattr(runtime, "close", None)
            if callable(close):
                close()


def build_model_row_source(config_path=None, cancel=None, notify=None):
    """Build a configured :class:`ModelRowSource`, or ``None`` when disabled.

    The one home of this factory (Local AI Slice 3a, Component 3): reads
    ``config.LOCAL_AI_CONFIG_PATH`` through the module attribute when
    ``config_path`` is ``None``; a missing, disabled, unparseable, malformed or
    in-repo config yields ``None`` (the model is absent and the app behaves as
    today).  ``model_extract``/``model_runtime`` are imported lazily so the
    positional/row-source import order never cycles.
    """
    from model_runtime import load_local_model_config

    cfg = load_local_model_config(config_path)
    if cfg is None:
        return None
    return ModelRowSource(config=cfg, cancel=cancel, notify=notify)


def build_row_source(mode: str = "deterministic") -> RowSource:
    """Return the row source for ``mode``.

    ``"deterministic"`` (the default) is the shipped parser path. ``"model"``
    returns the Slice 3 adapter, whose ``parse`` honestly raises
    :class:`RowSourceNotConfigured` because no model is bundled. Any other
    mode raises the same error instead of guessing a producer.
    """
    if not isinstance(mode, str):
        raise RowSourceNotConfigured(f"Unknown row source mode: {mode!r}")

    normalized = mode.strip().lower()
    if normalized == "deterministic":
        return DeterministicRowSource()
    if normalized == "model":
        return ModelRowSource()
    raise RowSourceNotConfigured(
        f"Unknown row source mode: {mode!r}. "
        "Supported modes: 'deterministic', 'model'.")
