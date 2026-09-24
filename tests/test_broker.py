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


def test_open_position_stores_entry_cost_and_zero_swap_on_position():
    """The trade record can only be net of entry cost and swaps if the
    Position carries them until it closes."""
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    pos = b.positions[1]
    assert isinstance(pos, Position)
    assert pos.entry_cost == pytest.approx(24.0)
    assert pos.swap_costs == 0.0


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
    realization) and just clobber it in the dict."""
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
    b.check_margin_call({EUR.symbol: 1.0850}, bar_index=5)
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
# mark_to_market_equity: pure, non-mutating, account-wide
# ---------------------------------------------------------------------------

def test_mark_to_market_equity_no_position_returns_equity():
    b = Broker(initial_equity=5000)
    assert b.mark_to_market_equity({}) == 5000.0


def test_mark_to_market_equity_reflects_unrealized_long_pnl():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    mtm = b.mark_to_market_equity({EUR.symbol: 1.1050})
    assert mtm == pytest.approx(9976.0 + 500.0, abs=1e-3)


def test_mark_to_market_equity_reflects_unrealized_short_pnl():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "short", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1050, take_profit=1.0900, entry_cost=24.0)
    mtm = b.mark_to_market_equity({EUR.symbol: 1.0950})
    assert mtm == pytest.approx(9976.0 + 500.0, abs=1e-3)


def test_mark_to_market_equity_sums_across_multiple_positions_same_instrument():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    b.open_position(2, EUR, "short", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1050, take_profit=1.0900, entry_cost=24.0)
    # long +500, short -500 at 1.1050 -- unrealized legs cancel out
    mtm = b.mark_to_market_equity({EUR.symbol: 1.1050})
    assert mtm == pytest.approx(10_000 - 48.0, abs=1e-3)


def test_mark_to_market_equity_sums_across_multiple_instruments():
    """The whole point of the current_prices dict: a EURUSD position and a
    USDJPY position open at once must each be valued at their OWN price,
    not one shared scalar."""
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    b.open_position(2, JPY, "long", lots=1.0, entry_price=150.00, entry_bar_index=1,
                     stop_loss=149.00, take_profit=152.00, entry_cost=10.0)
    eur_pos, jpy_pos = b.get_position(1), b.get_position(2)
    eur_price, jpy_price = 1.1050, 150.50
    expected_eur_pnl = eur_pos.instrument.pnl_for_move(eur_price - eur_pos.entry_price, eur_pos.lots, price=eur_price)
    expected_jpy_pnl = jpy_pos.instrument.pnl_for_move(jpy_price - jpy_pos.entry_price, jpy_pos.lots, price=jpy_price)

    mtm = b.mark_to_market_equity({EUR.symbol: eur_price, JPY.symbol: jpy_price})
    assert mtm == pytest.approx(10_000 - 24.0 - 10.0 + expected_eur_pnl + expected_jpy_pnl)


def test_mark_to_market_equity_raises_if_price_missing_for_open_position():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.11, entry_cost=24.0)
    b.open_position(2, JPY, "long", lots=1.0, entry_price=150.00, entry_bar_index=1,
                     stop_loss=149.00, take_profit=152.00, entry_cost=10.0)
    with pytest.raises(KeyError):
        b.mark_to_market_equity({EUR.symbol: 1.11})  # JPY price missing


def test_mark_to_market_equity_does_not_mutate_state():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    equity_before = b.equity
    positions_before = dict(b.positions)
    b.mark_to_market_equity({EUR.symbol: 1.1050})
    b.mark_to_market_equity({EUR.symbol: 1.0900})  # call again, differently -- still no mutation
    assert b.equity == equity_before
    assert b.positions == positions_before


# ---------------------------------------------------------------------------
# close_position
# ---------------------------------------------------------------------------

def test_close_position_realizes_pnl_and_updates_equity():
    """ClosedTrade.pnl is NET of entry cost and exit cost:
    600 gross - 6 exit - 24 entry = 570. Equity already had the 24 entry
    cost deducted at open, so it only takes gross - exit_cost here."""
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    trade = b.close_position(1, exit_price=1.1060, exit_bar_index=5, exit_type="take_profit", exit_cost=6.0)
    assert isinstance(trade, ClosedTrade)
    assert trade.pnl == pytest.approx(570.0, abs=1e-3)
    assert b.equity == pytest.approx(9976.0 + 594.0, abs=1e-3)
    assert 1 not in b.positions


def test_close_position_trade_pnl_matches_equity_change_for_single_trade():
    """One trade, no swap: the trade's net P&L must equal the account's
    change in equity. Entry cost must hit equity once and the trade once."""
    initial = 10_000.0
    b = Broker(initial_equity=initial)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    trade = b.close_position(1, exit_price=1.1060, exit_bar_index=5, exit_type="take_profit", exit_cost=6.0)
    assert b.equity - initial == pytest.approx(trade.pnl)


def test_close_position_includes_accrued_swap_in_trade_pnl():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    swap_total = b.apply_swap(1, MONDAY) + b.apply_swap(1, WEDNESDAY)
    assert swap_total < 0  # sanity: EURUSD long carries a cost in this config

    trade = b.close_position(1, exit_price=1.1060, exit_bar_index=5, exit_type="take_profit", exit_cost=6.0)
    assert trade.pnl == pytest.approx(600.0 - 6.0 - 24.0 + swap_total, abs=1e-3)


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
    """500 gross - 6 exit - 24 entry = 470."""
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "short", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1050, take_profit=1.0900, entry_cost=24.0)
    trade = b.close_position(1, exit_price=1.0950, exit_bar_index=5, exit_type="take_profit", exit_cost=6.0)
    assert trade.pnl == pytest.approx(470.0, abs=1e-3)


def test_close_position_usd_base_symbol():
    b = Broker(initial_equity=10_000)
    b.open_position(1, JPY, "long", lots=1.0, entry_price=150.00, entry_bar_index=1,
                     stop_loss=149.50, take_profit=151.00, entry_cost=10.0)
    trade = b.close_position(1, exit_price=150.50, exit_bar_index=5, exit_type="take_profit", exit_cost=8.0)
    expected_pnl = 500 * (100 / 150.50) - 8.0 - 10.0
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
        b.apply_swap(1, WEDNESDAY)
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
    assert b.positions[1].swap_costs == pytest.approx(-0.7)
    assert b.positions[2].swap_costs == 0.0


def test_apply_swap_accumulates_on_the_position():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.20, entry_cost=24.0)
    a1 = b.apply_swap(1, MONDAY)
    a2 = b.apply_swap(1, WEDNESDAY)
    assert b.positions[1].swap_costs == pytest.approx(a1 + a2)


def test_apply_swap_can_be_a_credit_not_just_a_cost():
    from nyxa_backtester.instruments.instrument import Instrument
    credit_instrument = Instrument(
        symbol="CREDIT_TEST",
        digits=5,
        contract_size=100_000,
        commission_per_lot_round_trip=4.0,
        quote_currency_is_usd=True,
        swap_long=6.3,
        swap_weekday_multipliers=(1, 1, 1, 1, 1, 0, 0),
    )
    b = Broker(initial_equity=10_000)
    b.open_position(1, credit_instrument, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.09, take_profit=1.20, entry_cost=0)
    amount = b.apply_swap(1, MONDAY)
    assert amount > 0
    assert b.equity == pytest.approx(10_000 + amount)
    # a credit is stored with a positive sign and raises the trade's net pnl
    assert b.positions[1].swap_costs == pytest.approx(amount)
    trade = b.close_position(1, exit_price=1.10, exit_bar_index=5, exit_type="stop", exit_cost=0.0)
    assert trade.pnl == pytest.approx(amount)


# ---------------------------------------------------------------------------
# check_margin_call
# ---------------------------------------------------------------------------

def test_check_margin_call_no_position_returns_false():
    b = Broker(initial_equity=10_000)
    assert b.check_margin_call({}, bar_index=1) is False


def test_check_margin_call_above_floor_does_nothing():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.10, entry_bar_index=1,
                     stop_loss=1.05, take_profit=1.15, entry_cost=24.0)
    triggered = b.check_margin_call({EUR.symbol: 1.1010}, bar_index=2)  # small unrealized gain
    assert triggered is False
    assert b.stopped_out is False
    assert 1 in b.positions


def test_check_margin_call_triggers_and_clamps_equity_to_floor():
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    triggered = b.check_margin_call({EUR.symbol: 1.0850}, bar_index=5)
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
    b.check_margin_call({EUR.symbol: 1.0900}, bar_index=3)
    assert b.equity == pytest.approx(200.0)


def test_check_margin_call_records_closed_trade_with_margin_call_exit_type():
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    b.check_margin_call({EUR.symbol: 1.0850}, bar_index=5)
    assert len(b.closed_trades) == 1
    assert b.closed_trades[0].exit_type == "margin_call"
    assert b.closed_trades[0].exit_bar_index == 5
    assert b.closed_trades[0].exit_price == 1.0850


def test_check_margin_call_liquidates_all_open_positions_across_instruments():
    """A breach caused by one instrument still liquidates the WHOLE
    account -- matching how a real margin call works -- even though only
    EUR's move is what pushed equity under the floor."""
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    b.open_position(2, JPY, "long", lots=1.0, entry_price=150.00, entry_bar_index=1,
                     stop_loss=140.00, take_profit=160.00, entry_cost=10.0)
    triggered = b.check_margin_call({EUR.symbol: 1.0850, JPY.symbol: 150.00}, bar_index=5)
    assert triggered is True
    assert b.positions == {}
    assert len(b.closed_trades) == 2
    assert {t.exit_type for t in b.closed_trades} == {"margin_call"}
    assert b.equity == pytest.approx(0.0)


