import pytest

from nyxa_backtester.instruments.instrument import Instrument
from nyxa_backtester.instruments.registry import get_instrument


# ---------------------------------------------------------------------------
# Real registry data: EURUSD, XAUUSD
# ---------------------------------------------------------------------------

def test_eurusd_point_size_from_digits():
    eur = get_instrument("EURUSD")
    assert eur.digits == 5
    assert eur.point_size == pytest.approx(0.00001)


def test_eurusd_tick_value_is_static_usd_quote():
    eur = get_instrument("EURUSD")
    assert eur.quote_currency_is_usd is True
    # 0.00001 * 100_000 = 1.0 USD per point per lot
    assert eur.tick_value() == pytest.approx(1.0)
    # price argument, if passed, is irrelevant for a USD-quote symbol
    assert eur.tick_value(price=1.10) == pytest.approx(1.0)


def test_eurusd_swap_weekday_multipliers():
    eur = get_instrument("EURUSD")
    # Mon, Tue, Wed, Thu, Fri, Sat, Sun
    assert eur.swap_multiplier_for_weekday(0) == 1  # Mon
    assert eur.swap_multiplier_for_weekday(1) == 1  # Tue
    assert eur.swap_multiplier_for_weekday(2) == 3  # Wed -- triple swap
    assert eur.swap_multiplier_for_weekday(3) == 1  # Thu
    assert eur.swap_multiplier_for_weekday(4) == 1  # Fri
    assert eur.swap_multiplier_for_weekday(5) == 0  # Sat -- market closed
    assert eur.swap_multiplier_for_weekday(6) == 0  # Sun -- market closed


def test_eurusd_pnl_for_move_long():
    eur = get_instrument("EURUSD")
    # +50 pips = +500 points, 1 lot, tick_value=1.0 -> +500 USD
    diff = 1.1050 - 1.1000
    assert eur.pnl_for_move(diff, lots=1.0) == pytest.approx(500.0, abs=1e-6)


def test_eurusd_pnl_for_move_short_uses_caller_supplied_sign():
    eur = get_instrument("EURUSD")
    # Caller passes (entry - exit) for a short so a favorable move is positive
    diff = 1.1000 - 1.0950
    assert eur.pnl_for_move(diff, lots=1.0) == pytest.approx(500.0, abs=1e-6)
    # An unfavorable short move (price rose) comes out negative
    diff_adverse = 1.1000 - 1.1050
    assert eur.pnl_for_move(diff_adverse, lots=1.0) == pytest.approx(-500.0, abs=1e-6)


def test_eurusd_pnl_for_move_scales_with_lots():
    eur = get_instrument("EURUSD")
    diff = 1.1050 - 1.1000
    assert eur.pnl_for_move(diff, lots=2.0) == pytest.approx(1000.0, abs=1e-6)


def test_eurusd_required_margin_uses_price_since_base_isnt_usd():
    eur = get_instrument("EURUSD")
    assert eur.leverage is not None and eur.leverage > 0
    # notional_usd = lots * contract_size * price = 1.0 * 100_000 * 1.10 = 110_000
    # margin = notional_usd / leverage
    assert eur.required_margin(lots=1.0, price=1.10) == pytest.approx(110_000 / eur.leverage, rel=1e-6)


def test_eurusd_required_margin_requires_price():
    eur = get_instrument("EURUSD")
    with pytest.raises(ValueError):
        eur.required_margin(lots=1.0)  # quote_currency_is_usd=True -- price needed to convert contract_size (EUR) to USD


def test_eurusd_required_margin_scales_with_lots():
    eur = get_instrument("EURUSD")
    single = eur.required_margin(lots=1.0, price=1.10)
    double = eur.required_margin(lots=2.0, price=1.10)
    assert double == pytest.approx(single * 2)


def test_xauusd_point_size_from_digits():
    xau = get_instrument("XAUUSD")
    assert xau.digits == 2
    assert xau.point_size == pytest.approx(0.01)


def test_xauusd_tick_value_is_static_usd_quote():
    xau = get_instrument("XAUUSD")
    assert xau.quote_currency_is_usd is True
    # 0.01 * 100 = 1.0 USD per point per lot
    assert xau.tick_value() == pytest.approx(1.0)


def test_xauusd_required_margin_uses_its_own_leverage():
    xau = get_instrument("XAUUSD")
    assert xau.leverage is not None and xau.leverage > 0
    # notional_usd = 1.0 * 100 * 2000.00 = 200_000; margin = notional_usd / leverage
    assert xau.required_margin(lots=1.0, price=2000.00) == pytest.approx(200_000 / xau.leverage)


def test_usdjpy_point_size_from_digits():
    jpy = get_instrument("USDJPY")
    assert jpy.digits == 3
    assert jpy.point_size == pytest.approx(0.001)


def test_usdjpy_tick_value_requires_price():
    jpy = get_instrument("USDJPY")
    assert jpy.quote_currency_is_usd is False
    with pytest.raises(ValueError):
        jpy.tick_value()  # USD-base symbol -- must not silently return a wrong number without a price


