"""Slice 3 #14: Simple tax currency and configured template directories."""
from decimal import Decimal as D
from types import SimpleNamespace

import config
import simple_tax_tab
import tax_tab
from simple_tax_tab import SimpleTaxTab


class _Fake:
    _money = SimpleTaxTab._money
    current_set = SimpleNamespace(currency="GBP")


def test_simple_tax_formats_with_the_loaded_currency():
    text = _Fake()._money(D("10.00"))
    assert "£" in text or "GBP" in text


def test_template_directories_follow_config():
    assert str(simple_tax_tab.SHIPPED_DIR).startswith(str(config.TAX_TEMPLATES_DIR))
    assert str(simple_tax_tab.USER_DIR).startswith(str(config.TAX_TEMPLATES_DIR))
    assert tax_tab.TAX_TEMPLATES_DIR == config.TAX_TEMPLATES_DIR