def test_check_margin_call_records_each_positions_own_true_pnl():
    """Each liquidated position's ClosedTrade.pnl must reflect that
    position's own mark-to-market P&L at its own instrument's price -- not
    0 for every position after the first, and not an even split -- net of
    that position's own entry cost."""
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    b.open_position(2, EUR, "short", lots=1.0, entry_price=1.0900, entry_bar_index=1,
                     stop_loss=1.20, take_profit=1.00, entry_cost=24.0)
    current_price = 1.0850
    long_pos, short_pos = b.get_position(1), b.get_position(2)
    expected_long_pnl = long_pos.instrument.pnl_for_move(
        current_price - long_pos.entry_price, long_pos.lots, price=current_price)
    expected_short_pnl = short_pos.instrument.pnl_for_move(
        short_pos.entry_price - current_price, short_pos.lots, price=current_price)

    b.check_margin_call({EUR.symbol: current_price}, bar_index=5)

    trades_by_entry_price = {t.entry_price: t for t in b.closed_trades}
    assert trades_by_entry_price[1.1000].pnl == pytest.approx(expected_long_pnl - 24.0)
    assert trades_by_entry_price[1.0900].pnl == pytest.approx(expected_short_pnl - 24.0)
    assert trades_by_entry_price[1.0900].pnl != 0.0  # would be 0 under the old per-iteration clamp bug


