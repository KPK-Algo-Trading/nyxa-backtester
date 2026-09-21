# nyxa-backtester

## Fills

Fill mechanics (`execution/fills.py`): when a signal actually fills, at what
price, and how a position exits. Deliberately separate from
[costs.md](costs.md) — this module answers *when/at-what-price*, `costs.py`
answers *what does it cost*; `portfolio/broker.py` is where the two get
combined into an actual equity impact.

### Functions explained
```python
# Round a desired position size to the broker's tradeable lot grid.
# Rounds DOWN to volume_step (never up). Below min_volume: raises
# ValueError -- MT5 rejects undersized orders rather than bumping them up,
# and silently inflating e.g. 0.001 lots to a 0.01 minimum could mean 10x
# the intended risk with no warning. Above max_volume: clipped DOWN
# (an accepted simplification -- capping down never increases risk).
round_lots(desired_lots: float, instrument: Instrument) -> float

# Next-bar-open fill: a signal generated at bars[signal_bar_index]'s close
# fills at bars[signal_bar_index + 1]'s open -- never at the signal bar's
# own close. bars is a pandas DataFrame indexed by datetime (per
# import_csv_data), accessed positionally via .iloc. Raises IndexError if
# there's no following bar.
entry_fill_price(bars, signal_bar_index: int) -> tuple[int, float]

# Check ONE bar for a stop-loss/take-profit touch. The core mechanical
# primitive -- gap-adjusted stop fills, no-improvement take-profit fills,
# stop-wins-on-conflict -- usable directly, one bar at a time, by code that
# needs to change stop_loss/take_profit BETWEEN bars (a trailing stop, a
# time-based or session-cutoff exit), which simulate_exit's fixed-bracket
# loop can't support. Returns None if neither level is touched on this bar.
check_bar_exit(bar, direction: str, stop_loss: float, take_profit: float) -> BarExit | None

# Walk forward from entry_bar_index (INCLUSIVE -- the entry bar's own
# high/low is checked, not just subsequent bars) until stop_loss or
# take_profit is touched. A thin loop over check_bar_exit for the STATIC
# case (fixed bracket for the trade's whole life). Returns None if neither
# level is touched by the end of the provided bars.
simulate_exit(bars, entry_bar_index: int, direction: str, stop_loss: float, take_profit: float) -> Exit | None
```

### Fill rules

- **Entry: next-bar-open.** A signal at bar *t*'s close fills at bar *t+1*'s
  open, never at *t*'s own close.
- **Entry-bar-inclusive stop/TP checking.** Once filled, the position is
  checked against its own entry bar's high/low too, not just subsequent
  bars — this is the exact bug class found in the BB mean-reversion study,
  where a freshly-opened position wasn't checked against its own entry bar
  until a fix was made.
- **Stop-loss is a STOP order.** If a bar's open has already gapped through
  the stop level, fill at that worse open price (a triggered stop becomes a
  market order — you get whatever price is available). Otherwise, a
  same-bar touch fills at the stop price exactly.
- **Take-profit is a LIMIT order.** Always fills AT the take_profit price
  when touched, even if the bar gapped past it favorably — a real limit
  order doesn't get windfall price improvement, and assuming it would
  overstate a strategy's edge.
- **Same-bar conflict:** if a single bar touches both stop and take-profit,
  stop-loss is assumed to fill first — the conservative, explicitly-named
  default for this engine, not an implicit branch order.

### Composing dynamic exits from `check_bar_exit`

`simulate_exit` only accepts one static `stop_loss`/`take_profit` for the
whole walk. Anything that needs to change between bars — a trailing stop, a
max-hold-N-bars exit, a session/day cutoff — is built by owning the
per-bar loop yourself and calling `check_bar_exit` directly each iteration:

```python
stop_loss = entry_price - trail_distance
for i in range(entry_bar_index, len(bars)):
    bar = bars.iloc[i]
    stop_loss = max(stop_loss, bar["close"] - trail_distance)  # trail up only, for a long
    result = check_bar_exit(bar, direction="long", stop_loss=stop_loss, take_profit=take_profit)
    if result is not None:
        break
```

A time-based or session-cutoff exit isn't a stop/TP touch at all — it's a
third exit type this module doesn't define (no fill-price convention
picked for it yet). That decision belongs to `portfolio/broker.py`, since
it needs elapsed-time/timestamp bookkeeping `check_bar_exit` doesn't have.

### Example script
```python
from nyxa_backtester import *
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

def fills_example():
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    eur = get_instrument("EURUSD")

    entry_bar_index, entry_price = entry_fill_price(data, signal_bar_index=0)
    lots = round_lots(0.1, eur)
    stop_loss = entry_price - 0.0050
    take_profit = entry_price + 0.0100

    exit_result = simulate_exit(data, entry_bar_index, direction="long",
                                 stop_loss=stop_loss, take_profit=take_profit)
    print(exit_result)


if __name__ == '__main__':
    fills_example()
```
Full runnable version (includes a trailing-stop `check_bar_exit` walk too):
`examples/fills_example.py`.

## Core guarantees
- Every fill obeys next-bar-open causality — a signal never fills at its
  own bar's close
- A position is checked against its own entry bar, not just later bars
- Stop-loss and take-profit are modeled as genuinely different order types
  (stop vs. limit), not the same gap-handling logic applied to both
- Same-bar SL/TP conflicts resolve via one explicit, named rule (stop
  wins), not implicit branch ordering
- `check_bar_exit` is a tested, reusable primitive for any exit rule that
  needs to change between bars — dynamic strategies don't need to
  re-derive gap/conflict handling themselves
- `round_lots` never silently increases a position beyond what was asked
  for — undersized requests fail loudly rather than being bumped up