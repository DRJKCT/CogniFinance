"""Local AI Slice 0: Qt-free row-source seam and source-span layer.

The seam exists so a future extractor (deterministic positional templates, or
a deferred local model) can produce rows behind one injectable interface while
the PDF importer keeps its current behaviour. These tests cover the span
validation/resolution rules, the deterministic delegation contract, the
model adapter's absent-by-default behaviour, and the thread integration
including the existing ``pdf_import.parse_statement_to_transactions``
monkeypatch seam.
"""
from decimal import Decimal as D

import pytest

import pdf_import
import row_source
from ledger import GeneralLedger
from row_source import (
    DeterministicRowSource,
    ModelRowSource,
    PageText,
    RowSource,
    RowSourceNotConfigured,
    SourceSpan,
    build_row_source,
)

DIAG = {"skipped_lines": [], "balance_mismatches": [], "unverified_count": 0}

PARSED_ROW = {
    "date": "2026-01-05",
    "description": "Shop",
    "amount": D("20.00"),
    "lines": [("Groceries", D("20.00"), D("0.00")),
              ("Checking Account", D("0.00"), D("20.00"))],
    "contra_account": "Checking Account",
}


def _fresh(path):
    gl = GeneralLedger(str(path), "00" * 32)
    assert gl.set_base_currency("CAD")[0]
    return gl


def _run_thread(thread):
    out = {}
    thread.finished_signal.connect(lambda n, r: out.update(n=n, review=r))
    thread.error_signal.connect(lambda m: out.update(error=m))
    thread.run()
    return out


class _FakeRowSource:
    """Minimal RowSource double that records how the thread called it."""

    def __init__(self, rows, diagnostics=None):
        self.rows = rows
        self.diagnostics = dict(DIAG) if diagnostics is None else diagnostics
        self.calls = []

    def parse(self, path, ledger, bank=None, statement_type="auto"):
        self.calls.append({
            "path": path,
            "ledger": ledger,
            "bank": bank,
            "statement_type": statement_type,
        })
        return self.rows, self.diagnostics


# ---------------------------------------------------------------------------
# Span layer: construction validation
# ---------------------------------------------------------------------------

def test_page_text_defaults_and_offsets():
    page = PageText(page=2, text="hello")
    assert page.page == 2
    assert page.text == "hello"
    assert page.start_offset == 0
    assert PageText(page=1, text="hello", start_offset=10).start_offset == 10


@pytest.mark.parametrize("kwargs", [
    {"page": -1, "text": "x"},
    {"page": 0, "text": "x", "start_offset": -1},
])
def test_page_text_rejects_negative_values(kwargs):
    with pytest.raises(ValueError):
        PageText(**kwargs)


def test_page_text_rejects_non_string_text():
    with pytest.raises(ValueError):
        PageText(page=0, text=None)


@pytest.mark.parametrize("args", [
    (-1, 0, 0),   # negative page
    (0, -1, 0),   # negative start
    (0, 0, -1),   # negative end
    (0, 4, 3),    # start after end
])
def test_source_span_rejects_invalid_ranges(args):
    with pytest.raises(ValueError):
        SourceSpan(*args)


def test_source_span_accepts_empty_and_zero_based_ranges():
    assert SourceSpan(page=0, start=0, end=0) == SourceSpan(0, 0, 0)


# ---------------------------------------------------------------------------
# Span layer: resolution
# ---------------------------------------------------------------------------

def test_span_resolves_substring_on_the_named_page():
    pages = [PageText(0, "alpha"), PageText(1, "beta gamma")]
    assert SourceSpan(page=1, start=5, end=10).resolve(pages) == "gamma"
    assert SourceSpan(page=0, start=0, end=5).resolve(pages) == "alpha"


def test_span_resolve_accepts_a_single_page():
    page = PageText(0, "alpha")
    assert SourceSpan(0, 0, 5).resolve(page) == "alpha"
    assert SourceSpan(0, 5, 5).resolve(page) == ""
    assert SourceSpan(0, 0, 0).resolve(page) == ""


@pytest.mark.parametrize("span", [
    SourceSpan(1, 0, 1),   # no such page
    SourceSpan(0, 0, 6),   # end past the page text
])
def test_span_resolve_raises_value_error(span):
    with pytest.raises(ValueError):
        span.resolve([PageText(0, "alpha")])


def test_span_resolve_rejects_non_page_entries():
    with pytest.raises(ValueError):
        SourceSpan(0, 0, 1).resolve(["alpha"])


# ---------------------------------------------------------------------------
# Deterministic source: delegation and contract preservation
# ---------------------------------------------------------------------------

