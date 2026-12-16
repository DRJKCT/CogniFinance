"""Slice 3 #14: Simple tax currency and configured template directories."""
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace

import config
import simple_tax_tab
import tax_parser
import tax_tab
from simple_tax_tab import SimpleTaxTab


class _Fake:
    _money = SimpleTaxTab._money
    current_set = SimpleNamespace(currency="GBP")


def test_simple_tax_formats_with_the_loaded_currency():
    text = _Fake()._money(D("10.00"))
    assert "£" in text or "GBP" in text


def test_the_configured_template_dirs_load_a_real_template():
    """The dirs the tax tabs point at must hold templates the parser can
    list and resolve -- not merely strings whose prefix matches config."""
    loader = tax_parser.TaxTemplateLoader(
        shipped_dir=str(simple_tax_tab.SHIPPED_DIR),
        user_dir=str(simple_tax_tab.USER_DIR),
        community_dir=str(simple_tax_tab.COMMUNITY_DIR),
    )

    listing = loader.list_available_templates()
    bases = [entry for entry in listing["accepted"]
             if entry["template_type"] == "jurisdiction_base"]
    assert bases, (
        f"no jurisdiction templates under {loader.shipped_dir}: {listing['skipped']}"
    )
    national = next(
        (entry for entry in bases
         if (entry.get("jurisdiction") or {}).get("level") == "national"),
        None,
    )
    assert national is not None, "no national template found in the configured dirs"

    resolved = loader.load_layers([national["template_id"]], [])
    base = resolved.federal_base
    assert base["template_id"] == national["template_id"]
    assert base["currency"] == national["currency"]
    assert base["tax_year"] == national["tax_year"]

    # Both tabs read the same configured root.
    assert Path(simple_tax_tab.SHIPPED_DIR) == config.TAX_TEMPLATES_DIR / "shipped"
    assert Path(tax_tab.SHIPPED_DIR) == config.TAX_TEMPLATES_DIR / "shipped"
