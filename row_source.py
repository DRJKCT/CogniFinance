"""Qt-free row-source seam for statement import (Local AI Slice 0).

This module is deliberately free of Qt, ledger writes and model calls. It is
the injection point described in ``concepts_brief_local_ai.md`` (Slice 0):
the PDF importer asks a *row source* for parsed rows and diagnostics instead
of calling ``parser_integration.parse_statement_to_transactions`` directly.

The shipped default is :class:`DeterministicRowSource`, which delegates to the
existing deterministic parser and preserves its ``(rows, diagnostics)``
contract exactly. :class:`ModelRowSource` is the absent-by-default adapter for
a future local-model extractor: until one is configured its ``parse`` raises
:class:`RowSourceNotConfigured` rather than inventing rows.

The :class:`PageText` / :class:`SourceSpan` pair is the span layer a future
extractor must return: a span selects source *characters*, never money. The
model may point at source text; the application still parses every digit.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Protocol, runtime_checkable

from parser_integration import parse_statement_to_transactions

__all__ = [
    "DeterministicRowSource",
    "ModelRowSource",
    "PageText",
    "RowParser",
    "RowSource",
    "RowSourceNotConfigured",
    "SourceSpan",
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
    """Absent-by-default adapter for the deferred local-model extractor.

    Slice 0 ships the seam only: no model, no weights, no inference. Calling
    :meth:`parse` therefore raises :class:`RowSourceNotConfigured` with one
    clear message; it never fabricates rows and never touches the ledger.
    """

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name

    def parse(
        self,
        path: str,
        ledger: Any,
        bank: str | None = None,
        statement_type: str = "auto",
    ) -> tuple[list[dict], dict]:
        raise RowSourceNotConfigured(
            "Model row source is not configured: this build ships no local "
            "model, so no extraction can run. Use the deterministic row "
            "source instead."
        )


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
