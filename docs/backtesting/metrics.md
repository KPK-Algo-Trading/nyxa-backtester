# nyxa-backtester

## Metrics

Performance metrics computed from a `Broker`'s post-backtest state
(`reporting/metrics.py`): trade-level stats (win rate, EV, profit factor)
split overall/long/short, and equity-curve-level stats (Sharpe, CAGR, max
drawdown, Calmar). A pure function over `broker.closed_trades` and
`broker.equity_curve` — computes nothing during the backtest itself, and
never mutates the `Broker` it reads from.

### Why everything is split overall / long / short
Matches the established convention from prior studies
([[wpr-adx-atr-mean-reversion]], the VWAP Z-score engine's
`summarize_trades_by_side`) of never assuming a strategy's edge is
symmetric between directions. A strategy can look profitable overall while
one side is actually carrying (or dragging) the whole result — collapsing
to a single number hides that.

### Functions explained
```python
# bars_per_year: annualization factor for Sharpe/CAGR (e.g. 252*26 for
# M15 bars on a ~252-trading-day year, per prior studies' convention) --
# NOT hardcoded, since it depends on the bar timeframe actually used.
#
# initial_equity: the same value passed to Broker(initial_equity=...).
# Taken explicitly here rather than stored on Broker itself, so this
# module stays separate from portfolio.broker.
compute_metrics(broker: Broker, bars_per_year: float, initial_equity: float) -> Metrics
```

### `Metrics` fields
```python
total_trades: int
win_rate, win_rate_long, win_rate_short: float | None       # fraction with pnl > 0
ev, ev_long, ev_short: float | None                          # average pnl per trade
profit_factor, profit_factor_long, profit_factor_short: float | None  # gross wins / gross losses
sharpe: float | None       # annualized, from bar-level mark-to-market equity returns
cagr: float | None
max_drawdown: float | None  # positive magnitude
calmar: float | None        # cagr / max_drawdown
```

### `None` vs `0` vs `inf` — read carefully
Every trade-dependent metric returns **`None`**, not `0`, when there's
nothing to compute it from (e.g. `win_rate_short` when no shorts were
taken). Conflating "no data" with "computed a zero" would make a strategy
that never took a short look identical to one that took shorts and lost
every single one — those are very different situations.

- **`profit_factor` is `None`** only when there are no trades at all, or
  every trade had exactly `pnl == 0` (gross wins and gross losses are both
  zero — `0/0` is genuinely undefined, not "breakeven").
- **`profit_factor` is `float('inf')`** when there are real wins and zero
  losses — a legitimate value, not an error. If you ever aggregate
  `Metrics` across multiple runs (e.g. many instruments), `inf` will
  poison a mean — worth guarding against downstream if that's a use case.
- **`sharpe`/`cagr`/`max_drawdown`/`calmar` are all `None`** if
  `equity_curve` has fewer than 2 points, or (for `sharpe` specifically)
  fewer than 2 *returns* (a 2-point curve gives exactly 1 return — not
  enough for a sample standard deviation), or the returns have zero
  variance (a perfectly flat curve).
- **`calmar` is `None`** whenever `max_drawdown` is `0` — there's no
  drawdown to divide by, not an infinite Calmar.

### Sharpe convention
Computed from **simple bar-to-bar returns** on the mark-to-market equity
curve (`equity_curve.pct_change()`-equivalent, matching the VWAP Z-score
study's established convention), using **sample standard deviation**
(`ddof=1`). This is a defensible but not the only reasonable choice — note
it if comparing against a tool that uses population std (`ddof=0`); the
two will disagree slightly, more so on short samples.

### CAGR convention
`CAGR = (final_equity / initial_equity) ** (bars_per_year / n_bars) - 1`,
where `n_bars` is the number of points in `equity_curve` (not calendar
days) and `initial_equity` is the caller-supplied starting value — not
`equity_curve[0]`, which can already differ from it (e.g. if a trade's
entry cost was deducted before the first recorded bar).

A very large `bars_per_year` relative to a short `equity_curve` (e.g.
annualizing minute bars from only a handful of bars) can legitimately
overflow toward `inf` — an honest "this short sample's return, extrapolated
for a full year, is astronomically large" answer, not a bug. The overflow
warning this would otherwise print is suppressed since the resulting value
is treated as valid, not silently discarded.

### Max drawdown convention
Peak-to-trough on the mark-to-market equity curve, including
`initial_equity` itself as the starting peak (so a drawdown that begins
immediately, before equity ever rises above its starting value, is still
captured). Always a positive magnitude — a monotonically rising curve
reports exactly `0.0` (not `-0.0`).

### Example script
```python
from nyxa_backtester import *
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

def metrics_example():
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    eur = get_instrument("EURUSD")

    entered = {"done": False}
    def strategy_fn(view):
        if entered["done"]:
            return None
        if view.current_index == 0:
            entered["done"] = True
            close = view.get("close")
            return Signal(direction="long", stop_loss=close - 0.0100, take_profit=close + 0.0200)
        return None

    def sizing_fn(equity, instrument, entry_price, stop_loss):
        return 0.1

    broker = run_backtest(data, eur, strategy_fn, sizing_fn, initial_equity=10_000)

    # M1 data -> bars_per_year = trading minutes per year, roughly
    bars_per_year = 252 * 24 * 60
    m = compute_metrics(broker, bars_per_year=bars_per_year, initial_equity=10_000)

    print(f"trades: {m.total_trades}")
    print(f"win_rate: {m.win_rate}  (long: {m.win_rate_long}, short: {m.win_rate_short})")
    print(f"ev: {m.ev}  (long: {m.ev_long}, short: {m.ev_short})")
    print(f"profit_factor: {m.profit_factor}")
    print(f"sharpe: {m.sharpe}, cagr: {m.cagr}, max_drawdown: {m.max_drawdown}, calmar: {m.calmar}")


if __name__ == '__main__':
    metrics_example()
```
Full runnable version: `examples/metrics_example.py`.

## Core guarantees
- Never conflates "no data to compute this from" with "computed a zero" --
  every trade-dependent metric is `None`, not `0`, when the relevant trade
  set is empty
- `profit_factor`'s three distinct undefined/extreme cases (no trades,
  all-zero pnl, zero losses) are each handled explicitly rather than
  falling through to a division error or a silently wrong number
- `sharpe` never raises or warns on a too-short equity curve -- returns
  `None` cleanly, checked with `pytest`'s `recwarn` to catch a regression
  automatically rather than relying on someone noticing console noise
- `max_drawdown` never reports `-0.0` on a monotonically rising curve
- `bars_per_year` and `initial_equity` are always caller-supplied, never
  hardcoded or inferred -- the right annualization factor depends on the
  bar timeframe actually used, which varies by study