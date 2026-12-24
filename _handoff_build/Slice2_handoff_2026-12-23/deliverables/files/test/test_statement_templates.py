"""Local AI Slice 2b-1: declarative statement templates (Component 5).

Covers ``statement_templates.py`` and its shipped data: schema validation (all
seven shipped files load and validate; every invalid shape raises
``TemplateError`` on an explicit directory), longest-token header binding,
the match order and filter rules (``bank=None`` vs a bank name,
``statement_type``, required/forbidden through the default vocabulary, the
date-format condition), the fail-safe shipped load (missing directory ->
``[]``, invalid shipped file skipped with a warning) vs the strict explicit
directory, ``config.statement_templates_dir`` (including the ``sys._MEIPASS``
branch), the packaging spec's ``datas`` entry and resource-path note, and the
``verify_dist`` seven-name/JSON bundle check.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

import config
import statement_templates
from statement_templates import (
    DATE_SHAPE_PATTERNS,
    DEFAULT_COLUMNS,
    LOGICAL_COLUMNS,
    Template,
    TemplateError,
    find_date_shapes,
    find_header_line,
    header_bindings,
    load_templates,
    match_template,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIPPED_DIR = REPO_ROOT / "statement_template_data" / "shipped"
SPEC_PATH = REPO_ROOT / "packaging" / "cognifinance.spec"
VERIFY_DIST_PATH = REPO_ROOT / "packaging" / "tools" / "verify_dist.py"

EXPECTED_SHIPPED_IDS = [
    # Named-bank templates first, by id; generic templates after, by id.
    "cibc_credit_card",
    "tangerine_bank",
    "tangerine_credit_card",
    "cr_dr_bank",
    "european_comma_bank",
    "generic_bank_columns",
    "generic_credit_card_columns",
]

# The Component 5 table, one row per shipped template (file == <id>.json).
SHIPPED_TABLE = {
    "cibc_credit_card": {
        "bank": "cibc", "statement_type": "credit_card",
        "title_markers": ["cibc credit card statement"],
        "required": ["date", "post_date", "description", "amount"],
        "forbidden": ["balance"],
        "date_formats": ["%b %d"],
        "sign_rule": "credit_card_charges", "account_type": "CREDIT_CARD",
        "currency": "CAD",
        "opening_balance": [], "closing_balance": [],
        "total": ["total purchases"],
    },
    "tangerine_bank": {
        "bank": "tangerine", "statement_type": "bank",
        "title_markers": ["tangerine bank statement"],
        "required": ["date", "description", "amount", "balance"],
        "forbidden": [],
        "date_formats": ["%d %b %Y"],
        "sign_rule": "balance_chain", "account_type": "BANK",
        "currency": "CAD",
        "opening_balance": ["opening balance"],
        "closing_balance": ["closing balance"],
        "total": [],
    },
    "tangerine_credit_card": {
        "bank": "tangerine", "statement_type": "credit_card",
        "title_markers": ["tangerine credit card statement"],
        "required": ["date", "post_date", "description", "amount"],
        "forbidden": ["balance"],
        "date_formats": ["%d-%b-%Y"],
        "sign_rule": "credit_card_charges", "account_type": "CREDIT_CARD",
        "currency": "CAD",
        "opening_balance": [], "closing_balance": [],
        "total": ["total purchases"],
    },
    "cr_dr_bank": {
        "bank": None, "statement_type": "bank",
        "title_markers": ["bank statement"],
        "required": ["date", "description", "amount"],
        "forbidden": ["balance"],
        "date_formats": ["%Y-%m-%d"],
        "sign_rule": "cr_dr", "account_type": "BANK", "currency": "CAD",
        "opening_balance": [], "closing_balance": [], "total": [],
    },
    "european_comma_bank": {
        "bank": None, "statement_type": "bank",
        "title_markers": ["bank statement"],
        "required": ["date", "description", "amount", "balance"],
        "forbidden": [],
        "date_formats": ["%d.%m.%Y"],
        "sign_rule": "balance_chain", "account_type": "BANK",
        "currency": "EUR",
        "opening_balance": ["opening balance"],
        "closing_balance": ["closing balance"], "total": [],
    },
    "generic_bank_columns": {
        "bank": None, "statement_type": "bank",
        "title_markers": ["bank statement"],
        "required": ["date", "description", "amount", "balance"],
        "forbidden": [],
        "date_formats": ["%Y-%m-%d"],
        "sign_rule": "balance_chain", "account_type": "BANK",
        "currency": "CAD",
        "opening_balance": ["opening balance"],
        "closing_balance": ["closing balance"], "total": [],
    },
    "generic_credit_card_columns": {
        "bank": None, "statement_type": "credit_card",
        "title_markers": ["credit card statement"],
        "required": ["date", "description", "amount"],
        "forbidden": ["balance"],
        "date_formats": ["%Y-%m-%d"],
        "sign_rule": "credit_card_charges", "account_type": "CREDIT_CARD",
        "currency": "CAD",
        "opening_balance": [], "closing_balance": [],
        "total": ["total purchases"],
    },
}

# Hand-written samples in the same line shape as ``read_text_sample`` returns.
CIBC_SAMPLE = "\n".join([
    "CIBC Credit Card Statement Trans date Post date Description Category Amount",
    "Nov 05 Nov 06 COFFEE Dining 20.00",
    "Nov 08 Nov 10 GROCERY Groceries 45.00",
    "Card number 1234",
    "Page 1 of 1",
])
TANGERINE_BANK_SAMPLE = "\n".join([
    "Tangerine Bank Statement",
    "Transaction Date Transaction Description Amount($) Balance($)",
    "Opening Balance 1,000.00",
    "05 Nov 2025 COFFEE SHOP 20.00 980.00",
    "Closing Balance 965.00",
])
TANGERINE_CREDIT_SAMPLE = "\n".join([
    "Tangerine Credit Card Statement",
    "Transaction Date Posted Date Description Category Amount",
    "05-Nov-2025 06-Nov-2025 COFFEE SHOP $20.00",
    "Total purchases $120.00",
])
GENERIC_BANK_SAMPLE = "\n".join([
    "Bank Statement",
    "Date Description Amount Balance",
    "Opening Balance 1,000.00",
    "2025-11-05 COFFEE SHOP 20.00 980.00",
    "Closing Balance 950.00",
])
GENERIC_CREDIT_SAMPLE = "\n".join([
    "Credit Card Statement",
    "Date Description Amount",
    "2025-11-05 COFFEE SHOP 20.00",
    "Total purchases 120.00",
])
EUROPEAN_SAMPLE = "\n".join([
    "Bank Statement",
    "Date Description Amount (EUR) Balance (EUR)",
    "Opening Balance 1.000,00",
    "05.11.2025 COFFEE SHOP 20,00 980,00",
])
CR_DR_SAMPLE = "\n".join([
    "Bank Statement",
    "Date Description Amount",
    "2025-11-05 COFFEE SHOP 20.00 DR",
])


def _base_template() -> dict:
    """A valid generic-bank template dict, independent of the shipped files."""
    return {
        "schema_version": 1,
        "id": "generic_bank_columns",
        "bank": None,
        "statement_type": "bank",
        "title_markers": ["bank statement"],
        "header": {
            "required": ["date", "description", "amount", "balance"],
            "forbidden": [],
        },
        "columns": {
            "date": ["date", "transaction date", "trans date"],
            "description": [
                "description", "transaction description", "details",
                "particulars", "memo",
            ],
            "amount": ["amount"],
            "balance": ["balance"],
            "ignored": ["category", "categories"],
        },
        "date_formats": ["%Y-%m-%d"],
        "amount_style": {
            "decimal": ".",
            "thousands": ",",
            "parentheses_negative": True,
            "currency_symbols": ["$"],
        },
        "sign_rule": "balance_chain",
        "account_type": "BANK",
        "currency": "CAD",
        "opening_balance": ["opening balance"],
        "closing_balance": ["closing balance"],
        "total": [],
    }


def _write_template(directory: Path, data: dict, name: str | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (name or f"{data.get('id', 'template')}.json")
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _expect_invalid(tmp_path, mutate, message_part: str | None = None):
    data = _base_template()
    mutate(data)
    directory = tmp_path / "bad_templates"
    _write_template(directory, data)
    with pytest.raises(TemplateError) as caught:
        load_templates(directory)
    if message_part is not None:
        assert message_part.lower() in str(caught.value).lower(), str(caught.value)
    return caught.value


# ===========================================================================
# schema validation: the seven shipped templates
# ===========================================================================

def test_all_seven_shipped_files_exist_and_load():
    files = sorted(path.name for path in SHIPPED_DIR.glob("*.json"))
    assert files == sorted(f"{template_id}.json" for template_id in SHIPPED_TABLE)

    templates = load_templates()
    assert [template.id for template in templates] == EXPECTED_SHIPPED_IDS
    assert all(isinstance(template, Template) for template in templates)
    assert {template.id for template in templates} == set(SHIPPED_TABLE)


@pytest.mark.parametrize("template_id", EXPECTED_SHIPPED_IDS)
def test_each_shipped_template_matches_the_component_5_table(template_id):
    templates = {template.id: template for template in load_templates()}
    template = templates[template_id]
    expected = SHIPPED_TABLE[template_id]
    assert template.schema_version == 1
    assert template.bank == expected["bank"]
    assert template.statement_type == expected["statement_type"]
    assert template.title_markers == tuple(expected["title_markers"])
    assert template.header["required"] == list(expected["required"])
    assert template.header["forbidden"] == list(expected["forbidden"])
    assert template.date_formats == tuple(expected["date_formats"])
    assert template.sign_rule == expected["sign_rule"]
    assert template.account_type == expected["account_type"]
    assert template.currency == expected["currency"]
    assert template.opening_balance == tuple(expected["opening_balance"])
    assert template.closing_balance == tuple(expected["closing_balance"])
    assert template.total == tuple(expected["total"])
    # Every required column is a key of the template's columns.
    for name in template.header["required"]:
        assert name in template.columns
    # Every column token list is non-empty; every logical name is in the
    # vocabulary.
    assert set(template.columns) <= set(LOGICAL_COLUMNS)
    for logical, tokens in template.columns.items():
        assert tokens, logical


def test_shipped_templates_cover_the_expected_columns_and_amount_styles():
    templates = {template.id: template for template in load_templates()}
    cibc = templates["cibc_credit_card"]
    assert cibc.columns == {
        "date": ("trans date", "transaction date", "date"),
        "post_date": ("post date", "posting date", "posted date"),
        "description": (
            "description", "transaction description", "details",
            "particulars", "memo"),
        "category": ("category", "categories"),
        "amount": ("amount",),
    }
    assert cibc.amount_style == {
        "decimal": ".", "thousands": ",", "parentheses_negative": True,
        "currency_symbols": ["$"],
    }
    tangerine_credit = templates["tangerine_credit_card"]
    assert tangerine_credit.columns["date"] == ("transaction date", "date")
    assert tangerine_credit.columns["post_date"] == (
        "posted date", "post date", "posting date")
    european = templates["european_comma_bank"]
    assert european.columns["date"] == ("date", "transaction date")
    assert european.amount_style == {
        "decimal": ",", "thousands": ".", "parentheses_negative": True,
        "currency_symbols": ["€"],
    }
    generic_credit = templates["generic_credit_card_columns"]
    assert generic_credit.columns["ignored"] == ("category", "categories")
    assert "balance" not in generic_credit.columns


def test_explicit_directory_loads_and_sorts_named_before_generic_then_by_id(tmp_path):
    directory = tmp_path / "templates"
    # Write in an order that would fail if the loader did not sort.
    for template_id in [
        "generic_credit_card_columns", "tangerine_credit_card",
        "generic_bank_columns", "cibc_credit_card", "tangerine_bank",
    ]:
        data = _base_template()
        data["id"] = template_id
        data["bank"] = SHIPPED_TABLE[template_id]["bank"]
        data["statement_type"] = SHIPPED_TABLE[template_id]["statement_type"]
        _write_template(directory, data)
    templates = load_templates(directory)
    assert [template.id for template in templates] == [
        "cibc_credit_card", "tangerine_bank", "tangerine_credit_card",
        "generic_bank_columns", "generic_credit_card_columns",
    ]


def test_explicit_directory_with_no_templates_returns_empty(tmp_path):
    directory = tmp_path / "empty"
    directory.mkdir()
    assert load_templates(directory) == []


# ===========================================================================
# schema validation: every invalid shape raises TemplateError
# ===========================================================================

def test_unknown_top_level_key_is_rejected(tmp_path):
    _expect_invalid(tmp_path, lambda d: d.update({"extra": 1}), "unknown")


def test_missing_required_key_is_rejected(tmp_path):
    def mutate(data):
        del data["sign_rule"]

    _expect_invalid(tmp_path, mutate, "sign_rule")


@pytest.mark.parametrize(
    "mutate, part",
    [
        (lambda d: d.update({"schema_version": 2}), "schema_version"),
        (lambda d: d.update({"schema_version": True}), "schema_version"),
        (lambda d: d.update({"id": ""}), "id"),
        (lambda d: d.update({"bank": 7}), "bank"),
        (lambda d: d.update({"statement_type": "savings"}), "statement_type"),
        (lambda d: d.update({"title_markers": []}), "title_markers"),
        (lambda d: d.update({"title_markers": [""]}), "title_markers"),
        (lambda d: d.update({"date_formats": []}), "date_formats"),
        (lambda d: d.update({"date_formats": ["%Q"]}), "date_formats"),
        (lambda d: d.update({"date_formats": ["%Y-%m-%d", 5]}), "date_formats"),
        (lambda d: d.update({"sign_rule": "debit_credit"}), "sign_rule"),
        (lambda d: d.update({"account_type": "SAVINGS"}), "account_type"),
        (lambda d: d.update({"currency": "cad"}), "currency"),
        (lambda d: d.update({"currency": "C$"}), "currency"),
    ],
)
def test_enum_and_type_errors(tmp_path, mutate, part):
    _expect_invalid(tmp_path, mutate, part)


@pytest.mark.parametrize(
    "mutate, part",
    [
        # header.required not in the vocabulary
        (lambda d: d["header"].update({"required": ["date", "credit"]}),
         "required"),
        # header.forbidden not in the vocabulary
        (lambda d: d["header"].update({"forbidden": ["credit"]}),
         "forbidden"),
        # required/forbidden overlap
        (lambda d: d["header"].update(
            {"required": ["date", "description", "amount", "balance"],
             "forbidden": ["balance"]}), "disjoint"),
        # required column missing from columns
        (lambda d: d["columns"].pop("balance"), "columns"),
        # empty required
        (lambda d: d["header"].update({"required": []}), "required"),
        # forbidden not a list
        (lambda d: d["header"].update({"forbidden": "balance"}), "forbidden"),
        # unknown header key
        (lambda d: d["header"].update({"other": []}), "header"),
    ],
)
def test_header_validation(tmp_path, mutate, part):
    _expect_invalid(tmp_path, mutate, part)


@pytest.mark.parametrize(
    "mutate, part",
    [
        (lambda d: d["columns"].update({"credit": ["credit"]}), "columns"),
        (lambda d: d["columns"].update({"date": []}), "columns"),
        (lambda d: d["columns"].update({"date": ["date", ""]}), "columns"),
        (lambda d: d.update({"columns": []}), "columns"),
    ],
)
def test_column_validation(tmp_path, mutate, part):
    _expect_invalid(tmp_path, mutate, part)


@pytest.mark.parametrize(
    "mutate, part",
    [
        (lambda d: d["amount_style"].update({"decimal": ";"}), "decimal"),
        (lambda d: d["amount_style"].update({"thousands": ";"}), "thousands"),
        (lambda d: d["amount_style"].update({"thousands": "."}), "thousands"),
        (lambda d: d["amount_style"].update({"parentheses_negative": "yes"}),
         "parentheses_negative"),
        (lambda d: d["amount_style"].update({"currency_symbols": "$"}),
         "currency_symbols"),
        (lambda d: d["amount_style"].update({"other": 1}), "amount_style"),
        (lambda d: d.pop("amount_style"), "amount_style"),
    ],
)
def test_amount_style_validation(tmp_path, mutate, part):
    _expect_invalid(tmp_path, mutate, part)


def test_total_tokens_require_a_sign_rule_that_can_compare_sums(tmp_path):
    # balance_chain has the balance trail as its oracle; a declared total is
    # not allowed there.
    _expect_invalid(tmp_path, lambda d: d.update({"total": ["total purchases"]}),
                    "total")
    # cr_dr and credit_card_charges may carry a total.
    for sign_rule in ("cr_dr", "credit_card_charges"):
        data = _base_template()
        data["id"] = f"total_{sign_rule}"
        data["sign_rule"] = sign_rule
        data["header"] = {
            "required": ["date", "description", "amount"], "forbidden": []}
        data["columns"] = {
            "date": ["date"], "description": ["description"],
            "amount": ["amount"],
        }
        data["date_formats"] = ["%Y-%m-%d"]
        data["opening_balance"] = []
        data["closing_balance"] = []
        data["total"] = ["total purchases"]
        directory = tmp_path / f"valid_total_{sign_rule}"
        _write_template(directory, data)
        assert [t.id for t in load_templates(directory)] == [data["id"]]


def test_malformed_and_non_object_json_raise_on_an_explicit_directory(tmp_path):
    directory = tmp_path / "malformed"
    directory.mkdir()
    (directory / "broken.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(TemplateError) as caught:
        load_templates(directory)
    assert "broken.json" in str(caught.value)

    array_dir = tmp_path / "array"
    array_dir.mkdir()
    (array_dir / "array.json").write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(TemplateError):
        load_templates(array_dir)


def test_missing_explicit_directory_raises_template_error(tmp_path):
    with pytest.raises(TemplateError):
        load_templates(tmp_path / "does_not_exist")


# ===========================================================================
# fail-safe shipped load vs strict explicit directory
# ===========================================================================

def test_shipped_load_with_missing_directory_returns_empty_and_warns(
        tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(
        config, "SHIPPED_STATEMENT_TEMPLATES_DIR", tmp_path / "missing")
    with caplog.at_level("WARNING", logger="statement_templates"):
        assert load_templates() == []
    assert any("missing" in record.getMessage().lower() or
               "not found" in record.getMessage().lower()
               for record in caplog.records)


def test_shipped_load_skips_an_invalid_file_with_a_warning(
        tmp_path, monkeypatch, caplog):
    directory = tmp_path / "shipped"
    directory.mkdir()
    valid_ids = []
    for template_id in EXPECTED_SHIPPED_IDS:
        data = _base_template()
        data["id"] = template_id
        data["bank"] = SHIPPED_TABLE[template_id]["bank"]
        data["statement_type"] = SHIPPED_TABLE[template_id]["statement_type"]
        _write_template(directory, data)
        valid_ids.append(template_id)
    (directory / "invalid.json").write_text("{not json", encoding="utf-8")
    bad = _base_template()
    bad["id"] = "bad_enum"
    bad["statement_type"] = "savings"
    _write_template(directory, bad)

    monkeypatch.setattr(config, "SHIPPED_STATEMENT_TEMPLATES_DIR", directory)
    with caplog.at_level("WARNING", logger="statement_templates"):
        templates = load_templates()
    # The valid templates are returned and the invalid ones are logged, not
    # raised: the shipped path never raises.
    assert sorted(template.id for template in templates) == sorted(valid_ids)
    messages = " ".join(record.getMessage() for record in caplog.records)
    assert "invalid.json" in messages
    assert "bad_enum.json" in messages

    # The same invalid file through an explicit directory raises.
    with pytest.raises(TemplateError):
        load_templates(directory)


def test_shipped_load_reads_the_real_repository_directory():
    monkeypatch_dir = config.SHIPPED_STATEMENT_TEMPLATES_DIR
    assert monkeypatch_dir == SHIPPED_DIR.resolve()
    assert [t.id for t in load_templates()] == EXPECTED_SHIPPED_IDS


# ===========================================================================
# longest-token-first header binding
# ===========================================================================

def _bound_words(bindings):
    words = {}
    for logical, spans in bindings.items():
        for start, end in spans:
            words.setdefault(logical, []).append((start, end))
    return words


def test_post_date_binds_before_generic_date():
    words = "Post date Description Amount".split()
    bindings, detected = header_bindings(words)
    assert bindings["post_date"] == [(0, 2)]
    assert "date" not in bindings
    assert "date" not in detected
    assert "post_date" in detected
    assert bindings["description"] == [(2, 3)]
    assert bindings["amount"] == [(3, 4)]


def test_transaction_date_and_trans_date_bind_to_date():
    bindings, detected = header_bindings(
        "Transaction Date Transaction Description Amount($) Balance($)".split())
    assert bindings["date"] == [(0, 2)]
    assert bindings["description"] == [(2, 4)]
    assert bindings["amount"] == [(4, 5)]
    assert bindings["balance"] == [(5, 6)]
    assert {"date", "description", "amount", "balance"} <= detected

    bindings, _detected = header_bindings("Trans date Amount".split())
    assert bindings["date"] == [(0, 2)]


def test_header_words_are_used_once_and_longest_token_wins():
    # "post date" consumes both words, so the generic "date" cannot bind them.
    bindings, detected = header_bindings("Date Post date Amount".split())
    assert bindings["date"] == [(0, 1)]
    assert bindings["post_date"] == [(1, 3)]
    assert bindings["amount"] == [(3, 4)]
    assert "date" in detected

    # "transaction description" beats the generic "description".
    bindings, _ = header_bindings(
        "Date Transaction Description Amount".split())
    assert bindings["description"] == [(1, 3)]


def test_currency_and_punctuation_markers_are_stripped_in_header_tokens():
    bindings, _ = header_bindings("Amount($) Balance($)".split())
    assert bindings["amount"] == [(0, 1)]
    assert bindings["balance"] == [(1, 2)]

    bindings, _ = header_bindings("Amount (EUR) Balance (EUR)".split())
    assert bindings["amount"] == [(0, 1)]
    assert bindings["balance"] == [(2, 3)]


def test_cibc_title_words_do_not_detect_a_column():
    # "Credit" is not a column token in the default vocabulary or in the CIBC
    # template; the title words must not bind.
    template = {t.id: t for t in load_templates()}["cibc_credit_card"]
    header_index, bindings, detected = find_header_line(
        CIBC_SAMPLE.splitlines(), template.columns)
    assert header_index == 0
    assert "credit" not in detected
    assert "credit" not in bindings
    assert "card" not in detected
    assert "statement" not in detected
    assert set(detected) >= {"date", "post_date", "description", "amount"}
    assert _bound_words(bindings)["date"] == [(4, 6)]
    assert _bound_words(bindings)["post_date"] == [(6, 8)]
    assert _bound_words(bindings)["description"] == [(8, 9)]
    assert _bound_words(bindings)["category"] == [(9, 10)]
    assert _bound_words(bindings)["amount"] == [(10, 11)]


def test_custom_template_token_is_detected_through_template_columns():
    # A token not in the default vocabulary ("amt") is still detected when the
    # template declares it.
    template = {t.id: t for t in load_templates()}["generic_bank_columns"]
    custom = copy.deepcopy(dict(template.columns))
    custom["amount"] = ("amt",)
    header_index, bindings, detected = find_header_line(
        ["Bank Statement", "Date Description Amt Balance", "2025-11-05 X 20.00 980.00"],
        custom)
    assert header_index == 1
    assert bindings["amount"] == [(2, 3)]
    assert "amount" in detected
    # The default vocabulary is still a union partner: "Amount" would be
    # detected for a template that only declares "amt".
    _index, bindings2, detected2 = find_header_line(
        ["Bank Statement", "Date Description Amount Balance", "2025-11-05 X 20.00 980.00"],
        custom)
    assert bindings2["amount"] == [(2, 3)]
    assert "amount" in detected2


def test_forbidden_is_detected_through_the_default_vocabulary():
    cr_dr = {t.id: t for t in load_templates()}["cr_dr_bank"]
    # "balance" is not in cr_dr_bank's columns, but the default vocabulary
    # detects it, so the forbidden column rejects this header.
    header_index, _bindings, detected = find_header_line(
        ["Bank Statement", "Date Description Amount Balance"], cr_dr.columns)
    assert header_index == 1
    assert "balance" in detected
    assert "balance" not in cr_dr.columns


def test_find_header_line_skips_title_lines_and_returns_none_without_a_header():
    header_index, _bindings, detected = find_header_line(
        TANGERINE_BANK_SAMPLE.splitlines())
    assert header_index == 1
    assert set(detected) >= {"date", "description", "amount", "balance"}
    assert find_header_line(["Statement", "2025-11-05 COFFEE SHOP 20.00 980.00"])[0] is None
    assert find_header_line([])[0] is None


def test_find_header_line_only_looks_at_the_first_15_non_empty_lines():
    lines = ["Statement"] + ["some prose line"] * 14
    lines.append("Date Description Amount Balance")
    assert find_header_line(lines)[0] is None
    lines_ok = ["Statement"] + ["some prose line"] * 13
    lines_ok.append("Date Description Amount Balance")
    assert find_header_line(lines_ok)[0] == 14


def test_date_shape_patterns_and_find_date_shapes():
    assert len(DATE_SHAPE_PATTERNS) == 4
    assert find_date_shapes("05-Nov-2025 06-Nov-2025 COFFEE") == [
        "05-Nov-2025", "06-Nov-2025"]
    assert find_date_shapes("Nov 05 Nov 06 COFFEE") == ["Nov 05", "Nov 06"]
    assert find_date_shapes("05 Nov 2025 COFFEE SHOP") == ["05 Nov 2025"]
    assert find_date_shapes("2025-11-05 COFFEE") == ["2025-11-05"]
    assert find_date_shapes("05.11.2025 COFFEE") == ["05.11.2025"]
    assert find_date_shapes("ORDER 5678") == []


# ===========================================================================
# match rules and order
# ===========================================================================

def _matched_id(sample, **kwargs):
    template = match_template(sample, **kwargs)
    return None if template is None else template.id


def test_bank_none_finds_each_named_bank_template():
    assert _matched_id(CIBC_SAMPLE) == "cibc_credit_card"
    assert _matched_id(TANGERINE_BANK_SAMPLE) == "tangerine_bank"
    assert _matched_id(TANGERINE_CREDIT_SAMPLE) == "tangerine_credit_card"
    assert _matched_id(CIBC_SAMPLE, bank=None, statement_type="auto") == "cibc_credit_card"


def test_bank_filter_skips_other_named_banks_but_keeps_generic_eligible():
    # A named bank that is not the sample's bank is skipped; the sample's own
    # template is still found.
    assert _matched_id(CIBC_SAMPLE, bank="cibc") == "cibc_credit_card"
    assert _matched_id(TANGERINE_BANK_SAMPLE, bank="tangerine") == "tangerine_bank"
    assert _matched_id(TANGERINE_CREDIT_SAMPLE, bank="tangerine") == "tangerine_credit_card"
    # Other named banks are filtered out: no generic template matches these
    # samples' dates/headers, so the result is None rather than a wrong bank.
    assert _matched_id(CIBC_SAMPLE, bank="tangerine") is None
    assert _matched_id(TANGERINE_BANK_SAMPLE, bank="cibc") is None
    assert _matched_id(TANGERINE_CREDIT_SAMPLE, bank="cibc") is None
    # Generic templates stay eligible when a bank is selected: a generic
    # credit-card sample still matches generic_credit_card_columns.
    assert _matched_id(GENERIC_CREDIT_SAMPLE, bank="cibc") == "generic_credit_card_columns"
    assert _matched_id(GENERIC_CREDIT_SAMPLE, bank="tangerine") == "generic_credit_card_columns"
    assert _matched_id(GENERIC_BANK_SAMPLE, bank="cibc") == "generic_bank_columns"


def test_statement_type_filter_when_not_auto():
    assert _matched_id(TANGERINE_CREDIT_SAMPLE, statement_type="credit_card") == (
        "tangerine_credit_card")
    assert _matched_id(TANGERINE_CREDIT_SAMPLE, statement_type="auto") == (
        "tangerine_credit_card")
    assert _matched_id(TANGERINE_CREDIT_SAMPLE, statement_type="bank") is None
    assert _matched_id(GENERIC_CREDIT_SAMPLE, statement_type="bank") is None
    assert _matched_id(GENERIC_CREDIT_SAMPLE, statement_type="credit_card") == (
        "generic_credit_card_columns")
    assert _matched_id(GENERIC_BANK_SAMPLE, statement_type="credit_card") is None
    assert _matched_id(GENERIC_BANK_SAMPLE, statement_type="bank") == (
        "generic_bank_columns")


def test_generic_templates_match_their_own_layouts():
    assert _matched_id(GENERIC_BANK_SAMPLE) == "generic_bank_columns"
    assert _matched_id(GENERIC_CREDIT_SAMPLE) == "generic_credit_card_columns"
    assert _matched_id(EUROPEAN_SAMPLE) == "european_comma_bank"
    assert _matched_id(CR_DR_SAMPLE) == "cr_dr_bank"


def test_cr_dr_does_not_match_a_balance_header():
    # A 2025-11-05 "Bank Statement" with a Balance column: cr_dr_bank forbids
    # balance and european_comma_bank does not parse %Y-%m-%d, so the generic
    # bank template wins.
    balance_sample = "\n".join([
        "Bank Statement",
        "Date Description Amount Balance",
        "2025-11-05 COFFEE SHOP 20.00 980.00",
    ])
    assert _matched_id(balance_sample) == "generic_bank_columns"
    # Same header and title, European date format: european_comma_bank wins.
    european_balance_sample = "\n".join([
        "Bank Statement",
        "Date Description Amount Balance",
        "05.11.2025 COFFEE SHOP 20,00 980,00",
    ])
    assert _matched_id(european_balance_sample) == "european_comma_bank"


def test_generic_credit_card_does_not_match_the_cibc_sample():
    # The CIBC sample has its own (named) template, which wins on bank=None.
    assert _matched_id(CIBC_SAMPLE) == "cibc_credit_card"
    # Even with a generic credit-card title, a CIBC-shaped header/date
    # (Nov 05, %b %d) does not satisfy the generic %Y-%m-%d condition.
    cibc_shaped = "\n".join([
        "Credit Card Statement",
        "Trans date Post date Description Category Amount",
        "Nov 05 Nov 06 COFFEE Dining 20.00",
    ])
    assert _matched_id(cibc_shaped) is None
    # The generic credit-card template needs its title marker too.
    titleless = "\n".join([
        "Statement",
        "Date Description Amount",
        "2025-11-05 COFFEE SHOP 20.00",
    ])
    assert _matched_id(titleless) is None


def test_date_format_condition_is_required():
    # Title/header/tokens all fit generic_bank_columns except the date format.
    wrong_date = "\n".join([
        "Bank Statement",
        "Date Description Amount Balance",
        "05 Nov 2025 COFFEE SHOP 20.00 980.00",
    ])
    assert _matched_id(wrong_date) is None

    # A CIBC-titled sample with a %Y-%m-%d date does not satisfy the CIBC
    # template ("%b %d"): the named CIBC template is tried first and rejected by
    # the date-format condition; the generic credit-card template (whose title
    # marker "credit card statement" is inside the CIBC title) is the fallback
    # and its %Y-%m-%d condition fits.  The important part is that the CIBC
    # template did NOT match an ISO-dated sample.
    cibc_wrong_date = "\n".join([
        "CIBC Credit Card Statement Trans date Post date Description Category Amount",
        "2025-11-05 2025-11-06 COFFEE Dining 20.00",
    ])
    assert _matched_id(cibc_wrong_date) == "generic_credit_card_columns"
    # With a title that is not a generic marker either, nothing matches.
    plain_wrong_date = "\n".join([
        "CIBC Statement Trans date Post date Description Category Amount",
        "2025-11-05 2025-11-06 COFFEE Dining 20.00",
    ])
    assert _matched_id(plain_wrong_date) is None

    # Title marker only, no header line: no match.
    no_header = "\n".join([
        "CIBC Credit Card Statement",
        "Nov 05 Nov 06 COFFEE Dining 20.00",
    ])
    assert _matched_id(no_header) is None


def test_missing_forbidden_column_is_enough_to_reject():
    # generic_credit_card_columns forbids balance: a date+description+amount
    # header with a Balance column only matches the bank template when the
    # date format fits, and never the credit-card one.
    sample = "\n".join([
        "Credit Card Statement",
        "Date Description Amount Balance",
        "2025-11-05 COFFEE SHOP 20.00 980.00",
    ])
    # generic_bank_columns title marker "bank statement" is absent; the
    # credit-card template forbids balance -> nothing matches.
    assert _matched_id(sample) is None


def test_empty_sample_matches_nothing():
    assert match_template("") is None
    assert match_template(None) is None
    assert match_template("   \n  ") is None


def test_first_match_in_sorted_order_wins():
    # A sample whose title matches two templates: cibc_credit_card (named,
    # first) and generic_credit_card_columns ("credit card statement").
    # Both could parse %Y-%m-%d; the named CIBC template is tried first, but
    # its required post_date is missing, so the generic one wins.
    sample = "\n".join([
        "CIBC credit card statement",
        "Date Description Amount",
        "2025-11-05 COFFEE SHOP 20.00",
    ])
    assert _matched_id(sample) == "generic_credit_card_columns"
    # Adding a post_date column and CIBC date makes the named template win.
    sample2 = "\n".join([
        "CIBC credit card statement",
        "Trans date Post date Description Amount",
        "Nov 05 Nov 06 COFFEE 20.00",
    ])
    assert _matched_id(sample2) == "cibc_credit_card"


# ===========================================================================
# config resolution, packaging spec and verify_dist
# ===========================================================================

def test_config_statement_templates_dir_dev_and_app_root(tmp_path):
    expected_repo = REPO_ROOT.resolve() / "statement_template_data" / "shipped"
    assert config.statement_templates_dir() == expected_repo
    assert config.SHIPPED_STATEMENT_TEMPLATES_DIR == expected_repo
    assert config.APP_ROOT == REPO_ROOT.resolve()
    assert config.statement_templates_dir(tmp_path) == (
        tmp_path / "statement_template_data" / "shipped")
    assert config.statement_templates_dir(str(tmp_path)) == (
        tmp_path / "statement_template_data" / "shipped")


def test_config_statement_templates_dir_meipass_branch(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert config.statement_templates_dir() == (
        tmp_path / "statement_template_data" / "shipped")
    # An explicit app_root still overrides the frozen path.
    other = tmp_path / "other"
    assert config.statement_templates_dir(other) == (
        other / "statement_template_data" / "shipped")


def test_spec_bundles_statement_template_data_and_updates_the_note():
    text = SPEC_PATH.read_text(encoding="utf-8")
    assert 'statement_template_data' in text
    assert '(str(REPO_ROOT / "statement_template_data"), "statement_template_data")' in text
    # The stale "no sys._MEIPASS helper is required" sentence is replaced by
    # the statement-template exception resolved through config.
    assert "config.SHIPPED_STATEMENT_TEMPLATES_DIR" in text
    assert "no ``sys._MEIPASS`` helper) is required" not in text


def _load_verify_dist():
    spec = importlib.util.spec_from_file_location(
        "cognifinance_verify_dist", VERIFY_DIST_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_internal(tmp_path, names, malformed=()):
    internal = tmp_path / "_internal"
    shipped = internal / "statement_template_data" / "shipped"
    shipped.mkdir(parents=True)
    for name in names:
        text = "{not json" if name in malformed else '{ "id": "x" }'
        (shipped / name).write_text(text, encoding="utf-8")
    return internal


def test_verify_dist_accepts_the_exact_seven_valid_files(tmp_path):
    verify_dist = _load_verify_dist()
    expected = verify_dist.EXPECTED_STATEMENT_TEMPLATE_FILES
    assert tuple(expected) == tuple(
        f"{template_id}.json" for template_id in SHIPPED_TABLE)
    internal = _fake_internal(tmp_path, expected)
    assert verify_dist.verify_statement_templates(internal) == []
    # And the bundle check uses the helper.
    source = VERIFY_DIST_PATH.read_text(encoding="utf-8")
    assert "verify_statement_templates(internal)" in source
    assert "import json" in source


def test_verify_dist_rejects_six_files_and_a_malformed_json(tmp_path):
    verify_dist = _load_verify_dist()
    expected = list(verify_dist.EXPECTED_STATEMENT_TEMPLATE_FILES)
    six = _fake_internal(tmp_path / "six", expected[:-1])
    problems = verify_dist.verify_statement_templates(six)
    assert problems
    assert any(expected[-1] in problem for problem in problems)

    malformed = _fake_internal(
        tmp_path / "malformed", expected, malformed={expected[2]})
    problems = verify_dist.verify_statement_templates(malformed)
    assert problems
    assert any("JSON" in problem and expected[2] in problem for problem in problems)

    # An extra file also fails the "exactly seven" check.
    extra = _fake_internal(tmp_path / "extra", expected + ["extra.json"])
    problems = verify_dist.verify_statement_templates(extra)
    assert problems
    assert any("extra.json" in problem for problem in problems)

    # A missing directory fails too.
    problems = verify_dist.verify_statement_templates(tmp_path / "none")
    assert problems


def test_verify_dist_check_uses_the_real_shipped_templates():
    verify_dist = _load_verify_dist()
    # The repository's own shipped directory passes the same check when laid
    # out as a fake _internal bundle.
    internal = verify_dist.REPO_ROOT / "_gate_tmp" / "slice2b" / "_unused"
    # Use the real files in place: copy them into a temp fake _internal.
    import tempfile

    with tempfile.TemporaryDirectory(prefix="verify_dist_real_") as temp_dir:
        root = Path(temp_dir)
        shipped = root / "statement_template_data" / "shipped"
        shipped.mkdir(parents=True)
        for path in SHIPPED_DIR.glob("*.json"):
            (shipped / path.name).write_text(
                path.read_text(encoding="utf-8"), encoding="utf-8")
        assert verify_dist.verify_statement_templates(root) == []