def test_check_margin_call_trade_pnl_includes_entry_cost_and_swaps():
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    swap = b.apply_swap(1, MONDAY)
    pos = b.get_position(1)
    current_price = 1.0850
    gross = pos.instrument.pnl_for_move(current_price - pos.entry_price, pos.lots, price=current_price)

    b.check_margin_call({EUR.symbol: current_price}, bar_index=5)

    assert b.closed_trades[0].pnl == pytest.approx(gross - 24.0 + swap)


def test_check_margin_call_is_idempotent():
    b = Broker(initial_equity=1000, stop_out_equity=0.0)
    b.open_position(1, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.00, take_profit=1.20, entry_cost=24.0)
    b.check_margin_call({EUR.symbol: 1.0850}, bar_index=5)
    assert b.margin_call_count == 1
    # calling again post-halt must not re-trigger or crash
    triggered_again = b.check_margin_call({EUR.symbol: 1.0800}, bar_index=6)
    assert triggered_again is True
    assert b.margin_call_count == 1
    assert len(b.closed_trades) == 1


# ---------------------------------------------------------------------------
# record_equity
# ---------------------------------------------------------------------------

def test_record_equity_appends_bar_index_and_mtm_equity():
    b = Broker(initial_equity=5000)
    b.record_equity(bar_index=0, current_prices={})
    assert b.equity_curve == [(0, 5000.0)]


