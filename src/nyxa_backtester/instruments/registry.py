from .instrument import Instrument

# Populated manually, one entry per symbol, transcribed from each broker's
# MT5 Specification panel. Commission filled in separately (not in MT5's
# spec panel -- see instrument.py docstring). swap_weekday_multipliers must
# be checked per symbol's own Swap rates table, not assumed to always be
# Wednesday=3x.
#
# EURUSD and XAUUSD are filled in from spec screenshots; every other symbol
# is a placeholder still to be transcribed the same way.
SYMBOL_REGISTRY: dict[str, Instrument] = {
    "EURUSD": Instrument(
        symbol="EURUSD",
        digits=5,
        contract_size=100_000,
        commission_per_lot_round_trip=4,
        quote_currency_is_usd=True,          # EURUSD: USD is the quote currency
        volume_step=0.01,
        min_volume=0.01,
        max_volume=500.0,
        swap_long=-0.7,
        swap_short=-1.0,
        swap_weekday_multipliers=(1, 1, 3, 1, 1, 0, 0),  # Mon,Tue,Wed,Thu,Fri,Sat,Sun -- Wed=3x per EURUSD's spec table
    ),
    # "GBPUSD": Instrument(..., quote_currency_is_usd=True),
    # "AUDUSD": Instrument(..., quote_currency_is_usd=True),
    # "USDCAD": Instrument(..., quote_currency_is_usd=False),
    # "USDCHF": Instrument(..., quote_currency_is_usd=False),
    "USDJPY": Instrument(
        symbol="USDJPY",
        digits=3,
        contract_size=100_000,
        commission_per_lot_round_trip=4,     # TODO: confirm -- same $4/lot as EURUSD/XAUUSD, or broker-specific?
        quote_currency_is_usd=False,         # USDJPY: USD is the base, JPY is the quote/profit currency -> tick_value needs price
        volume_step=0.01,
        min_volume=0.01,
        max_volume=500.0,
        swap_long=-0.1,
        swap_short=-0.6,
        swap_weekday_multipliers=(1, 1, 3, 1, 1, 0, 0),
    ),
    "XAUUSD": Instrument(
        symbol="XAUUSD",
        digits=2,
        contract_size=100,
        commission_per_lot_round_trip=4,
        quote_currency_is_usd=True,          # XAUUSD: USD is the quote currency (price = USD per oz)
        volume_step=0.01,
        min_volume=0.01,
        max_volume=500.0,
        swap_long=-12.6,
        swap_short=-4.6,
        swap_weekday_multipliers=(1, 1, 3, 1, 1, 0, 0),
    ),
    # "XAGUSD": Instrument(..., quote_currency_is_usd=True),
    # "US500":  Instrument(..., quote_currency_is_usd=True),
    # "USTEC":  Instrument(..., quote_currency_is_usd=True),
}


def get_instrument(symbol: str) -> Instrument:
    try:
        return SYMBOL_REGISTRY[symbol]
    except KeyError:
        raise KeyError(f"No instrument registered for symbol '{symbol}'")