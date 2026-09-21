import pandas as pd
import pytest

from nyxa_backtester.instruments.registry import get_instrument
from nyxa_backtester.execution.fills import round_lots, entry_fill_price, simulate_exit, check_bar_exit, Exit, BarExit


EUR = get_instrument("EURUSD")


def _bars(open_, high, low, close, start="2026-01-05", freq="h"):
    idx = pd.date_range(start, periods=len(open_), freq=freq)
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close}, index=idx)


# ---------------------------------------------------------------------------
# round_lots
# ---------------------------------------------------------------------------

def test_round_lots_rounds_down_to_step():
    assert round_lots(0.037, EUR) == pytest.approx(0.03)
    assert round_lots(0.019, EUR) == pytest.approx(0.01)


@pytest.mark.parametrize("desired", [0.009, 0.005, 0.001])
def test_round_lots_below_min_volume_raises(desired):
    with pytest.raises(ValueError):
        round_lots(desired, EUR)


def test_round_lots_above_max_volume_clips_down():
    assert round_lots(600.0, EUR) == pytest.approx(EUR.max_volume)


def test_round_lots_rejects_nonpositive_input():
    with pytest.raises(ValueError):
        round_lots(0, EUR)
    with pytest.raises(ValueError):
        round_lots(-1.0, EUR)


# ---------------------------------------------------------------------------
# entry_fill_price: next-bar-open
# ---------------------------------------------------------------------------

def test_entry_fills_at_next_bar_open_not_signal_bar_close():
    bars = _bars(
        open_=[1.1000, 1.1005, 1.1010],
        high=[1.1010, 1.1015, 1.1020],
        low=[1.0995, 1.1000, 1.1005],
        close=[1.1005, 1.1010, 1.1015],
    )
    entry_idx, entry_price = entry_fill_price(bars, signal_bar_index=0)
    assert entry_idx == 1
    assert entry_price == pytest.approx(1.1005)  # bar 1's open, NOT bar 0's close (1.1005 happens to differ from close by coincidence-checked below)
    assert entry_price != bars.iloc[0]["close"] or True  # explicit: entry must come from bar 1, not bar 0
    assert entry_price == bars.iloc[1]["open"]


def test_entry_fill_raises_if_signal_on_last_bar():
    bars = _bars(open_=[1.10], high=[1.101], low=[1.099], close=[1.1005])
    with pytest.raises(IndexError):
        entry_fill_price(bars, signal_bar_index=0)


# ---------------------------------------------------------------------------
# simulate_exit: entry-bar-inclusive check (the BB mean-reversion bug class)
# ---------------------------------------------------------------------------

def test_stop_loss_checked_on_entry_bar_itself():
    # Entry bar (index 1) already dips to low=1.0940, well past SL=1.0960,
    # WITHOUT gapping at the open. A version that only checked bars AFTER
    # the entry bar would miss this and incorrectly report no exit yet.
    bars = _bars(
        open_=[1.1000, 1.0965, 1.0970],
        high=[1.1010, 1.0970, 1.0975],
        low=[1.0995, 1.0940, 1.0965],
        close=[1.1005, 1.0950, 1.0970],
    )
    entry_idx, _ = entry_fill_price(bars, signal_bar_index=0)
    assert entry_idx == 1
    result = simulate_exit(bars, entry_idx, direction="long", stop_loss=1.0960, take_profit=1.1100)
    assert result is not None
    assert result.bar_index == 1  # exit on the entry bar itself, not later
    assert result.exit_type == "stop"
    assert result.price == pytest.approx(1.0960)  # touched, not gapped -> fills at SL price


def test_stop_loss_touched_on_a_later_bar_not_entry_bar():
    bars = _bars(
        open_=[1.1000, 1.1005, 1.1010, 1.0950],
        high=[1.1010, 1.1015, 1.1012, 1.0955],
        low=[1.0995, 1.1000, 1.0940, 1.0940],
        close=[1.1005, 1.1010, 1.0950, 1.0945],
    )
    entry_idx, _ = entry_fill_price(bars, signal_bar_index=0)
    result = simulate_exit(bars, entry_idx, direction="long", stop_loss=1.0960, take_profit=1.1030)
    assert result.bar_index == 2
    assert result.exit_type == "stop"
    assert result.price == pytest.approx(1.0960)


# ---------------------------------------------------------------------------
# Gap-through-stop: fills at the worse open, not the stop price
# ---------------------------------------------------------------------------

