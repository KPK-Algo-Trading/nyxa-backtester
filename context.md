# nyxa-backtester: context for an AI assistant

Internal Python backtesting library for FX / metals / index-CFD strategies on MT5 CSV data (USD account).
Use only the functions listed here; if something is not listed, ask instead of inventing it.
Where the older docs and the example scripts disagree, **the example scripts reflect the current code** (see "Discrepancies").

## Conventions (always follow)
- Import with `from nyxa_backtester import *` (also exposes `plt`); data lives in `data/<TICKER>.csv`.
- CSV columns: datetime index, `open, high, low, close, tick_volume, spread` (spread in **points**, per bar). Timestamps are broker server time, not UTC.
- **No look-ahead:** a signal on bar `t` (using data up to `t`'s close) fills at bar `t+1`'s open. Never use bar `t+1` data to decide.
- Costs are **positive magnitudes** (subtracted from equity) except `swap_cost`, which is **signed** (credit positive).
- `Broker.equity` is realized equity only; mark-to-market is computed separately.
- Position directions are the strings `"long"` / `"short"`. `position_id` is an int the caller assigns and **must be unique**.
- Metrics are split overall/long/short; `None` means "no data", not zero.

## Pipeline
```python
data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))   # (path, sep=',', index_col=0, parse_dates=True)
data = resample_data(data, "1h")                        # default OHLC + tick_volume sum; extra columns (spread) use last()
data = validate_data(data)                              # drops duplicates / invalid OHLC, requires datetime index
eur  = get_instrument("EURUSD")                         # registered: EURUSD, XAUUSD, USDJPY only (others stubbed)
```

## Instruments (frozen dataclass, `get_instrument(symbol)`)
Fields: `symbol, digits, contract_size, commission_per_lot_round_trip, quote_currency_is_usd, volume_step, min_volume, max_volume, swap_long, swap_short, swap_weekday_multipliers (Mon..Sun), leverage`.
- `point_size` (= 10**-digits); `tick_value(price=None)` = USD per point per 1 lot (USD-**base** symbols like USDJPY **need `price`**).
- `pnl_for_move(price_diff, lots, price=None)`: pass `exit-entry` for longs, `entry-exit` for shorts.
- `required_margin(lots, price=None)`: price needed only for USD-**quote** symbols (opposite of `tick_value`). **Not wired into Broker yet.**
- `None` for commission/leverage means "not filled in" and raises when used.

## Fills (`execution/fills.py`)
- `entry_fill_price(bars, signal_bar_index) -> (entry_bar_index, price)`: next-bar open.
- `round_lots(desired, instrument)`: rounds down to volume_step; raises below min_volume; clips at max_volume.
- `check_bar_exit(bar, direction, stop_loss, take_profit) -> BarExit | None`: one bar. Stop is a stop order (gap fills at the worse open), TP is a limit (fills at TP), stop wins on same-bar conflict.
- `simulate_exit(bars, entry_bar_index, direction, stop_loss, take_profit) -> Exit | None`: fixed bracket, entry bar inclusive.
- For trailing stops / time exits, own the loop and call `check_bar_exit` per bar.

## Costs (`execution/costs.py`, all USD)
`spread_cost(inst, lots, spread_points, price=None)`, `commission_cost(inst, lots)`, `slippage_cost(inst, lots, slippage_points, price=None)`,
`total_entry_exit_cost(inst, lots, spread_points, slippage_points, price=None)` (spread + commission + slippage, **excludes swap**),
`swap_cost(inst, lots, direction, date, price=None)` (one night, signed). Slippage model (fixed/bps/ATR) is the caller's choice, in points.

## Broker (state machine, no loop of its own; you drive it per bar)
```python
broker = Broker(initial_equity, stop_out_equity=0.0)
broker.open_position(position_id, instrument, direction, lots, entry_price, entry_bar_index, stop_loss, take_profit, entry_cost)
broker.close_position(position_id, exit_price, exit_bar_index, exit_type, exit_cost) -> ClosedTrade
broker.apply_swap(position_id, trade_date, price=None) -> float          # call only on a rollover bar
broker.mark_to_market_equity({"EURUSD": close, ...})                    # pure, prices dict keyed by symbol
broker.check_margin_call({"EURUSD": close}, bar_index) -> bool           # clamps equity at stop_out, sets stopped_out
broker.record_equity(bar_index, {"EURUSD": close})                       # call every bar
broker.check_for_exits(instrument, bar_index, current_price, exit_costs, spread_points)  # see known issues
broker.get_position(id) / get_all_positions() / .equity / .equity_curve / .closed_trades / .stopped_out
```
Once `stopped_out`, `open_position` refuses new trades.

## Standard loop (condensed from `ema_crossover.py`)
```python
broker = Broker(100_000)
for t in range(1, len(data) - 1):
    row, nxt = data.iloc[t], data.iloc[t + 1]
    if entry_signal(t) and not broker.get_all_positions():
        sl, tp = nxt["open"] - d, nxt["open"] + 2 * d
        stop_pts = abs(nxt["open"] - sl) / eur.point_size
        lots = round_lots(100.0 / (stop_pts * eur.tick_value(nxt["open"])), eur)   # fixed $100 risk
        cost = total_entry_exit_cost(eur, lots, spread_points=row["spread"], slippage_points=5)
        broker.open_position(1, eur, "long", lots, nxt["open"], t + 1, sl, tp, cost)
    broker.check_for_exits(eur, t, row["close"], 0.0, row["spread"])
    broker.check_margin_call({"EURUSD": row["close"]}, t)
    broker.record_equity(t, {"EURUSD": row["close"]})
m = compute_metrics(broker, bars_per_year=252 * 24, initial_equity=100_000)   # 1h bars; M1: 252*24*60
```
There is also a higher-level `run_backtest(data, instrument, strategy_fn, sizing_fn, initial_equity)` where `strategy_fn(view)` returns `Signal(direction, stop_loss, take_profit)` or `None` (`view.current_index`, `view.get("close")`) and `sizing_fn(equity, instrument, entry_price, stop_loss) -> lots`. Returns a `Broker`.

## Metrics and Monte Carlo
- `compute_metrics(broker, bars_per_year, initial_equity) -> Metrics`: `total_trades; win_rate, ev, profit_factor` each with `_long` / `_short`; `sharpe, cagr, max_drawdown (positive), calmar`. Sharpe uses simple bar returns, `ddof=1`. `profit_factor` can be `inf` (wins, no losses).
- `generate_monte_carlo_paths(broker, initial_equity, paths, method="bootstrap"|"shuffle", block_size=1, seed=None)` -> list of `(trade_number, equity)` paths. Shuffle cannot change final equity (only drawdown); use block bootstrap (block_size 5-20) by default; report `p_loss`, final-equity percentile, 5th-percentile drawdown. Trade-close paths understate intra-trade drawdown.
- Plots (no `show()` inside): `plot_equity_curve(broker, ax)`, `plot_monte_carlo(paths, ax)`, `plot_final_equity_distribution(paths, ax)`, `plot_max_drawdown_distribution(paths, ax)`, `equity_rolling_volatility(broker, window, annualize_factor)`, `plot_portfolio_volatility(vol)`. Use a 2x2 grid with **independent axes** (never `sharex`).

## Indicators
`calculate_ema(close, window)`, `calculate_sma(close, window)`, `calculate_atr(close, high, low, period=14)` (note argument order),
`calculate_adx(high, low, close, lookback=14) -> (pdi, mdi, adx)`, `keltner_channels(close, atr, period, mult) -> (middle, upper, lower)`,
`calculate_vwap(close, tick_volume)`, `calculate_vwap_reanchor(close, tick_volume)`, `vwap_bands(vwap, std, mult) -> (upper, lower)`, `plot_vwap(vwap, close) -> ax`;
`from nyxa_backtester.indicators.helper_functions import calculate_vwap_std, get_daily_anchor`.

## Time handling (`time_utils.py`, separate helper)
- Server clock = **New York time + 7h** (UTC+2 / UTC+3 on **US DST dates**). Server midnight = 17:00 New York = the FX day/rollover roll.
- Order: `import -> resample (server clock) -> unify_time(df) (naive -> tz-aware UTC) -> validate`. Resample **before** unifying so H4/D1 bars match MT5.
- Define sessions in each market's own zone, e.g. `df.index.tz_convert("Europe/London").strftime("%H:%M") == "08:00"`; London 08:00 = 07:00 UTC in summer; Tokyo 09:00 = 00:00 UTC. Helpers: `unify_time, utc_to_server_time, session_open_flags, in_session_window, minutes_since_open`.
- In an open-function use only `df.iloc[:i]` and `df.open.iloc[i]`, never `high/low/close` of bar `i` or later.
- **Gotcha:** after `unify_time`, the "00:00 rollover bar" test used for `apply_swap` no longer works on a UTC index. Detect rollover on the server clock (`utc_to_server_time(index)`, hour == 0) or at 17:00 New York.

## Known issues and discrepancies
- `open_position` does not reject a reused `position_id` (silently overwrites). `check_margin_call` records `pnl == 0` for all but the first position when liquidating several at once (total equity is still correct).
- `check_for_exits` is flagged as buggy in the docs (unit mismatch with spread, ask-side short formula, possible double close). Prefer calling `check_bar_exit` yourself and `close_position`, unless you have confirmed the fix.
- `broker.md` documents single-price signatures (`mark_to_market_equity(current_price)`); the current examples pass a **dict of prices by symbol** and give `check_for_exits` an instrument as first argument. Follow the examples.
- `costs.md` describes rollover as UTC+3 / 00:00; the clock audit found NY+7 (offset changes with US DST).
- Account currency is USD only; cross pairs without a USD leg are unsupported. Only EURUSD, XAUUSD and USDJPY are registered; leverage values are placeholders.
- Margin/leverage is not enforced when opening positions.