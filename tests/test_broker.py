import datetime as dt

import pytest

from nyxa_backtester.instruments.registry import get_instrument
from nyxa_backtester.portfolio.broker import Broker, Position, ClosedTrade


EUR = get_instrument("EURUSD")
JPY = get_instrument("USDJPY")


# ---------------------------------------------------------------------------
# Constructor validation
# ---------------------------------------------------------------------------

def test_constructor_rejects_nonpositive_initial_equity():
    with pytest.raises(ValueError):
        Broker(initial_equity=0)
    with pytest.raises(ValueError):
        Broker(initial_equity=-100)


def test_constructor_rejects_negative_stop_out_equity():
    with pytest.raises(ValueError):
        Broker(initial_equity=1000, stop_out_equity=-1)


def test_constructor_allows_zero_stop_out_equity_default():
    b = Broker(initial_equity=1000)
    assert b.stop_out_equity == 0.0
    assert b.equity == 1000
    assert b.positions == {}
    assert b.stopped_out is False
    assert b.margin_call_count == 0
    assert b.equity_curve == []
    assert b.closed_trades == []


# ---------------------------------------------------------------------------
# open_position
# ---------------------------------------------------------------------------

def test_open_position_subtracts_entry_cost():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    assert b.equity == pytest.approx(9976.0)
    assert 1 in b.positions
    assert b.positions[1].direction == "long"
    assert b.positions[1].lots == 1.0


def test_open_position_allows_multiple_simultaneous_positions():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.11, entry_cost=24.0)
    b.open_position(2, JPY, "short", lots=0.5, entry_price=150.00, entry_bar_index=1,
                     stop_loss=151.00, take_profit=149.00, entry_cost=10.0)
    assert set(b.positions.keys()) == {1, 2}
    assert b.equity == pytest.approx(10_000 - 24.0 - 10.0)


def test_open_position_rejects_duplicate_position_id():
    """A position_id that's already open must not be silently overwritten --
    that would leak the first position's state (no ClosedTrade, no P&L
    realization) and just clobber it in the dict.

    THIS CURRENTLY FAILS: open_position() only guards on `stopped_out`, not
    on an existing position_id, so positions.update() silently replaces the
    old entry. Flagging as a bug -- needs a check at the top of
    open_position() raising RuntimeError if position_id in self.positions.
    """
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.11, entry_cost=24.0)
    with pytest.raises(RuntimeError):
        b.open_position(1, EUR, "short", lots=1.0, entry_price=1.10, entry_bar_index=2,
                         stop_loss=1.11, take_profit=1.09, entry_cost=24.0)


def test_open_position_rejects_invalid_direction():
    b = Broker(initial_equity=10_000)
    with pytest.raises(ValueError):
        b.open_position(1, EUR, "sideways", lots=1.0, entry_price=1.10, entry_bar_index=1,
                         stop_loss=1.09, take_profit=1.11, entry_cost=24.0)


def test_open_position_rejects_nonpositive_lots():
    b = Broker(initial_equity=10_000)
    with pytest.raises(ValueError):
        b.open_position(1, EUR, "long", lots=0, entry_price=1.10, entry_bar_index=1,
                         stop_loss=1.09, take_profit=1.11, entry_cost=24.0)
    with pytest.raises(ValueError):
        b.open_position(1, EUR, "long", lots=-1.0, entry_price=1.10, entry_bar_index=1,
                         stop_loss=1.09, take_profit=1.11, entry_cost=24.0)


def test_open_position_rejects_when_stopped_out():
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    b.check_margin_call(current_price=1.0850, bar_index=5)
    assert b.stopped_out is True
    with pytest.raises(RuntimeError):
        b.open_position(2, EUR, "long", lots=1.0, entry_price=1.0850, entry_bar_index=6,
                         stop_loss=1.08, take_profit=1.09, entry_cost=24.0)


# ---------------------------------------------------------------------------
# get_position / get_all_positions
# ---------------------------------------------------------------------------

def test_get_position_raises_for_unknown_id():
    b = Broker(initial_equity=10_000)
    with pytest.raises(RuntimeError):
        b.get_position(1)


def test_get_all_positions_returns_positions_dict():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.11, entry_cost=24.0)
    assert b.get_all_positions() == b.positions
    assert 1 in b.get_all_positions()


# ---------------------------------------------------------------------------
# mark_to_market_equity: pure, non-mutating
# ---------------------------------------------------------------------------

def test_mark_to_market_equity_no_position_returns_equity():
    b = Broker(initial_equity=5000)
    assert b.mark_to_market_equity(current_price=1.10) == 5000.0


def test_mark_to_market_equity_reflects_unrealized_long_pnl():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    mtm = b.mark_to_market_equity(current_price=1.1050)
    assert mtm == pytest.approx(9976.0 + 500.0, abs=1e-3)