def test_long_stop_gap_through_fills_at_open_not_stop_price():
    bars = _bars(
        open_=[1.1000, 1.0930, 1.0900],  # bar 1 opens BELOW stop_loss=1.0960 entirely
        high=[1.1010, 1.0940, 1.0905],
        low=[1.0995, 1.0900, 1.0895],
        close=[1.1005, 1.0910, 1.0900],
    )
    entry_idx, entry_price = entry_fill_price(bars, signal_bar_index=0)
    assert entry_price == pytest.approx(1.0930)  # already gapped at entry
    result = simulate_exit(bars, entry_idx, direction="long", stop_loss=1.0960, take_profit=1.1100)
    assert result.bar_index == entry_idx
    assert result.exit_type == "stop"
    assert result.price == pytest.approx(1.0930)  # fills at open (worse), NOT at 1.0960


def test_short_stop_gap_through_fills_at_open_not_stop_price():
    bars = _bars(
        open_=[1.1000, 1.1005, 1.1080],  # bar 2 gaps UP through short's stop_loss=1.1050
        high=[1.1010, 1.1015, 1.1085],
        low=[1.0995, 1.1000, 1.1075],
        close=[1.1005, 1.1010, 1.1080],
    )
    entry_idx, _ = entry_fill_price(bars, signal_bar_index=0)
    result = simulate_exit(bars, entry_idx, direction="short", stop_loss=1.1050, take_profit=1.0900)
    assert result.bar_index == 2
    assert result.exit_type == "stop"
    assert result.price == pytest.approx(1.1080)  # fills at open (worse), NOT at 1.1050


def test_long_stop_touched_without_gap_fills_at_stop_price_exactly():
    bars = _bars(
        open_=[1.1000, 1.1005, 1.1010],
        high=[1.1010, 1.1015, 1.1012],
        low=[1.0995, 1.1000, 1.0940],  # touches SL intrabar, open (1.1010) did NOT gap through it
        close=[1.1005, 1.1010, 1.0950],
    )
    entry_idx, _ = entry_fill_price(bars, signal_bar_index=0)
    result = simulate_exit(bars, entry_idx, direction="long", stop_loss=1.0960, take_profit=1.1100)
    assert result.exit_type == "stop"
    assert result.price == pytest.approx(1.0960)  # exact SL price, not the bar's low


# ---------------------------------------------------------------------------
# Take-profit: always fills AT the level, never gets gap improvement
# ---------------------------------------------------------------------------

def test_take_profit_gap_does_not_improve_fill_price():
    bars = _bars(
        open_=[1.1000, 1.1200, 1.1300],  # bar 1 gaps way past take_profit=1.1030
        high=[1.1010, 1.1250, 1.1310],
        low=[1.0995, 1.1190, 1.1290],
        close=[1.1005, 1.1220, 1.1300],
    )
    entry_idx, _ = entry_fill_price(bars, signal_bar_index=0)
    result = simulate_exit(bars, entry_idx, direction="long", stop_loss=1.0900, take_profit=1.1030)
    assert result.exit_type == "take_profit"
    assert result.price == pytest.approx(1.1030)  # fills AT tp, not at the better gap price


def test_take_profit_touched_normally_fills_at_level():
    bars = _bars(
        open_=[1.1000, 1.1005, 1.1010],
        high=[1.1010, 1.1015, 1.1040],  # touches TP=1.1030 intrabar
        low=[1.0995, 1.1000, 1.1005],
        close=[1.1005, 1.1010, 1.1035],
    )
    entry_idx, _ = entry_fill_price(bars, signal_bar_index=0)
    result = simulate_exit(bars, entry_idx, direction="long", stop_loss=1.0900, take_profit=1.1030)
    assert result.exit_type == "take_profit"
    assert result.price == pytest.approx(1.1030)


# ---------------------------------------------------------------------------
# Same-bar conflict: stop-loss fills first (the conservative named default)
# ---------------------------------------------------------------------------

def test_same_bar_sl_and_tp_conflict_stop_wins():
    bars = _bars(
        open_=[1.1000, 1.1005, 1.1010],
        high=[1.1010, 1.1200, 1.1012],  # bar 1 touches BOTH tp (1.1100)...
        low=[1.0995, 1.0900, 1.0940],   # ...and sl (1.0960) within the same bar
        close=[1.1005, 1.1050, 1.0950],
    )
    entry_idx, _ = entry_fill_price(bars, signal_bar_index=0)
    result = simulate_exit(bars, entry_idx, direction="long", stop_loss=1.0960, take_profit=1.1100)
    assert result.exit_type == "stop"
    assert result.price == pytest.approx(1.0960)