def test_record_equity_reflects_open_position_mtm():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    b.record_equity(bar_index=1, current_prices={EUR.symbol: 1.1050})
    assert len(b.equity_curve) == 1
    bar_idx, equity_val = b.equity_curve[0]
    assert bar_idx == 1
    assert equity_val == pytest.approx(9976.0 + 500.0, abs=1e-3)


# ---------------------------------------------------------------------------
# check_for_exits
# ---------------------------------------------------------------------------

def test_check_for_exits_long_take_profit_fills_at_tp_level():
    """Take-profit is a limit order: it fills AT the TP level, not at the
    (possibly better) observed price. Also the regression test for the
    unit-mismatch bug: exit price must never be current_price minus the raw
    spread_points integer (which for EURUSD would land near -13)."""
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0900, take_profit=1.1050, entry_cost=24.0)
    b.check_for_exits(EUR, bar_index=5, current_price=1.1055, exit_costs=2.0, spread_points=12)
    assert 1 not in b.positions
    assert len(b.closed_trades) == 1
    trade = b.closed_trades[0]
    assert trade.exit_type == "take_profit"
    assert trade.exit_price == pytest.approx(1.1050)
    assert trade.pnl == pytest.approx(500.0 - 2.0 - 24.0, abs=1e-3)


def test_check_for_exits_long_take_profit_does_not_bank_gap_in_our_favour():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0900, take_profit=1.1050, entry_cost=24.0)
    b.check_for_exits(EUR, bar_index=5, current_price=1.1200, exit_costs=2.0, spread_points=12)
    assert b.closed_trades[0].exit_price == pytest.approx(1.1050)


def test_check_for_exits_long_take_profit_triggers_exactly_at_level():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0900, take_profit=1.1050, entry_cost=24.0)
    b.check_for_exits(EUR, bar_index=5, current_price=1.1050, exit_costs=2.0, spread_points=12)
    assert 1 not in b.positions
    assert b.closed_trades[0].exit_price == pytest.approx(1.1050)


def test_check_for_exits_long_stop_loss():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    b.check_for_exits(EUR, bar_index=5, current_price=1.0940, exit_costs=2.0, spread_points=12)
    assert 1 not in b.positions
    trade = b.closed_trades[0]
    assert trade.exit_type == "stop_loss"
    assert trade.exit_price == pytest.approx(1.0940)
    assert trade.pnl < 0


def test_check_for_exits_long_stop_loss_gap_fills_at_observed_bid():
    """A stop is a market order once triggered, so a gap through the stop
    fills at the gapped price (worse than the stop level), not at the stop."""
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    b.check_for_exits(EUR, bar_index=5, current_price=1.0900, exit_costs=2.0, spread_points=12)
    trade = b.closed_trades[0]
    assert trade.exit_type == "stop_loss"
    assert trade.exit_price == pytest.approx(1.0900)
    assert trade.pnl == pytest.approx(-1000.0 - 2.0 - 24.0, abs=1e-3)