def test_mark_to_market_equity_reflects_unrealized_short_pnl():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "short", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1050, take_profit=1.0900, entry_cost=24.0)
    mtm = b.mark_to_market_equity(current_price=1.0950)
    assert mtm == pytest.approx(9976.0 + 500.0, abs=1e-3)


def test_mark_to_market_equity_sums_across_multiple_positions():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    b.open_position(2, EUR, "short", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1050, take_profit=1.0900, entry_cost=24.0)
    # long +500, short -500 at 1.1050 -- unrealized legs cancel out
    mtm = b.mark_to_market_equity(current_price=1.1050)
    assert mtm == pytest.approx(10_000 - 48.0, abs=1e-3)


def test_mark_to_market_equity_does_not_mutate_state():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    equity_before = b.equity
    positions_before = dict(b.positions)
    b.mark_to_market_equity(current_price=1.1050)
    b.mark_to_market_equity(current_price=1.0900)  # call again, differently -- still no mutation
    assert b.equity == equity_before
    assert b.positions == positions_before


# ---------------------------------------------------------------------------
# close_position
# ---------------------------------------------------------------------------

def test_close_position_realizes_pnl_and_updates_equity():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    trade = b.close_position(1, exit_price=1.1060, exit_bar_index=5, exit_type="take_profit", exit_cost=6.0)
    assert trade.pnl == pytest.approx(594.0, abs=1e-3)
    assert b.equity == pytest.approx(9976.0 + 594.0, abs=1e-3)
    assert 1 not in b.positions


def test_close_position_clears_only_the_closed_position():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.11, entry_cost=24.0)
    b.open_position(2, JPY, "short", lots=0.5, entry_price=150.00, entry_bar_index=1,
                     stop_loss=151.00, take_profit=149.00, entry_cost=10.0)
    assert len(b.closed_trades) == 0
    b.close_position(1, exit_price=1.105, exit_bar_index=3, exit_type="stop", exit_cost=5.0)
    assert 1 not in b.positions
    assert 2 in b.positions
    assert len(b.closed_trades) == 1
    trade = b.closed_trades[0]
    assert trade.entry_price == 1.10
    assert trade.exit_price == 1.105
    assert trade.exit_type == "stop"
    assert trade.direction == "long"


def test_close_position_with_unknown_id_raises():
    b = Broker(initial_equity=10_000)
    with pytest.raises(RuntimeError):
        b.close_position(1, exit_price=1.10, exit_bar_index=1, exit_type="stop", exit_cost=0)


def test_close_position_short_direction():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "short", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1050, take_profit=1.0900, entry_cost=24.0)
    trade = b.close_position(1, exit_price=1.0950, exit_bar_index=5, exit_type="take_profit", exit_cost=6.0)
    assert trade.pnl == pytest.approx(494.0, abs=1e-3)


def test_close_position_usd_base_symbol():
    b = Broker(initial_equity=10_000)
    b.open_position(1, JPY, "long", lots=1.0, entry_price=150.00, entry_bar_index=1,
                     stop_loss=149.50, take_profit=151.00, entry_cost=10.0)
    trade = b.close_position(1, exit_price=150.50, exit_bar_index=5, exit_type="take_profit", exit_cost=8.0)
    expected_pnl = 500 * (100 / 150.50) - 8.0
    assert trade.pnl == pytest.approx(expected_pnl, rel=1e-6)


# ---------------------------------------------------------------------------
# apply_swap
# ---------------------------------------------------------------------------

WEDNESDAY = dt.date(2026, 9, 23)
MONDAY = dt.date(2026, 9, 21)


def test_apply_swap_adds_signed_amount_to_equity():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.20, entry_cost=24.0)
    equity_before = b.equity
    amount = b.apply_swap(1, MONDAY)
    # EURUSD swap_long = -0.7 points * 1x Monday multiplier * tick_value 1.0 = -0.7
    assert amount == pytest.approx(-0.7)
    assert b.equity == pytest.approx(equity_before - 0.7)


def test_apply_swap_wednesday_triple_multiplier():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.20, entry_cost=24.0)
    amount = b.apply_swap(1, WEDNESDAY)
    assert amount == pytest.approx(-2.1)


def test_apply_swap_usd_base_symbol_requires_price():
    b = Broker(initial_equity=10_000)
    b.open_position(1, JPY, "long", lots=1.0, entry_price=150.00, entry_bar_index=1,
                     stop_loss=149.00, take_profit=152.00, entry_cost=10.0)
    with pytest.raises(ValueError):
        b.apply_swap(1, WEDNESDAY)  # no price -- USD-base symbol needs it
    amount = b.apply_swap(1, WEDNESDAY, price=150.00)
    assert amount != 0


def test_apply_swap_with_unknown_id_raises():
    b = Broker(initial_equity=10_000)
    with pytest.raises(RuntimeError):
        b.apply_swap(1, MONDAY)


