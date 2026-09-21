import datetime as dt

from ..instruments.instrument import Instrument

def swap_cost(instrument: Instrument, lots: float, direction: str, date: dt.date, price: float | None = None) -> float:
    """Signed swap impact on equity, in account currency (USD), for one
    night a position of `lots` is held open past rollover.

    Unlike spread_cost/commission_cost (always positive magnitudes to
    subtract), this is SIGNED: positive means the swap adds to equity (a
    credit — real, e.g. AUDUSD long swap in the rebalancing-premium study),
    negative means it subtracts (a cost). Callers add this directly to
    equity rather than subtracting a magnitude.

    direction: "long" or "short".
    date: the calendar date the swap is charged for — determines which of
    the 7 weekday multipliers applies (e.g. Wednesday's 3x for the
    weekend-rollover convention). Not the trade's entry date; the date of
    each individual night held, since a multi-night trade crosses different
    weekdays with different multipliers on different nights.
    price: required for USD-base symbols, same as spread_cost/tick_value.
    """

    if direction not in ("long", "short"):
        raise ValueError(f"direction must be 'long' or 'short', got {direction!r}")

    rate_points = instrument.swap_long if direction == "long" else instrument.swap_short
    multiplier = instrument.swap_multiplier_for_weekday(date.weekday())
    swapped_points = rate_points * multiplier

    return swapped_points * instrument.tick_value(price) * lots

def spread_cost(instrument: Instrument, lots: float, spread_points: float, price: float | None = None) -> float:
    """
    Round trip spread cost, in account currency (USD), for a position of `lots`.

    spread_points: value straight from the CSV's own `spread` column
    (already in points, not pips — confirmed in chat). No fallback default:
    every current data file has this column, so it's a required argument
    rather than something that can silently default to a placeholder.

    price: required for USD-base symbols (USDJPY, USDCAD, USDCHF) to convert
    via Instrument.tick_value(); not needed for USD-quote symbols.

    Always returns a positive magnitude — a cost to be subtracted from equity.
    """
    return spread_points * instrument.tick_value(price) * lots

def commission_cost(instrument: Instrument, lots: float) -> float:
    """Round-trip commission cost, in account currency (USD), for `lots`.

    Raises ValueError if instrument.commission_per_lot_round_trip is None
    (the deliberate "not yet filled in" placeholder) — a missing commission
    rate should stop a backtest, not silently charge zero.

    Always returns a positive magnitude — a cost to be subtracted from equity.
    """
    if instrument.commission_per_lot_round_trip is None:
        raise ValueError(
            f"{instrument.symbol}: commission_per_lot_round_trip is not set "
            f"(None) — fill it in before running costs on this symbol"
        )
    return instrument.commission_per_lot_round_trip * lots

def slippage_cost(instrument: Instrument, lots: float, slippage_points: float, price: float | None = None) -> float:
    """Round-trip slippage cost, in account currency (USD), for `lots`.

    slippage_points: an already-computed points value, same unit as
    spread_cost's spread_points. Deliberately NOT modeled as bps-of-price
    or ATR-fraction here — this function stays a pure, unit-consistent cost
    layer. Converting a chosen model (fixed bps, ATR fraction, whatever a
    given strategy wants) into a points value is the caller's job:
      bps model:  slippage_points = bps * price / instrument.point_size
      ATR model:  slippage_points = atr_fraction * current_atr / instrument.point_size
    price: required for USD-base symbols, same as spread_cost/tick_value.

    Always returns a positive magnitude — a cost to be subtracted from equity.
    """
    return slippage_points * instrument.tick_value(price) * lots

def total_entry_exit_cost(
    instrument: Instrument,
    lots: float,
    spread_points: float,
    slippage_points: float,
    price: float | None = None,
) -> float:
    """Combined round-trip cost, in account currency (USD), for `lots`:
    spread + commission + slippage.

    Deliberately EXCLUDES swap: swap is a per-night-held cost, not a
    per-trade one, and bundling it here would force an implicit assumption
    about hold duration into a single-call function. Call swap_cost(...)
    separately, once per night a position is held open (that bookkeeping
    belongs in portfolio/broker.py, not here).

    Always returns a positive magnitude — a cost to be subtracted from equity.
    """
    return (
        spread_cost(instrument, lots, spread_points, price)
        + commission_cost(instrument, lots)
        + slippage_cost(instrument, lots, slippage_points, price)
    )