def test_check_for_exits_short_take_profit_fills_at_tp_level():
    """Short TP triggers when the ASK reaches the level, and fills at the
    TP level itself (limit order), not at the ask."""
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "short", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1100, take_profit=1.0950, entry_cost=24.0)
    spread_points = 12
    current_price = 1.0940
    b.check_for_exits(EUR, bar_index=5, current_price=current_price, exit_costs=2.0, spread_points=spread_points)
    assert 1 not in b.positions
    trade = b.closed_trades[0]
    assert trade.exit_type == "take_profit"
    assert trade.exit_price == pytest.approx(1.0950)
    assert trade.pnl == pytest.approx(500.0 - 2.0 - 24.0, abs=1e-3)


def test_check_for_exits_short_take_profit_needs_ask_not_bid_to_reach_level():
    """The bid can be through the TP level while the ask is not: a short
    closes by buying at the ask, so it must not exit on the bid alone."""
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "short", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1100, take_profit=1.0950, entry_cost=24.0)
    spread_points = 12
    spread_value = spread_points * EUR.point_size
    bid = 1.0950 - spread_value / 2      # bid is below TP ...
    # ... but ask = bid + spread = TP + spread/2 is above TP
    b.check_for_exits(EUR, bar_index=5, current_price=bid, exit_costs=2.0, spread_points=spread_points)
    assert 1 in b.positions
    assert b.closed_trades == []


def test_check_for_exits_short_stop_loss():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "short", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1050, take_profit=1.0900, entry_cost=24.0)
    spread_points = 12
    current_price = 1.1055
    expected_ask = current_price + spread_points * EUR.point_size
    b.check_for_exits(EUR, bar_index=5, current_price=current_price, exit_costs=2.0, spread_points=spread_points)
    trade = b.closed_trades[0]
    assert trade.exit_type == "stop_loss"
    assert trade.exit_price == pytest.approx(expected_ask)
    assert trade.pnl < 0


def test_check_for_exits_charges_exit_cost_to_equity():
    initial = 10_000.0
    b = Broker(initial_equity=initial)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0900, take_profit=1.1050, entry_cost=24.0)
    b.check_for_exits(EUR, bar_index=5, current_price=1.1055, exit_costs=2.0, spread_points=12)
    trade = b.closed_trades[0]
    assert b.equity == pytest.approx(initial - 24.0 + 500.0 - 2.0)
    assert b.equity - initial == pytest.approx(trade.pnl)


def test_check_for_exits_leaves_untouched_positions_open():
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0900, take_profit=1.1100, entry_cost=24.0)
    b.check_for_exits(EUR, bar_index=5, current_price=1.1000, exit_costs=2.0, spread_points=12)
    assert 1 in b.positions
    assert b.closed_trades == []


def test_check_for_exits_only_touches_positions_in_the_given_instrument():
    """Regression test for the original cross-instrument bug: a EURUSD
    call must never evaluate a USDJPY position's stop_loss/take_profit
    against the EURUSD price scale, and vice versa. Each instrument needs
    its own check_for_exits call with its own current_price."""
    b = Broker(initial_equity=10_000)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1050, entry_cost=24.0)
    b.open_position(2, JPY, "long", lots=1.0, entry_price=150.00, entry_bar_index=1,
                     stop_loss=149.00, take_profit=151.00, entry_cost=10.0)

    # EURUSD's price (1.1055) is nowhere near JPY's stop/take levels
    # (149/151) -- id 2 must be completely untouched by this call.
    b.check_for_exits(EUR, bar_index=5, current_price=1.1055, exit_costs=2.0, spread_points=12)
    assert 1 not in b.positions
    assert 2 in b.positions
    assert len(b.closed_trades) == 1

    # Now check id 2 with USDJPY's own price -- it should evaluate normally.
    b.check_for_exits(JPY, bar_index=6, current_price=151.05, exit_costs=2.0, spread_points=12)
    assert 2 not in b.positions
    assert len(b.closed_trades) == 2
    assert b.closed_trades[1].exit_type == "take_profit"
    assert b.closed_trades[1].exit_price == pytest.approx(151.00)  # TP level, not 151.05


# ---------------------------------------------------------------------------
# Accounting reconciliation: sum of trade P&L vs. account equity
# ---------------------------------------------------------------------------