def test_usdjpy_tick_value_converts_using_price():
    jpy = get_instrument("USDJPY")
    # point_size 0.001 * contract_size 100_000 = 100 (JPY per point per lot)
    # converted to USD by dividing by price: 100 / 150.00 = 0.6667
    assert jpy.tick_value(price=150.00) == pytest.approx(100 / 150.00, rel=1e-6)


def test_usdjpy_swap_weekday_multipliers():
    jpy = get_instrument("USDJPY")
    assert jpy.swap_multiplier_for_weekday(2) == 3  # Wed -- triple swap, same convention as EURUSD
    assert jpy.swap_multiplier_for_weekday(5) == 0  # Sat -- market closed


def test_usdjpy_pnl_for_move_requires_price():
    jpy = get_instrument("USDJPY")
    diff = 150.50 - 150.00
    with pytest.raises(ValueError):
        jpy.pnl_for_move(diff, lots=1.0)  # USD-base symbol -- must not silently return a wrong number


def test_usdjpy_pnl_for_move_converts_using_price():
    jpy = get_instrument("USDJPY")
    diff = 150.50 - 150.00
    # points_moved = 0.50/0.001 = 500; tick_value(150.50) = 100/150.50
    expected = 500 * (100 / 150.50)
    assert jpy.pnl_for_move(diff, lots=1.0, price=150.50) == pytest.approx(expected, rel=1e-6)


def test_usdjpy_required_margin_does_not_need_price():
    """USDJPY's base currency IS USD, so contract_size (100_000) is already
    a USD notional -- the opposite of tick_value(), which is the one that
    needs price for this symbol."""
    jpy = get_instrument("USDJPY")
    assert jpy.leverage is not None and jpy.leverage > 0
    # notional_usd = lots * contract_size = 1.0 * 100_000 = 100_000
    expected = 100_000 / jpy.leverage
    assert jpy.required_margin(lots=1.0) == pytest.approx(expected, rel=1e-6)
    # passing a price anyway must not change the result or raise
    assert jpy.required_margin(lots=1.0, price=150.00) == pytest.approx(expected, rel=1e-6)


def test_get_instrument_unknown_symbol_raises():
    with pytest.raises(KeyError):
        get_instrument("NOTASYMBOL")


# ---------------------------------------------------------------------------
# tick_value: USD-base path (no real symbol filled in yet -- e.g. USDJPY --
# so this uses a synthetic Instrument to test the logic now rather than
# waiting until a real USD-base symbol is transcribed)
# ---------------------------------------------------------------------------

def _synthetic_usd_base_instrument(**overrides) -> Instrument:
    defaults = dict(
        symbol="USDXXX_TEST",
        digits=3,
        contract_size=100_000,
        commission_per_lot_round_trip=4.0,
        quote_currency_is_usd=False,
    )
    defaults.update(overrides)
    return Instrument(**defaults)


def test_usd_base_tick_value_requires_price():
    inst = _synthetic_usd_base_instrument()
    with pytest.raises(ValueError):
        inst.tick_value()  # no price given -> must raise, not silently return a wrong number


def test_usd_base_tick_value_converts_using_price():
    # digits=3 -> point_size = 0.001; contract_size = 100_000
    # at price=150.00 (e.g. a JPY-like quote level):
    # tick_value = (0.001 * 100_000) / 150.00 = 100 / 150 = 0.6667 USD/point/lot
    inst = _synthetic_usd_base_instrument()
    assert inst.tick_value(price=150.00) == pytest.approx(100 / 150, rel=1e-6)


def test_usd_base_tick_value_rejects_nonpositive_price():
    inst = _synthetic_usd_base_instrument()
    with pytest.raises(ValueError):
        inst.tick_value(price=0)
    with pytest.raises(ValueError):
        inst.tick_value(price=-1.0)


def test_usd_base_pnl_for_move_requires_price():
    inst = _synthetic_usd_base_instrument()
    with pytest.raises(ValueError):
        inst.pnl_for_move(price_diff=0.500, lots=1.0)


# ---------------------------------------------------------------------------
# required_margin: leverage validation and both price-need branches
# ---------------------------------------------------------------------------

def _synthetic_usd_quote_instrument(**overrides) -> Instrument:
    defaults = dict(
        symbol="XXXUSD_TEST",
        digits=5,
        contract_size=100_000,
        commission_per_lot_round_trip=4.0,
        quote_currency_is_usd=True,
    )
    defaults.update(overrides)
    return Instrument(**defaults)


def test_leverage_defaults_to_none():
    inst = _synthetic_usd_quote_instrument()
    assert inst.leverage is None


def test_required_margin_raises_if_leverage_not_set():
    inst = _synthetic_usd_quote_instrument()  # leverage=None -- not passed
    with pytest.raises(ValueError):
        inst.required_margin(lots=1.0, price=1.10)


