import pytest

from nyxa_backtester.portfolio.broker import Broker, ClosedTrade
from nyxa_backtester.reporting.metrics import compute_metrics, Metrics


def _trade(direction, pnl, entry_bar=1, exit_bar=2, exit_type="take_profit"):
    return ClosedTrade(
        instrument_symbol="EURUSD", direction=direction, lots=0.1,
        entry_price=1.10, entry_bar_index=entry_bar,
        exit_price=1.11, exit_bar_index=exit_bar,
        exit_type=exit_type, pnl=pnl,
    )


def _broker_with(trades=None, curve=None, initial_equity=10_000):
    b = Broker(initial_equity=initial_equity)
    if trades is not None:
        b.closed_trades = trades
    if curve is not None:
        b.equity_curve = list(enumerate(curve)) if not isinstance(curve[0], tuple) else curve
    return b


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

def test_rejects_nonpositive_bars_per_year():
    b = _broker_with(trades=[], curve=[10_000, 10_000])
    with pytest.raises(ValueError):
        compute_metrics(b, bars_per_year=0, initial_equity=10_000)
    with pytest.raises(ValueError):
        compute_metrics(b, bars_per_year=-252, initial_equity=10_000)


def test_rejects_nonpositive_initial_equity():
    b = _broker_with(trades=[], curve=[10_000, 10_000])
    with pytest.raises(ValueError):
        compute_metrics(b, bars_per_year=252, initial_equity=0)
    with pytest.raises(ValueError):
        compute_metrics(b, bars_per_year=252, initial_equity=-100)


# ---------------------------------------------------------------------------
# Trade-level metrics: win_rate, ev, profit_factor -- overall / long / short
# ---------------------------------------------------------------------------

def test_win_rate_ev_profit_factor_hand_computed():
    trades = [
        _trade("long", 100.0),
        _trade("long", 50.0),
        _trade("long", -100.0),
        _trade("short", 100.0),
        _trade("short", -50.0),
    ]
    b = _broker_with(trades=trades, curve=[10_000 + 10 * i for i in range(20)])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)

    assert m.total_trades == 5
    assert m.win_rate == pytest.approx(3 / 5)
    assert m.win_rate_long == pytest.approx(2 / 3)
    assert m.win_rate_short == pytest.approx(1 / 2)

    assert m.ev == pytest.approx((100 + 50 - 100 + 100 - 50) / 5)
    assert m.ev_long == pytest.approx((100 + 50 - 100) / 3)
    assert m.ev_short == pytest.approx((100 - 50) / 2)

    assert m.profit_factor == pytest.approx((100 + 50 + 100) / (100 + 50))
    assert m.profit_factor_long == pytest.approx((100 + 50) / 100)
    assert m.profit_factor_short == pytest.approx(100 / 50)


def test_zero_pnl_trade_counts_as_neither_win_nor_loss():
    trades = [_trade("long", 100.0), _trade("long", 0.0), _trade("long", -100.0)]
    b = _broker_with(trades=trades, curve=[10_000, 10_000, 10_000, 10_000])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    # only 1 of 3 trades has pnl > 0
    assert m.win_rate == pytest.approx(1 / 3)
    # gross_win=100, gross_loss=100 -> profit_factor=1.0 (the zero-pnl trade contributes to neither)
    assert m.profit_factor == pytest.approx(1.0)


def test_no_trades_returns_none_for_all_trade_metrics():
    b = _broker_with(trades=[], curve=[10_000, 10_000])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.total_trades == 0
    assert m.win_rate is None
    assert m.win_rate_long is None
    assert m.win_rate_short is None
    assert m.ev is None
    assert m.ev_long is None
    assert m.ev_short is None
    assert m.profit_factor is None
    assert m.profit_factor_long is None
    assert m.profit_factor_short is None


def test_only_long_trades_short_metrics_are_none():
    trades = [_trade("long", 100.0), _trade("long", -50.0)]
    b = _broker_with(trades=trades, curve=[10_000, 10_050, 10_000])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.win_rate_long is not None
    assert m.win_rate_short is None
    assert m.ev_short is None
    assert m.profit_factor_short is None


def test_only_short_trades_long_metrics_are_none():
    trades = [_trade("short", 100.0), _trade("short", -50.0)]
    b = _broker_with(trades=trades, curve=[10_000, 10_050, 10_000])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.win_rate_short is not None
    assert m.win_rate_long is None
    assert m.ev_long is None
    assert m.profit_factor_long is None


def test_all_wins_profit_factor_is_infinite():
    trades = [_trade("long", 100.0), _trade("long", 50.0)]
    b = _broker_with(trades=trades, curve=[10_000, 10_100, 10_150])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.profit_factor == float("inf")
    assert m.win_rate == pytest.approx(1.0)