def test_closed_trade_pnl_reconciles_with_equity_when_no_margin_call():
    """Every cost component (entry, exit, swap) must hit equity exactly
    once AND appear in exactly one ClosedTrade. If it does, then once
    nothing is open, sum(trade.pnl) == equity - initial_equity."""
    initial = 10_000.0
    b = Broker(initial_equity=initial)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1100, entry_cost=24.0)
    b.open_position(2, JPY, "short", lots=0.5, entry_price=150.00, entry_bar_index=1,
                     stop_loss=151.00, take_profit=149.00, entry_cost=10.0)

    b.apply_swap(1, MONDAY)
    b.apply_swap(1, WEDNESDAY)
    b.apply_swap(2, MONDAY, price=150.00)

    b.close_position(1, exit_price=1.1060, exit_bar_index=5, exit_type="take_profit", exit_cost=6.0)

    b.apply_swap(2, WEDNESDAY, price=150.20)
    b.close_position(2, exit_price=150.60, exit_bar_index=9, exit_type="stop_loss", exit_cost=4.0)

    assert b.positions == {}
    assert len(b.closed_trades) == 2
    assert sum(t.pnl for t in b.closed_trades) == pytest.approx(b.equity - initial)


def test_closed_trade_pnl_reconciles_with_equity_via_check_for_exits():
    initial = 10_000.0
    b = Broker(initial_equity=initial)
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0950, take_profit=1.1050, entry_cost=24.0)
    b.open_position(2, EUR, "short", lots=2.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.1080, take_profit=1.0900, entry_cost=48.0)
    b.apply_swap(1, MONDAY)
    b.apply_swap(2, MONDAY)

    b.check_for_exits(EUR, bar_index=4, current_price=1.1060, exit_costs=2.0, spread_points=12)  # long TP
    b.apply_swap(2, WEDNESDAY)
    b.check_for_exits(EUR, bar_index=7, current_price=1.1085, exit_costs=4.0, spread_points=12)  # short SL

    assert b.positions == {}
    assert len(b.closed_trades) == 2
    assert sum(t.pnl for t in b.closed_trades) == pytest.approx(b.equity - initial)


def test_margin_call_trade_pnls_reconcile_to_mtm_at_call():
    """After a margin call the equity clamp discards the overshoot past the
    floor, so the trade log is slightly MORE negative than the booked
    account:

        sum(trade.pnl) == mtm_at_call - initial_equity
        equity - initial_equity == stop_out_equity - initial_equity

    i.e. sum(pnl) - (equity - initial) == mtm_at_call - stop_out_equity  (<= 0).
    An earlier closed trade is included to prove realized history carries
    through the identity."""
    initial = 1000.0
    floor = 100.0
    b = Broker(initial_equity=initial, stop_out_equity=floor)

    # An earlier, fully closed trade.
    b.open_position(1, EUR, "long", lots=1.0, entry_price=1.1000, entry_bar_index=1,
                     stop_loss=1.0900, take_profit=1.1100, entry_cost=24.0)
    b.close_position(1, exit_price=1.1010, exit_bar_index=2, exit_type="take_profit", exit_cost=6.0)

    # A large position that will be liquidated, with one swap accrued.
    b.open_position(2, EUR, "long", lots=10.0, entry_price=1.1000, entry_bar_index=3,
                     stop_loss=1.0000, take_profit=1.2000, entry_cost=24.0)
    b.apply_swap(2, MONDAY)

    prices = {EUR.symbol: 1.0850}
    mtm_at_call = b.mark_to_market_equity(prices)
    assert mtm_at_call < floor  # sanity: this really is a breach

    assert b.check_margin_call(prices, bar_index=6) is True

    total_pnl = sum(t.pnl for t in b.closed_trades)
    assert total_pnl == pytest.approx(mtm_at_call - initial)
    assert total_pnl - (b.equity - initial) == pytest.approx(mtm_at_call - b.stop_out_equity)
    assert total_pnl - (b.equity - initial) < 0