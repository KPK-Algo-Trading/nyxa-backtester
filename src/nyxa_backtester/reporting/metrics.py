from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..portfolio.broker import Broker, ClosedTrade


@dataclass(frozen=True)
class Metrics:
    total_trades: int
    win_rate: float | None          # fraction of trades with pnl > 0
    win_rate_long: float | None
    win_rate_short: float | None
    ev: float | None                # average pnl per trade (account currency)
    ev_long: float | None
    ev_short: float | None
    profit_factor: float | None     # gross wins / gross losses
    profit_factor_long: float | None
    profit_factor_short: float | None
    sharpe: float | None            # annualized, from bar-level mark-to-market equity returns
    cagr: float | None
    max_drawdown: float | None      # positive magnitude
    calmar: float | None            # cagr / max_drawdown


def _win_rate(trades: list[ClosedTrade]) -> float | None:
    if not trades:
        return None
    wins = sum(1 for t in trades if t.pnl > 0)
    return wins / len(trades)


def _ev(trades: list[ClosedTrade]) -> float | None:
    if not trades:
        return None
    return sum(t.pnl for t in trades) / len(trades)


def _profit_factor(trades: list[ClosedTrade]) -> float | None:
    """gross wins / gross losses. None if there are no trades at all.
    float('inf') if there are wins and zero losses (a genuine, if unusual,
    result -- not treated as an error). None (not 0 or inf) if every trade
    had exactly zero pnl -- 0/0 is undefined, not "no edge either way"."""
    if not trades:
        return None
    gross_win = sum(t.pnl for t in trades if t.pnl > 0)
    gross_loss = -sum(t.pnl for t in trades if t.pnl < 0)  # positive magnitude
    if gross_loss == 0:
        return float("inf") if gross_win > 0 else None
    return gross_win / gross_loss


def compute_metrics(broker: Broker, bars_per_year: float, initial_equity: float) -> Metrics:
    """Computes trade-level (win rate, EV, profit factor -- overall, long,
    short) and equity-curve-level (Sharpe, CAGR, max drawdown, Calmar)
    metrics from a Broker's post-backtest state.

    bars_per_year: annualization factor for Sharpe/CAGR, e.g. 252*26 for
    M15 bars on a ~252-trading-day year (per your prior studies'
    convention) -- NOT hardcoded, since it depends on the bar timeframe
    actually used, which varies by study.

    initial_equity: the same value passed to Broker(initial_equity=...) --
    taken explicitly rather than stored on Broker itself, so this module
    stays separate from portfolio.broker rather than requiring another
    edit to an already-closed, already-tested Stage 1 file.

    Every metric that requires trades (or requires a specific side) returns
    None, not 0 or an exception, when there's nothing to compute it from --
    "no data" and "computed a zero" are different things and this module
    doesn't conflate them. Sharpe/Calmar similarly return None if the
    equity curve is too short (<2 points) or has zero variance (no
    meaningful returns to annualize).

    Sharpe uses SIMPLE bar-to-bar returns on the mark-to-market equity
    curve (equity_curve.pct_change()-equivalent, matching prior studies'
    convention), with sample standard deviation (ddof=1) -- a defensible
    but not the only reasonable choice; note it if comparing against a
    tool using population std (ddof=0).
    """
    if bars_per_year <= 0:
        raise ValueError(f"bars_per_year must be positive, got {bars_per_year}")
    if initial_equity <= 0:
        raise ValueError(f"initial_equity must be positive, got {initial_equity}")

    trades = broker.closed_trades
    longs = [t for t in trades if t.direction == "long"]
    shorts = [t for t in trades if t.direction == "short"]

    sharpe = cagr = max_dd = calmar = None
    equity_values = np.array([eq for _, eq in broker.equity_curve], dtype=float)

    if len(equity_values) >= 2:
        returns = np.diff(equity_values) / equity_values[:-1]
        if len(returns) >= 2:
            std = returns.std(ddof=1)
            if std > 0:
                sharpe = float((returns.mean() / std) * np.sqrt(bars_per_year))

        peak_series = np.concatenate(([initial_equity], equity_values))
        running_max = np.maximum.accumulate(peak_series)[1:]
        drawdowns = (equity_values - running_max) / running_max
        max_dd = float(abs(drawdowns.min()))  # abs() avoids a -0.0 result when there's no drawdown at all

        n_bars = len(equity_values)
        if equity_values[-1] > 0:
            with np.errstate(over="ignore"):
                # A short sample annualized against a very large bars_per_year
                # (e.g. minute bars) can legitimately overflow to inf -- that's
                # an honest answer ("this short sample's return, extrapolated
                # for a full year, is astronomically large"), not an error to
                # silently swallow, so we let it through but suppress the
                # noisy overflow warning that comes with computing it.
                cagr = float((equity_values[-1] / initial_equity) ** (bars_per_year / n_bars) - 1)

        if max_dd is not None and max_dd > 0 and cagr is not None:
            calmar = cagr / max_dd

    return Metrics(
        total_trades=len(trades),
        win_rate=_win_rate(trades),
        win_rate_long=_win_rate(longs),
        win_rate_short=_win_rate(shorts),
        ev=_ev(trades),
        ev_long=_ev(longs),
        ev_short=_ev(shorts),
        profit_factor=_profit_factor(trades),
        profit_factor_long=_profit_factor(longs),
        profit_factor_short=_profit_factor(shorts),
        sharpe=sharpe,
        cagr=cagr,
        max_drawdown=max_dd,
        calmar=calmar,
    )

def equity_rolling_volatility(broker: Broker, window: int = 20, annualize_factor: int | None = None, ddof: int = 1) -> pd.Series:
    bar_idx, equity_vals = zip(*broker.equity_curve)
    equity = pd.Series(equity_vals, index=pd.Index(bar_idx, name="bar_index"))

    log_ret = np.log(equity / equity.shift(1)).replace([np.inf, -np.inf], np.nan)
    vol = log_ret.rolling(window).std(ddof=ddof)

    if annualize_factor:
        vol = vol * np.sqrt(annualize_factor)

    return vol