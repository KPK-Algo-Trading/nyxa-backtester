import pytest

from nyxa_backtester import SYMBOL_REGISTRY, get_instrument


def test_expected_symbols_are_registered():
    assert "EURUSD" in SYMBOL_REGISTRY
    assert "XAUUSD" in SYMBOL_REGISTRY
    assert "USDJPY" in SYMBOL_REGISTRY


def test_get_instrument_returns_matching_symbol():
    eur = get_instrument("EURUSD")
    assert eur.symbol == "EURUSD"
    xau = get_instrument("XAUUSD")
    assert xau.symbol == "XAUUSD"
    jpy = get_instrument("USDJPY")
    assert jpy.symbol == "USDJPY"


def test_get_instrument_unknown_symbol_raises_keyerror_with_message():
    with pytest.raises(KeyError, match="NOTASYMBOL"):
        get_instrument("NOTASYMBOL")


def test_registry_entries_pass_their_own_validation():
    # Redundant with Instrument's own __post_init__ (which already ran at
    # construction time), but exists as a canary: if someone edits
    # registry.py by hand and introduces a typo that Instrument doesn't
    # currently validate, this is the test that should be extended to catch it.
    for symbol, instrument in SYMBOL_REGISTRY.items():
        assert instrument.symbol == symbol
        assert instrument.point_size > 0


def test_registry_entries_have_leverage_set():
    # Every currently-registered symbol was given an explicit leverage in
    # registry.py (even if it's a TODO-flagged placeholder value) -- this
    # canary catches a future entry that's added without one, which would
    # silently make required_margin() unusable for that symbol rather than
    # failing at registration time.
    for symbol, instrument in SYMBOL_REGISTRY.items():
        assert instrument.leverage is not None, (
            f"{symbol}: no leverage set -- required_margin() will raise "
            f"for this instrument until one is added in registry.py"
        )
        assert instrument.leverage > 0


def test_eurusd_and_usdjpy_required_margin_both_resolve_with_registry_leverage():
    # One from each price-need branch (see instrument.py's required_margin
    # docstring) -- confirms the registry's leverage values are actually
    # usable end-to-end, not just present.
    eur = get_instrument("EURUSD")
    assert eur.required_margin(lots=0.1, price=1.10) > 0

    jpy = get_instrument("USDJPY")
    assert jpy.required_margin(lots=0.1) > 0