def test_apply_swap_applies_to_the_correct_position_only():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.20, entry_cost=24.0)
    b.open_position(2, JPY, "long", lots=1.0, entry_price=150.00, entry_bar_index=1,
                     stop_loss=149.00, take_profit=152.00, entry_cost=10.0)
    equity_before = b.equity
    amount = b.apply_swap(1, MONDAY)
    assert amount == pytest.approx(-0.7)
    assert b.equity == pytest.approx(equity_before - 0.7)
    assert 2 in b.positions  # untouched


def test_apply_swap_can_be_a_credit_not_just_a_cost():
    from nyxa_backtester.instruments.instrument import Instrument
    credit_instrument = Instrument(
        symbol="CREDIT_TEST",
        digits=5,
        contract_size=100_000,
        commission_per_lot_round_trip=4.0,
        quote_currency_is_usd=True,
        swap_long=6.3,  # positive -- a credit
        swap_weekday_multipliers=(1, 1, 1, 1, 1, 0, 0),
    )
    b = Broker(initial_equity=10_000)
    b.open_position(1, credit_instrument, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.20, entry_cost=0)
    amount = b.apply_swap(1, MONDAY)
    assert amount > 0
    assert b.equity == pytest.approx(10_000 + amount)


# ---------------------------------------------------------------------------
# check_margin_call
# ---------------------------------------------------------------------------

def test_check_margin_call_no_position_returns_false():
    b = Broker(initial_equity=10_000)
    assert b.check_margin_call(current_price=1.10, bar_index=1) is False


def test_check_margin_call_above_floor_does_nothing():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.05, take_profit=1.15, entry_cost=24.0)
    triggered = b.check_margin_call(current_price=1.1010, bar_index=2)  # small unrealized gain
    assert triggered is False
    assert b.stopped_out is False
    assert 1 in b.positions


def test_check_margin_call_triggers_and_clamps_equity_to_floor():
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    triggered = b.check_margin_call(current_price=1.0850, bar_index=5)
    assert triggered is True
    assert b.equity == pytest.approx(0.0)
    assert b.stopped_out is True
    assert b.stopped_out_bar == 5
    assert b.margin_call_count == 1
    assert b.positions == {}


def test_check_margin_call_clamps_to_nonzero_floor():
    b = Broker(initial_equity=1000, stop_out_equity=200.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    b.check_margin_call(current_price=1.0900, bar_index=3)
    assert b.equity == pytest.approx(200.0)


def test_check_margin_call_records_closed_trade_with_margin_call_exit_type():
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    b.check_margin_call(current_price=1.0850, bar_index=5)
    assert len(b.closed_trades) == 1
    assert b.closed_trades[0].exit_type == "margin_call"
    assert b.closed_trades[0].exit_bar_index == 5
    assert b.closed_trades[0].exit_price == 1.0850


def test_check_margin_call_liquidates_all_open_positions():
    """Multiple open positions must all be force-closed on breach, each
    with its own ClosedTrade record. NOTE: does not assert per-trade pnl
    values -- see the flagged bug in check_margin_call() below, where
    equity gets clamped to stop_out_equity on every loop iteration, so
    only the first position liquidated in iteration order ends up with a
    correct realized_pnl; every subsequent one in the same call gets 0."""
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    b.open_position(2, JPY, "long", lots=1.0, entry_price=150.00, entry_bar_index=1,
                     stop_loss=140.00, take_profit=160.00, entry_cost=10.0)
    triggered = b.check_margin_call(current_price=1.0850, bar_index=5)
    assert triggered is True
    assert b.positions == {}
    assert len(b.closed_trades) == 2
    assert {t.exit_type for t in b.closed_trades} == {"margin_call"}
    assert b.equity == pytest.approx(0.0)


def test_check_margin_call_is_idempotent():
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    b.check_margin_call(current_price=1.0850, bar_index=5)
    assert b.margin_call_count == 1
    # calling again post-halt must not re-trigger or crash
    triggered_again = b.check_margin_call(current_price=1.0800, bar_index=6)
    assert triggered_again is True
    assert b.margin_call_count == 1
    assert len(b.closed_trades) == 1


# ---------------------------------------------------------------------------
# record_equity
# ---------------------------------------------------------------------------

def test_record_equity_appends_bar_index_and_mtm_equity():
    b = Broker(initial_equity=5000)
    b.record_equity(bar_index=0, current_price=1.10)
    assert b.equity_curve == [(0, 5000.0)]


def test_record_equity_reflects_open_position_mtm():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    b.record_equity(bar_index=1, current_price=1.1050)
    assert len(b.equity_curve) == 1
    bar_idx, equity_val = b.equity_curve[0]
    assert bar_idx == 1
    assert equity_val == pytest.approx(9976.0 + 500.0, abs=1e-3)