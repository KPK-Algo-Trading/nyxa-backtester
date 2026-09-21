# nyxa-backtester

## Costs

Pure cost-calculation functions (`execution/costs.py`). Every function takes
an `Instrument` (see [instruments.md](instruments.md)) plus whatever raw
inputs it needs, and returns an account-currency (USD) number — no state,
no side effects, nothing cached.

All conversion to USD goes through `Instrument.tick_value(price)`, so
USD-quote symbols (EURUSD, XAUUSD, ...) and USD-base symbols (USDJPY,
USDCAD, USDCHF) are both handled correctly by the same functions — USD-base
symbols just require a `price` argument to do the conversion.

### Sign convention

Two different conventions, deliberately:

- **`spread_cost`, `commission_cost`, `slippage_cost`, `total_entry_exit_cost`**
  always return a **positive magnitude** — a cost to be subtracted from equity.
- **`swap_cost`** is **signed** — positive means a credit (adds to equity,
  a real case: e.g. AUDUSD long swap was a genuine tailwind in the
  rebalancing-premium study), negative means a cost (subtracts). Callers
  add this directly to equity rather than subtracting a magnitude.

### Functions explained
```python
# Round-trip spread cost, for `lots`. spread_points comes straight from the
# CSV's own `spread` column (points, not pips). price required for USD-base symbols.
spread_cost(instrument: Instrument, lots: float, spread_points: float, price: float | None = None) -> float

# Round-trip commission cost, for `lots`. Raises ValueError if
# instrument.commission_per_lot_round_trip is None (not yet filled in) --
# a missing rate should stop a backtest, not silently charge zero.
commission_cost(instrument: Instrument, lots: float) -> float

# SIGNED swap impact on equity for ONE night held past rollover.
# direction: "long" or "short". date: the calendar date of that specific
# night (not the trade's entry date -- a multi-night trade crosses
# different weekdays with different multipliers on different nights).
# Rollover is midnight in the instrument's own broker-server timestamps
# (confirmed: 00:00 EET-labeled / UTC+3, matching this data's own `time`
# column with no conversion needed) -- a position only owes swap for a
# night if it's open AT the bar whose timestamp is that midnight, not for
# every calendar day its bars happen to span.
swap_cost(instrument: Instrument, lots: float, direction: str, date: dt.date, price: float | None = None) -> float

# Round-trip slippage cost, for `lots`. slippage_points is an
# already-computed points value -- costs.py stays agnostic to how it was
# derived (fixed, bps-of-price, ATR-scaled). See slippage_cost's own
# docstring for the bps/ATR-to-points conversion formulas; that scaling
# logic is the caller's responsibility, not this module's.
slippage_cost(instrument: Instrument, lots: float, slippage_points: float, price: float | None = None) -> float

# spread_cost + commission_cost + slippage_cost combined, for `lots`.
# Deliberately EXCLUDES swap: swap is a per-night-held cost, not a
# per-trade one -- call swap_cost() separately (that bookkeeping belongs
# in portfolio/broker.py, once per night a position is held open).
total_entry_exit_cost(instrument: Instrument, lots: float, spread_points: float, slippage_points: float, price: float | None = None) -> float
```

### Example script
```python
from nyxa_backtester import *
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

def costs_example():
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    eur = get_instrument("EURUSD")

    bar = data.iloc[0]
    lots = 1.0
    spread_points = bar["spread"]

    print(spread_cost(eur, lots, spread_points))
    print(commission_cost(eur, lots))

    trade_date = data.index[0].date()
    print(swap_cost(eur, lots, "long", trade_date))

    total = total_entry_exit_cost(eur, lots, spread_points, slippage_points=2)
    print(total)


if __name__ == '__main__':
    costs_example()
```
Full runnable version: `examples/costs_example.py`.

### Why swap is excluded from `total_entry_exit_cost`
Spread, commission, and slippage all happen once, at the moment of a fill.
Swap happens once per calendar night a position is *still open at*
rollover — an intraday trade that never crosses a rollover bar owes no
swap at all. Bundling swap into a single per-trade function would force an
implicit (and usually wrong) assumption about hold duration. This is why
`swap_cost` takes a `date` argument instead of being folded into the trade
totals: it's meant to be called once per rollover bar a position survives,
from `portfolio/broker.py`'s bar-by-bar loop, not once per trade.

## Core guarantees
- Every USD conversion goes through `Instrument.tick_value()` — no cost
  function does its own ad-hoc price math, so USD-base symbols (USDJPY,
  USDCAD, USDCHF) are handled correctly everywhere, not just in the
  functions someone remembered to special-case
- `commission_cost` fails loudly (`ValueError`) rather than silently
  charging zero when a rate hasn't been filled in yet
- `swap_cost`'s sign is never forced — it returns whatever the instrument's
  real swap_long/swap_short rates carry, credit or cost
- `slippage_cost` has no opinion on slippage *model* (fixed points, bps,
  ATR-scaled) — that decision and its conversion to points stays with the
  caller, keeping this module a pure, unit-consistent cost layer