def test_required_margin_usd_quote_needs_price_usd_base_does_not():
    quote_usd = _synthetic_usd_quote_instrument(leverage=30.0)
    with pytest.raises(ValueError):
        quote_usd.required_margin(lots=1.0)  # price missing -- base currency isn't USD, can't convert notional

    base_usd = _synthetic_usd_base_instrument(leverage=30.0)
    # no price needed -- contract_size is already a USD notional
    assert base_usd.required_margin(lots=1.0) == pytest.approx(100_000 / 30, rel=1e-6)


def test_required_margin_rejects_nonpositive_price():
    inst = _synthetic_usd_quote_instrument(leverage=30.0)
    with pytest.raises(ValueError):
        inst.required_margin(lots=1.0, price=0)
    with pytest.raises(ValueError):
        inst.required_margin(lots=1.0, price=-1.0)


def test_required_margin_higher_leverage_means_lower_margin():
    low_leverage = _synthetic_usd_quote_instrument(leverage=10.0)
    high_leverage = _synthetic_usd_quote_instrument(leverage=100.0)
    assert low_leverage.required_margin(lots=1.0, price=1.10) > high_leverage.required_margin(lots=1.0, price=1.10)


# ---------------------------------------------------------------------------
# __post_init__ validation
# ---------------------------------------------------------------------------

def _minimal_valid_kwargs(**overrides) -> dict:
    defaults = dict(
        symbol="TEST",
        digits=5,
        contract_size=100_000,
        commission_per_lot_round_trip=4.0,
        quote_currency_is_usd=True,
    )
    defaults.update(overrides)
    return defaults


def test_valid_instrument_constructs_without_error():
    inst = Instrument(**_minimal_valid_kwargs())
    assert inst.symbol == "TEST"


@pytest.mark.parametrize("digits", [0, -1, -5])
def test_rejects_nonpositive_digits(digits):
    with pytest.raises(ValueError):
        Instrument(**_minimal_valid_kwargs(digits=digits))


@pytest.mark.parametrize("contract_size", [0, -1, -100_000])
def test_rejects_nonpositive_contract_size(contract_size):
    with pytest.raises(ValueError):
        Instrument(**_minimal_valid_kwargs(contract_size=contract_size))


@pytest.mark.parametrize("volume_step", [0, -0.01])
def test_rejects_nonpositive_volume_step(volume_step):
    with pytest.raises(ValueError):
        Instrument(**_minimal_valid_kwargs(volume_step=volume_step))


@pytest.mark.parametrize("min_volume", [0, -0.01])
def test_rejects_nonpositive_min_volume(min_volume):
    with pytest.raises(ValueError):
        Instrument(**_minimal_valid_kwargs(min_volume=min_volume))


def test_rejects_max_volume_below_min_volume():
    with pytest.raises(ValueError):
        Instrument(**_minimal_valid_kwargs(min_volume=1.0, max_volume=0.5))


def test_rejects_negative_commission():
    with pytest.raises(ValueError):
        Instrument(**_minimal_valid_kwargs(commission_per_lot_round_trip=-4.0))


def test_allows_none_commission_as_explicit_placeholder():
    # None is the deliberate "not yet filled in" placeholder -- must NOT raise,
    # unlike a negative number, which is always wrong.
    inst = Instrument(**_minimal_valid_kwargs(commission_per_lot_round_trip=None))
    assert inst.commission_per_lot_round_trip is None


def test_rejects_wrong_length_swap_weekday_multipliers():
    with pytest.raises(ValueError):
        Instrument(**_minimal_valid_kwargs(swap_weekday_multipliers=(1, 1, 1)))


def test_rejects_negative_swap_weekday_multiplier():
    with pytest.raises(ValueError):
        Instrument(**_minimal_valid_kwargs(
            swap_weekday_multipliers=(1, 1, -3, 1, 1, 0, 0)
        ))


def test_swap_multiplier_for_weekday_rejects_out_of_range():
    inst = Instrument(**_minimal_valid_kwargs())
    with pytest.raises(ValueError):
        inst.swap_multiplier_for_weekday(7)
    with pytest.raises(ValueError):
        inst.swap_multiplier_for_weekday(-1)


def test_allows_none_leverage_as_explicit_not_modeled_placeholder():
    # None is the deliberate "leverage not modeled for this instrument"
    # placeholder -- must NOT raise, and must reproduce every prior
    # version's behavior (no margin constraint at all).
    inst = Instrument(**_minimal_valid_kwargs(leverage=None))
    assert inst.leverage is None


@pytest.mark.parametrize("leverage", [0, -1, -30.0])
def test_rejects_nonpositive_leverage(leverage):
    with pytest.raises(ValueError):
        Instrument(**_minimal_valid_kwargs(leverage=leverage))


def test_accepts_positive_leverage():
    inst = Instrument(**_minimal_valid_kwargs(leverage=30.0))
    assert inst.leverage == pytest.approx(30.0)