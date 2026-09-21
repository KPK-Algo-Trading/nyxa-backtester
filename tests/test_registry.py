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