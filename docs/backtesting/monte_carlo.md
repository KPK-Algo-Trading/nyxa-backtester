# Monte Carlo trade resampling

Trade-level Monte Carlo for a finished backtest. It takes the trades in `broker.closed_trades`, resamples them into many alternative histories, and returns equity paths that the plotting helpers turn into distributions of final equity and maximum drawdown.

It answers one question: **how much of the realized result is luck of ordering and sampling, and how much is edge?**

It does not answer whether the strategy will work out of sample. That is the IS/OOS split's job.

---

## 1. Input: what a trade's P&L means

Each path is built from `ClosedTrade.pnl`. That number is **net** of every cost the broker charges:

```
pnl = gross_price_pnl - entry_cost - exit_cost + swap_costs
```

- `entry_cost` is stored on `Position` when the position opens.
- `swap_costs` accumulates on `Position` through `apply_swap`. It is signed, so a positive value is a credit.
- Margin-call legs use `gross - entry_cost + swap_costs`. No exit cost is charged on liquidation.

Accounting identity, when nothing is open and no margin call occurred:

```
sum(t.pnl for t in broker.closed_trades) == broker.equity - initial_equity
```

After a margin call the equity clamp discards the overshoot, so:

```
sum(t.pnl) - (equity - initial_equity) == mtm_equity_at_call - stop_out_equity   # <= 0
```

Both identities are covered by `test_broker.py`. If Monte Carlo output looks off, check them first, because the module is only as accurate as the trade P&L it resamples.

---

## 2. Resampling methods

| Method | Call | Final equity | Drawdown | Use it for |
|---|---|---|---|---|
| Shuffle | `method="shuffle"` | Constant | Varies | Pure sequencing risk |
| i.i.d. bootstrap | `method="bootstrap", block_size=1` | Varies | Varies | Outcome uncertainty if trades are roughly independent |
| Block bootstrap | `method="bootstrap", block_size=k` | Varies | Varies | Default. Preserves short-range dependence |

### Why shuffling cannot change final equity

A shuffle reorders the same trades, and addition is commutative, so every path ends at `initial_equity + sum(pnl)`. A final-equity histogram from shuffled paths is a single spike. Only the route differs, so a shuffle gives you a drawdown distribution and nothing else.

To get a real distribution of outcomes, resample **with replacement**.

### Block bootstrap

Trades are not i.i.d. Mean-reversion trades cluster by volatility regime, and trades on different instruments overlap in time and correlate. Drawing single trades independently destroys both effects and makes drawdowns look too small.

The block bootstrap draws contiguous runs of `block_size` trades in close order and concatenates them, which keeps the local structure. Rough guidance:

- `block_size` 5-20 for a single-instrument, single-position strategy.
- Larger if trades overlap heavily or a portfolio interleaves several instruments in close order.
- Sensitivity check: rerun with 1, 5, 10 and 20. If the drawdown percentiles move a lot, the result depends on the dependence assumption, and you should say so.

---

## 3. API

```python
generate_monte_carlo_paths(
    broker: Broker,
    initial_equity: float,
    paths: int,
    method: str = "bootstrap",   # "bootstrap" | "shuffle"
    block_size: int = 1,          # 1 = i.i.d.; >1 = block bootstrap
    seed: int | None = None,      # seeds a numpy Generator
) -> list[list[tuple[int, float]]]
```

- **Return type:** a list of `(trade_number, equity)` paths. Index 0 is `(0, initial_equity)`, and index `i` is equity after the `i`-th resampled trade. Every path has `len(closed_trades) + 1` points.
- **Ruin:** if a path reaches `broker.stop_out_equity`, it is frozen at the floor for the rest of the path. The real account would have been margin-called and stopped, so a path must not recover after a breach.
- **Reproducibility:** pass `seed`. The module uses `numpy.random.default_rng`, not the global `random` module.
- **Errors:** `paths <= 0`, an empty trade list, or an unknown `method` raises `ValueError`.

```python
paths = generate_monte_carlo_paths(
    broker, initial_equity=100_000, paths=2_000,
    method="bootstrap", block_size=10, seed=42,
)
```

### Plotting

