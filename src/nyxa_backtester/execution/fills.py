from dataclasses import dataclass

from ..instruments.instrument import Instrument


def round_lots(desired_lots: float, instrument: Instrument) -> float:
    """Round a desired position size to the broker's tradeable lot grid.

    Rounds DOWN to the nearest volume_step (never up — rounding up could
    silently take more risk than a strategy's sizing logic intended).

    Below min_volume: raises ValueError. MT5 itself rejects an order
    smaller than the broker's minimum rather than silently bumping it up —
    silently inflating a small desired size to min_volume would mean a
    fixed-risk sizing formula computing e.g. 0.001 lots could silently take
    10x its intended risk with no warning.

    Above max_volume: clipped DOWN to max_volume. A real broker would also
    reject an oversized order rather than auto-capping it, but capping here
    is treated as an acceptable backtesting simplification (unlike the
    below-minimum case, capping down doesn't put you at MORE risk than
    intended — only less).
    """
    if desired_lots <= 0:
        raise ValueError(f"desired_lots must be positive, got {desired_lots}")

    steps = int(desired_lots / instrument.volume_step)
    rounded = steps * instrument.volume_step

    if rounded < instrument.min_volume:
        raise ValueError(
            f"{instrument.symbol}: desired_lots={desired_lots} rounds down to "
            f"{rounded}, below min_volume={instrument.min_volume} — cannot "
            f"place this trade (not silently bumped up)"
        )

    rounded = min(instrument.max_volume, rounded)
    return round(rounded, 8)  # guard against float accumulation past the step grid


@dataclass(frozen=True)
class Exit:
    bar_index: int      # position in the bars sequence where the exit fill occurred
    price: float
    exit_type: str       # "stop" or "take_profit"


def entry_fill_price(bars, signal_bar_index: int) -> tuple[int, float]:
    """Next-bar-open fill: a signal generated at bars[signal_bar_index]'s
    close fills at bars[signal_bar_index + 1]'s open — never at the signal
    bar's own close.

    `bars` is a pandas DataFrame indexed by datetime (per import_csv_data),
    so accessed positionally via .iloc throughout — bars[i] would
    incorrectly attempt a column lookup on a datetime-indexed DataFrame.

    Returns (entry_bar_index, entry_price). Raises IndexError if there is
    no following bar (signal on the last bar of the dataset).
    """
    entry_bar_index = signal_bar_index + 1
    if entry_bar_index >= len(bars):
        raise IndexError(
            f"No bar available after signal_bar_index={signal_bar_index} "
            f"to fill the entry (end of data)"
        )
    entry_price = bars.iloc[entry_bar_index]["open"]
    return entry_bar_index, entry_price


@dataclass(frozen=True)
class BarExit:
    """A single bar's exit result, before the caller attaches which bar
    index it happened on (that's simulate_exit's job, or the engine loop's,
    when calling check_bar_exit directly bar-by-bar)."""
    price: float
    exit_type: str  # "stop" or "take_profit"


def check_bar_exit(bar, direction: str, stop_loss: float, take_profit: float) -> BarExit | None:
    """Check ONE bar for a stop-loss or take-profit touch. This is the core
    mechanical logic (gap-adjusted stop fills, no-improvement take-profit
    fills, stop-wins-on-conflict) — extracted out of simulate_exit so it can
    be called directly, one bar at a time, by code that needs to change
    stop_loss/take_profit BETWEEN bars (a trailing stop recomputing the
    level each bar, a time-based or session-cutoff exit forcing a close),
    which simulate_exit's fixed-bracket loop has no way to support.

    bar: anything indexable by "open"/"high"/"low" (a pandas Series row,
    e.g. bars.iloc[i], is the expected case).
    direction: "long" or "short".

    See simulate_exit's docstring for the full reasoning behind the
    gap-through-stop, no-improvement-take-profit, and stop-wins-conflict
    rules — identical here, just scoped to a single bar instead of a loop.

    Returns None if neither level is touched on this bar.
    """
    if direction not in ("long", "short"):
        raise ValueError(f"direction must be 'long' or 'short', got {direction!r}")

    o, h, l = bar["open"], bar["high"], bar["low"]

    if direction == "long":
        stop_triggered = l <= stop_loss
        tp_triggered = h >= take_profit
        stop_gapped = o <= stop_loss
    else:  # short
        stop_triggered = h >= stop_loss
        tp_triggered = l <= take_profit
        stop_gapped = o >= stop_loss

    if stop_triggered:
        # Same-bar conflict (both triggered): stop-loss fills first, the
        # conservative default — handled implicitly by checking stop first.
        fill_price = o if stop_gapped else stop_loss
        return BarExit(price=fill_price, exit_type="stop")

    if tp_triggered:
        # Limit order: always fills at take_profit exactly, no gap improvement.
        return BarExit(price=take_profit, exit_type="take_profit")

    return None


def simulate_exit(
    bars,
    entry_bar_index: int,
    direction: str,
    stop_loss: float,
    take_profit: float,
) -> Exit | None:
    """Walk forward from entry_bar_index (INCLUSIVE — the entry bar's own
    high/low is checked, not just subsequent bars; this is the exact bug
    class found in the BB mean-reversion study, where a freshly-opened
    position wasn't checked against its own entry bar) until stop_loss or
    take_profit is touched.

    A thin loop over check_bar_exit for the STATIC-bracket case (fixed
    stop_loss/take_profit for the life of the trade). For a trailing stop,
    a time-based exit, or any rule that needs to change between bars, call
    check_bar_exit directly per-bar instead — see its docstring.

    direction: "long" or "short".

    Stop-loss is a STOP order: if a bar's open has already gapped through
    the stop level, fill at that worse open price (a stop, once triggered,
    becomes a market order — you get whatever price is available, not the
    stop price). Otherwise, if only the bar's high/low touches the level,
    fill at the stop price exactly.

    Take-profit is a LIMIT order: always fills AT the take_profit price
    when touched, even if the bar gapped past it favorably — a real limit
    order doesn't get windfall price improvement, and assuming it would
    overstate the strategy's edge.

    Same-bar conflict (both stop and take-profit touched within one bar):
    stop-loss is assumed to fill first (the conservative rule chosen for
    this engine — an explicit, named default, not an implicit branch order).

    Returns None if neither level is touched by the end of the provided
    bars (position remains open at the end of the data).
    """
    if direction not in ("long", "short"):
        raise ValueError(f"direction must be 'long' or 'short', got {direction!r}")

    for i in range(entry_bar_index, len(bars)):
        bar_exit = check_bar_exit(bars.iloc[i], direction, stop_loss, take_profit)
        if bar_exit is not None:
            return Exit(bar_index=i, price=bar_exit.price, exit_type=bar_exit.exit_type)

    return None