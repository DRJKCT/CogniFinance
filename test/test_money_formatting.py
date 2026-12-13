"""
test_money_formatting.py -- one money formatter, many callers.

JPY has no minor unit and KWD has three. The UI's code-suffix form, the tax
formatter's symbol form, Simple Mode's base-currency form and the native
per-account form must all come from the same rules.
"""
from decimal import Decimal as D

import currency
import simple_home_tab
import simple_theme
import tax_format
import ui_main


def test_a_currency_with_no_minor_unit_has_no_decimals():
    assert currency.format_money(D("1234.56"), "JPY") == "\u00a51,235"


def test_a_three_decimal_currency_keeps_three_decimals():
    assert currency.format_money(D("1.2345"), "KWD") == "KWD\u00a01.235"


def test_an_unknown_currency_falls_back_to_its_code():
    assert currency.format_money(D("10"), "ZMW") == "ZMW\u00a010.00"


def test_the_ui_code_suffix_form_is_unchanged():
    assert ui_main.format_money(D("1234.5"), "USD") == "1,234.50 USD"
    assert ui_main.format_money(D("1000"), "JPY") == "1,000 JPY"


def test_the_tax_formatter_uses_the_same_rules():
    assert tax_format.format_money(D("1234.5"), "JPY") == "\u00a51,235"
    assert tax_format.format_money(D("1234.5")) == "$1,234.50"


def test_simple_mode_uses_the_base_currency_and_can_be_told_another():
    assert simple_theme.fmt_money(D("1234.5")) == "$1,234.50"
    assert simple_theme.fmt_money(D("1234.5"), code="JPY") == "\u00a51,235"
    assert simple_theme.fmt_money(D("-3"), signed=True) == "-$3.00"
    assert simple_theme.fmt_money(D("3"), signed=True) == "+$3.00"


def test_native_amounts_use_the_currency_code_and_its_decimals():
    assert simple_home_tab._fmt_native(D("1000"), "JPY") == "1,000 JPY"
    assert simple_home_tab._fmt_native(D("-10"), "USD", signed=True) == "-10.00 USD"
    assert simple_home_tab._fmt_native(D("1.5"), "KWD", True) == "+1.500 KWD"