| Function | Shows |
|---|---|
| `plot_equity_curve(broker, ax)` | Realized mark-to-market curve, x = bar index |
| `plot_monte_carlo(paths, ax)` | All simulated paths, x = **trade number** |
| `plot_final_equity_distribution(paths, ax)` | Histogram of path end values |
| `plot_max_drawdown_distribution(paths, ax)` | Histogram of each path's worst peak-to-trough (USD, negative) |

None of them calls `plt.show()` or `plt.savefig()`.

**Do not share axes across the four panels.** They have different x-units: bar index, trade number, USD equity and USD drawdown. With `sharex=True`, matplotlib stretches everything to the largest range. The MC fan collapses into a sliver, and both histograms become needles at the far edge of the plot. Use independent axes:

```python
fig, axes = plt.subplots(2, 2, figsize=(14, 8), constrained_layout=True)
plot_equity_curve(broker, ax=axes[0, 0])
plot_monte_carlo(paths, ax=axes[0, 1])
plot_final_equity_distribution(paths, ax=axes[1, 0])
plot_max_drawdown_distribution(paths, ax=axes[1, 1])
```

---

## 4. Reading the results

Compare the realized run against the simulated distribution using percentiles. Compute the realized drawdown from the **trade-close** equity curve, not the MTM `equity_curve`, so the comparison is like for like:

```python
import numpy as np

def max_drawdown(equity: np.ndarray) -> float:
    return float((equity - np.maximum.accumulate(equity)).min())

sim_final = np.array([p[-1][1] for p in paths])
sim_dd = np.array([max_drawdown(np.array([v for _, v in p])) for p in paths])

pnls = np.array([t.pnl for t in broker.closed_trades])
real_curve = 100_000 + np.concatenate(([0.0], np.cumsum(pnls)))
real_final, real_dd = real_curve[-1], max_drawdown(real_curve)

final_pct = (sim_final < real_final).mean() * 100    # where realized final sits
dd_pct = (sim_dd < real_dd).mean() * 100              # % of paths with a WORSE drawdown
p_loss = (sim_final < 100_000).mean() * 100           # probability of ending below start
```

How to interpret them:

- **`p_loss`:** if a large share of bootstrapped paths end below the start, the edge is not distinguishable from zero. This is often the most useful single number.
- **`final_pct`:** a realized result near the middle of the distribution is typical. Extreme percentiles suggest either luck or a change of regime within the sample.
- **`dd_pct`:** if the realized drawdown is worse than nearly every simulated path, the trades are more serially dependent than the bootstrap assumes.
- **Drawdown percentiles:** report the 5th percentile of `sim_dd` (a bad-but-plausible drawdown) rather than the worst path.

---

## 5. Limitations

1. **Trade-close drawdown only.** Paths are built from realized P&L, so intra-trade adverse excursion is invisible. Simulated drawdowns understate the MTM drawdown of the real curve.
2. **Dependence is only partly preserved.** A block bootstrap keeps local clustering but not long-range regime structure. Cross-instrument correlation is preserved only if the interleaved close order is representative.
3. **Additive P&L assumes fixed-size risk.** If position size scales with equity, resample returns, not USD P&L, and compound them.
4. **Resampling cannot create new information.** With a small number of trades, or a few outsized winners, the bootstrap is noisy. A small edge with wide dispersion produces a wide `p_loss` regardless of method.
5. **It inherits the backtest's fill model.** Take-profit fills at the level, stop-loss fills at the observed bid or ask. Bars that touch both levels are resolved by check order (TP first), which is optimistic. Long-side and short-side mark-to-market asymmetries do not affect trade-close paths but do affect the MTM curve you compare against.
6. **The sample is one history.** Trades from a single backtest window share market conditions. Monte Carlo quantifies sampling and sequencing noise inside that window, not outside it.

---

## 6. Recommended workflow

1. Run the backtest and confirm the accounting identity in section 1.
2. Generate paths with `method="bootstrap"` and a moderate `block_size`, using a fixed `seed`.
3. Plot the four panels on independent axes.
4. Report `p_loss`, the final-equity percentile, and the 5th-percentile drawdown. Include the `block_size` sensitivity.
5. Use `method="shuffle"` only when you specifically want a sequencing-risk drawdown view for a fixed set of trades.