def test_deterministic_source_passes_parser_contract_through_unchanged():
    rows = [{"description": "row"}]
    diagnostics = {"skipped_lines": [], "extra": "kept"}
    calls = {}

    def fake_parser(path, ledger, bank=None, statement_type="auto"):
        calls.update(path=path, ledger=ledger, bank=bank,
                     statement_type=statement_type)
        return rows, diagnostics

    source = DeterministicRowSource(parser=fake_parser)
    got_rows, got_diagnostics = source.parse(
        "statement.pdf", "GL", bank="cibc", statement_type="bank")

    assert got_rows is rows
    assert got_diagnostics is diagnostics
    assert calls == {"path": "statement.pdf", "ledger": "GL",
                     "bank": "cibc", "statement_type": "bank"}


def test_deterministic_source_defaults_bank_and_statement_type():
    calls = {}

    def fake_parser(path, ledger, bank=None, statement_type="auto"):
        calls.update(path=path, ledger=ledger, bank=bank,
                     statement_type=statement_type)
        return [], {}

    DeterministicRowSource(parser=fake_parser).parse("statement.pdf", "GL")
    assert calls == {"path": "statement.pdf", "ledger": "GL",
                     "bank": None, "statement_type": "auto"}


def test_deterministic_source_default_parser_is_the_module_seam(monkeypatch):
    sentinel = ([{"description": "row"}], {"skipped_lines": []})
    monkeypatch.setattr(row_source, "parse_statement_to_transactions",
                        lambda *args, **kwargs: sentinel)
    assert DeterministicRowSource().parse("statement.pdf", "GL") == sentinel


def test_deterministic_source_satisfies_the_row_source_protocol():
    assert isinstance(DeterministicRowSource(), RowSource)


# ---------------------------------------------------------------------------
# Model adapter and factory
# ---------------------------------------------------------------------------

def test_model_source_is_not_configured():
    with pytest.raises(RowSourceNotConfigured, match="not configured"):
        ModelRowSource().parse("statement.pdf", None)
    assert issubclass(RowSourceNotConfigured, RuntimeError)


def test_build_row_source_defaults_to_deterministic():
    assert isinstance(build_row_source(), DeterministicRowSource)
    assert isinstance(build_row_source("deterministic"), DeterministicRowSource)
    assert isinstance(build_row_source("DETERMINISTIC"), DeterministicRowSource)


def test_build_row_source_model_returns_the_absent_adapter():
    source = build_row_source("model")
    assert isinstance(source, ModelRowSource)
    with pytest.raises(RowSourceNotConfigured):
        source.parse("statement.pdf", None)


@pytest.mark.parametrize("mode", ["magic", "", "  ", None])
def test_build_row_source_unknown_mode_raises(mode):
    with pytest.raises(RowSourceNotConfigured):
        build_row_source(mode)


# ---------------------------------------------------------------------------
# PDFImportThread integration
# ---------------------------------------------------------------------------

def test_thread_uses_an_injected_row_source(tmp_path):
    gl = _fresh(tmp_path / "injected.db")
    path = tmp_path / "statement.pdf"
    path.write_bytes(b"%PDF-1.4 injected source")
    source = _FakeRowSource([dict(PARSED_ROW)])

    thread = pdf_import.PDFImportThread(
        [str(path)], gl, bank="CIBC", statement_type="credit_card",
        row_source=source)
    assert thread.row_source is source

    out = _run_thread(thread)
    assert "error" not in out, out
    assert out["n"] == 1
    assert len(gl.transactions) == 1

    assert len(source.calls) == 1
    call = source.calls[0]
    assert call["path"] == str(path)
    assert call["ledger"] is gl
    assert call["bank"] == "CIBC"
    assert call["statement_type"] == "credit_card"


def test_thread_default_source_keeps_the_monkeypatch_seam(tmp_path, monkeypatch):
    """Constructed before the patch: the default source must look the parser
    name up when it runs, exactly as the old direct call did."""
    gl = _fresh(tmp_path / "default.db")
    path = tmp_path / "statement.pdf"
    path.write_bytes(b"%PDF-1.4 default source")

    thread = pdf_import.PDFImportThread([str(path)], gl)
    assert isinstance(thread.row_source, DeterministicRowSource)

    monkeypatch.setattr(
        pdf_import, "parse_statement_to_transactions",
        lambda path, ledger, **kwargs: ([dict(PARSED_ROW)], dict(DIAG)))

    out = _run_thread(thread)
    assert "error" not in out, out
    assert out["n"] == 1
    assert len(gl.transactions) == 1


def test_thread_with_model_source_reports_error_and_posts_nothing(tmp_path):
    gl = _fresh(tmp_path / "model.db")
    path = tmp_path / "statement.pdf"
    path.write_bytes(b"%PDF-1.4 model source")

    thread = pdf_import.PDFImportThread(
        [str(path)], gl, row_source=build_row_source("model"))

    out = _run_thread(thread)
    assert "error" in out, out
    assert "not configured" in out["error"].lower()
    assert gl.transactions == []


def test_thread_rejects_a_row_source_without_parse():
    with pytest.raises(TypeError):
        pdf_import.PDFImportThread([], object(), row_source=object())