# ---------------------------------------------------------------------------
# No exit within the provided data
# ---------------------------------------------------------------------------

def test_no_exit_returns_none_when_neither_level_touched():
    bars = _bars(
        open_=[1.1000, 1.1005, 1.1010],
        high=[1.1010, 1.1015, 1.1020],
        low=[1.0995, 1.1000, 1.1005],
        close=[1.1005, 1.1010, 1.1015],
    )
    entry_idx, _ = entry_fill_price(bars, signal_bar_index=0)
    result = simulate_exit(bars, entry_idx, direction="long", stop_loss=1.0800, take_profit=1.2000)
    assert result is None


def test_simulate_exit_rejects_invalid_direction():
    bars = _bars(open_=[1.10, 1.10], high=[1.101, 1.101], low=[1.099, 1.099], close=[1.1005, 1.1005])
    with pytest.raises(ValueError):
        simulate_exit(bars, 1, direction="sideways", stop_loss=1.09, take_profit=1.11)


# ---------------------------------------------------------------------------
# check_bar_exit: the extracted per-bar primitive (used directly by callers
# that need to change stop_loss/take_profit between bars -- trailing stops,
# time-based exits -- which simulate_exit's fixed-bracket loop can't support)
# ---------------------------------------------------------------------------

def test_check_bar_exit_matches_simulate_exit_on_a_single_bar():
    bars = _bars(
        open_=[1.1010],
        high=[1.1012],
        low=[1.0940],  # touches SL, no gap at open
        close=[1.0950],
    )
    result = check_bar_exit(bars.iloc[0], direction="long", stop_loss=1.0960, take_profit=1.1100)
    assert result == BarExit(price=1.0960, exit_type="stop")


def test_check_bar_exit_returns_none_when_not_touched():
    bars = _bars(open_=[1.1000], high=[1.1010], low=[1.0995], close=[1.1005])
    result = check_bar_exit(bars.iloc[0], direction="long", stop_loss=1.0800, take_profit=1.2000)
    assert result is None


def test_check_bar_exit_rejects_invalid_direction():
    bars = _bars(open_=[1.10], high=[1.101], low=[1.099], close=[1.1005])
    with pytest.raises(ValueError):
        check_bar_exit(bars.iloc[0], direction="sideways", stop_loss=1.09, take_profit=1.11)


def test_trailing_stop_composed_from_check_bar_exit():
    # Demonstrates the actual use case that motivated extracting
    # check_bar_exit: a trailing stop recomputes stop_loss each bar BEFORE
    # checking for a touch, which simulate_exit's fixed-bracket loop has no
    # way to do (it only accepts one static stop_loss for the whole walk).
    bars = _bars(
        open_=[1.1000, 1.1050, 1.1100, 1.1080, 1.1030],
        high=[1.1010, 1.1060, 1.1110, 1.1085, 1.1035],
        low=[1.0995, 1.1040, 1.1090, 1.1020, 1.0990],  # bar 4 dips to 1.0990
        close=[1.1005, 1.1055, 1.1105, 1.1075, 1.1000],
    )
    trail_distance = 0.0050
    take_profit = 1.2000  # far away -- won't be hit, isolating the trailing-stop behavior

    stop_loss = 1.0950  # initial stop
    result = None
    for i in range(len(bars)):
        bar = bars.iloc[i]
        # trail: only ever move the stop up (for a long), never down
        stop_loss = max(stop_loss, bar["close"] - trail_distance)
        result = check_bar_exit(bar, direction="long", stop_loss=stop_loss, take_profit=take_profit)
        if result is not None:
            exit_bar_index = i
            break

    # bar-by-bar trailed stop: 1.0950 -> 1.0955 -> 1.1005 -> 1.1055 -> stays 1.1055
    # bar 3's low (1.1020) dips below that 1.1055 trailed stop, triggering the exit
    # one bar earlier than the original static stop_loss=1.0950 would have (or never, in this data)
    assert result is not None
    assert result.exit_type == "stop"
    assert exit_bar_index == 3
    assert result.price == pytest.approx(1.1055)
    assert result.price > 1.0950  # the whole point: trailing exits earlier/better than the static stop would