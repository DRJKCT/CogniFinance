# tax_format.py
"""
tax_format.py ver 1.0
For CogniFinance ver 0.9.73

Currency and rounding helpers shared by the tax calculator and the UI.
Pure Python (no Qt): the UI passes in its locale's separators.

Why this exists: the calculator used to round everything half-up to cents
and the UI hard-coded "$" and two decimals. Neither holds globally --
JPY has no minor unit, KWD has three decimals, and several countries
truncate or round payable tax to whole currency units.
"""
from __future__ import annotations

from decimal import (
    Decimal, ROUND_DOWN, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_UP,
)
from typing import Optional

from currency import currency_decimals, format_money as _format_money

# Template `rounding.mode` -> Decimal rounding constant.
# "down" / "up" are toward / away from zero.
ROUNDING_MODES = {
    "half_up": ROUND_HALF_UP,
    "half_even": ROUND_HALF_EVEN,
    "down": ROUND_DOWN,
    "up": ROUND_UP,
}

def currency_minor_units(code: Optional[str]) -> int:
    """Number of decimal places for a currency (2 when None). One owner: currency.py."""
    return currency_decimals(code) if code else 2


def round_to_increment(value: Decimal, increment: Decimal, mode: str) -> Decimal:
    """Round value to a multiple of increment (e.g. 0.01, 1, 10) using mode."""
    steps = (value / increment).quantize(Decimal(1), rounding=ROUNDING_MODES[mode])
    return steps * increment


def format_money(
    amount,
    currency: Optional[str] = None,
    decimal_point: str = ".",
    group_separator: str = ",",
) -> str:
    """
    Format an amount for display. Delegates to currency.format_money, the one
    owner of the number; ``currency=None`` keeps the historical "$" look and
    the caller can pass its locale's separators.
    """
    return _format_money(
        amount,
        currency,
        decimal_point=decimal_point,
        group_separator=group_separator,
    )
