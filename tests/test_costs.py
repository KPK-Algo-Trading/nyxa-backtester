import datetime as dt

import pytest

from nyxa_backtester.instruments.instrument import Instrument
from nyxa_backtester.instruments.registry import get_instrument
from nyxa_backtester.execution.costs import (
    commission_cost,
    slippage_cost,
    spread_cost,
    swap_cost,
    total_entry_exit_cost,
)


# ---------------------------------------------------------------------------
# spread_cost
# ---------------------------------------------------------------------------

def test_spread_cost_usd_quote_symbol():
    eur = get_instrument("EURUSD")
    # 18 points * point_size 0.00001 * contract_size 100_000 = 18.0 USD per lot
    assert spread_cost(eur, lots=1.0, spread_points=18) == pytest.approx(18.0)
    assert spread_cost(eur, lots=2.0, spread_points=18) == pytest.approx(36.0)


def test_spread_cost_usd_base_symbol_requires_price():
    jpy = get_instrument("USDJPY")
    with pytest.raises(ValueError):
        spread_cost(jpy, lots=1.0, spread_points=15)


def test_spread_cost_usd_base_symbol_with_price():
    jpy = get_instrument("USDJPY")
    # tick_value at 150.00 = 100/150 = 0.6667; 15 * 0.6667 = 10.0
    assert spread_cost(jpy, lots=1.0, spread_points=15, price=150.00) == pytest.approx(10.0, rel=1e-6)


def test_spread_cost_is_always_positive():
    eur = get_instrument("EURUSD")
    assert spread_cost(eur, lots=1.0, spread_points=18) > 0


# ---------------------------------------------------------------------------
# commission_cost
# ---------------------------------------------------------------------------

def test_commission_cost_scales_with_lots():
    eur = get_instrument("EURUSD")
    assert commission_cost(eur, lots=1.0) == pytest.approx(4.0)
    assert commission_cost(eur, lots=2.5) == pytest.approx(10.0)


def test_commission_cost_raises_when_unset():
    unset = Instrument(
        symbol="UNSET",
        digits=5,
        contract_size=100_000,
        commission_per_lot_round_trip=None,
        quote_currency_is_usd=True,
    )
    with pytest.raises(ValueError):
        commission_cost(unset, lots=1.0)


# ---------------------------------------------------------------------------
# swap_cost
# ---------------------------------------------------------------------------

WEDNESDAY = dt.date(2026, 9, 23)
MONDAY = dt.date(2026, 9, 21)


def test_swap_cost_applies_wednesday_triple_multiplier():
    eur = get_instrument("EURUSD")
    monday_swap = swap_cost(eur, lots=1.0, direction="long", date=MONDAY)
    wednesday_swap = swap_cost(eur, lots=1.0, direction="long", date=WEDNESDAY)
    # swap_long = -0.7 points; Monday multiplier 1x, Wednesday 3x
    assert monday_swap == pytest.approx(-0.7)
    assert wednesday_swap == pytest.approx(-2.1)


def test_swap_cost_long_vs_short_use_different_rates():
    eur = get_instrument("EURUSD")
    long_swap = swap_cost(eur, lots=1.0, direction="long", date=MONDAY)
    short_swap = swap_cost(eur, lots=1.0, direction="short", date=MONDAY)
    # swap_long=-0.7, swap_short=-1.0 -- genuinely different rates, not just sign-flipped
    assert long_swap == pytest.approx(-0.7)
    assert short_swap == pytest.approx(-1.0)


def test_swap_cost_is_signed_not_a_magnitude():
    eur = get_instrument("EURUSD")
    # Both EURUSD rates are negative (a cost) here, but the function itself
    # must not force a sign -- it returns whatever swap_long/short carries.
    assert swap_cost(eur, lots=1.0, direction="long", date=MONDAY) < 0


def test_swap_cost_usd_base_symbol_requires_price():
    jpy = get_instrument("USDJPY")
    with pytest.raises(ValueError):
        swap_cost(jpy, lots=1.0, direction="long", date=MONDAY)


def test_swap_cost_usd_base_symbol_with_price():
    jpy = get_instrument("USDJPY")
    # swap_short=-0.6 * 3x (Wed) = -1.8 points; tick_value at 150 = 0.6667
    # -1.8 * 0.6667 = -1.2
    result = swap_cost(jpy, lots=1.0, direction="short", date=WEDNESDAY, price=150.00)
    assert result == pytest.approx(-1.2, rel=1e-6)


def test_swap_cost_rejects_invalid_direction():
    eur = get_instrument("EURUSD")
    with pytest.raises(ValueError):
        swap_cost(eur, lots=1.0, direction="sideways", date=MONDAY)


# ---------------------------------------------------------------------------
# slippage_cost
# ---------------------------------------------------------------------------

def test_slippage_cost_usd_quote_symbol():
    eur = get_instrument("EURUSD")
    assert slippage_cost(eur, lots=1.0, slippage_points=2) == pytest.approx(2.0)


def test_slippage_cost_usd_base_symbol_with_price():
    jpy = get_instrument("USDJPY")
    # tick_value at 150 = 0.6667; 3 points * 0.6667 = 2.0
    assert slippage_cost(jpy, lots=1.0, slippage_points=3, price=150.00) == pytest.approx(2.0, rel=1e-6)


def test_slippage_cost_is_always_positive():
    eur = get_instrument("EURUSD")
    assert slippage_cost(eur, lots=1.0, slippage_points=2) > 0


# ---------------------------------------------------------------------------
# total_entry_exit_cost
# ---------------------------------------------------------------------------

def test_total_entry_exit_cost_sums_spread_commission_slippage():
    eur = get_instrument("EURUSD")
    result = total_entry_exit_cost(eur, lots=1.0, spread_points=18, slippage_points=2)
    # 18*1.0 (spread) + 4.0 (commission) + 2*1.0 (slippage) = 24.0
    assert result == pytest.approx(24.0)


def test_total_entry_exit_cost_excludes_swap():
    # Sanity check on the design itself: total_entry_exit_cost has no swap
    # parameter at all, so a caller can't accidentally double-count swap by
    # passing it in here as well as calling swap_cost() separately.
    import inspect
    from nyxa_backtester.execution.costs import total_entry_exit_cost as fn
    params = inspect.signature(fn).parameters
    assert "swap" not in " ".join(params.keys()).lower()


def test_total_entry_exit_cost_usd_base_symbol_with_price():
    jpy = get_instrument("USDJPY")
    result = total_entry_exit_cost(jpy, lots=1.0, spread_points=15, slippage_points=3, price=150.00)
    # spread: 15 * 0.6667 = 10.0, commission: 4.0, slippage: 3 * 0.6667 = 2.0
    assert result == pytest.approx(16.0, rel=1e-6)