def test_all_losses_profit_factor_is_zero():
    trades = [_trade("long", -100.0), _trade("long", -50.0)]
    b = _broker_with(trades=trades, curve=[10_000, 9_900, 9_850])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.profit_factor == pytest.approx(0.0)
    assert m.win_rate == pytest.approx(0.0)


def test_all_zero_pnl_profit_factor_is_none_not_zero_or_inf():
    trades = [_trade("long", 0.0), _trade("long", 0.0)]
    b = _broker_with(trades=trades, curve=[10_000, 10_000, 10_000])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    # 0/0 is genuinely undefined -- must not silently become 0.0 or inf
    assert m.profit_factor is None


# ---------------------------------------------------------------------------
# Equity-curve-level metrics: Sharpe, CAGR, max_drawdown, Calmar
# ---------------------------------------------------------------------------

def test_max_drawdown_hand_computed():
    curve = [10_000, 10_500, 11_000, 10_200, 9_800, 10_100, 10_800, 11_500]
    b = _broker_with(trades=[], curve=curve)
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    expected_dd = (11_000 - 9_800) / 11_000
    assert m.max_drawdown == pytest.approx(expected_dd)


def test_monotonic_growth_has_zero_drawdown_not_negative_zero():
    curve = [10_000 + 10 * i for i in range(10)]
    b = _broker_with(trades=[], curve=curve)
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.max_drawdown == 0.0
    assert str(m.max_drawdown) == "0.0"  # not "-0.0"


def test_zero_drawdown_means_calmar_is_none():
    curve = [10_000 + 10 * i for i in range(10)]
    b = _broker_with(trades=[], curve=curve)
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.max_drawdown == 0.0
    assert m.calmar is None


def test_calmar_is_cagr_divided_by_max_drawdown():
    curve = [10_000, 10_500, 11_000, 10_200, 9_800, 10_100, 10_800, 11_500]
    b = _broker_with(trades=[], curve=curve)
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.calmar == pytest.approx(m.cagr / m.max_drawdown)


def test_cagr_uses_initial_equity_not_first_curve_point():
    # first curve point can differ from initial_equity (e.g. cost already
    # deducted by bar 0) -- CAGR must reference the caller's initial_equity
    curve = [9_990, 10_000, 10_100]  # first point already reflects an entry cost
    b = _broker_with(trades=[], curve=curve)
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    expected_cagr = (10_100 / 10_000) ** (252 / 3) - 1
    assert m.cagr == pytest.approx(expected_cagr)


def test_sharpe_is_none_for_empty_equity_curve():
    b = _broker_with(trades=[], curve=None)
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.sharpe is None
    assert m.cagr is None
    assert m.max_drawdown is None
    assert m.calmar is None


def test_sharpe_is_none_for_single_point_curve():
    b = _broker_with(trades=[], curve=[10_000])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.sharpe is None


def test_sharpe_is_none_for_two_point_curve_no_runtime_warning(recwarn):
    # A 2-point curve gives exactly 1 return -- ddof=1 std needs >=2 samples,
    # so this must return None cleanly, not raise/warn from NumPy.
    b = _broker_with(trades=[], curve=[10_000, 10_050])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.sharpe is None
    assert len(recwarn) == 0


def test_sharpe_is_none_for_constant_equity_zero_variance():
    b = _broker_with(trades=[], curve=[10_000, 10_000, 10_000, 10_000])
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.sharpe is None


def test_sharpe_positive_for_consistently_rising_equity():
    curve = [10_000 + 50 * i for i in range(10)]
    b = _broker_with(trades=[], curve=curve)
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.sharpe is not None
    assert m.sharpe > 0


def test_sharpe_negative_for_consistently_falling_equity():
    curve = [10_000 - 50 * i for i in range(10)]
    b = _broker_with(trades=[], curve=curve)
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert m.sharpe is not None
    assert m.sharpe < 0


def test_bars_per_year_scales_sharpe_and_cagr():
    curve = [10_000 + 50 * i for i in range(10)]
    b = _broker_with(trades=[], curve=curve)
    m_low = compute_metrics(b, bars_per_year=12, initial_equity=10_000)
    m_high = compute_metrics(b, bars_per_year=252 * 24 * 60, initial_equity=10_000)
    assert m_high.sharpe > m_low.sharpe > 0
    assert m_high.cagr > m_low.cagr


# ---------------------------------------------------------------------------
# Full Metrics dataclass sanity
# ---------------------------------------------------------------------------

def test_returns_a_metrics_instance_with_all_fields():
    trades = [_trade("long", 100.0)]
    curve = [10_000, 10_050, 10_100]
    b = _broker_with(trades=trades, curve=curve)
    m = compute_metrics(b, bars_per_year=252, initial_equity=10_000)
    assert isinstance(m, Metrics)
    assert m.total_trades == 1