from .instrument import Instrument

# ---------------------------------------------------------------------------
# The5ers (MT5). Leverage depends on the challenge program:
#   High Stakes : FX 100, metals 15   | Hyper Growth: FX 30, metals 10
#   Bootcamp    : 10 on everything
# Indices leverage is NOT confirmed -- check in your MT5 spec panel.
# ---------------------------------------------------------------------------
_FX_LEV = 100.0
_METAL_LEV = 15.0
_INDEX_LEV = 15.0  # UNVERIFIED

# Confirmed on the5ers.com/asset-specifications (Forex): contract 100,000,
# min lot 0.01, step 0.01, commission $4/lot round trip.
#
# swap_long / swap_short: 0.0 = NOT YET TRANSCRIBED (unknown, not "no swap").
# Real swaps are non-zero, so backtests on symbols still at 0.0 will
# understate holding costs. Copy them from MT5 (Market Watch -> Specification).
# Rollover multipliers (Wed=3x) also need checking per symbol; index CFDs
# often triple on Friday instead.
_WED3 = (1, 1, 3, 1, 1, 0, 0)  # Mon..Sun

SYMBOL_REGISTRY: dict[str, Instrument] = {
    "EURUSD": Instrument(
        symbol="EURUSD", 
        digits=5, 
        contract_size=100_000,
        commission_per_lot_round_trip=4, 
        quote_currency_is_usd=True,
        volume_step=0.01, 
        min_volume=0.01, 
        max_volume=500.0,
        swap_long=-0.7, 
        swap_short=-1.0, 
        swap_weekday_multipliers=_WED3,
        leverage=_FX_LEV,
    ),
    "GBPUSD": Instrument(
        symbol="GBPUSD", digits=5, contract_size=100_000,
        commission_per_lot_round_trip=4, quote_currency_is_usd=True,
        volume_step=0.01, min_volume=0.01, max_volume=500.0,
        swap_long=0.0, swap_short=0.0,  # TODO transcribe
        swap_weekday_multipliers=_WED3, leverage=_FX_LEV,
    ),
    "AUDUSD": Instrument(
        symbol="AUDUSD", digits=5, contract_size=100_000,
        commission_per_lot_round_trip=4, quote_currency_is_usd=True,
        volume_step=0.01, min_volume=0.01, max_volume=500.0,
        swap_long=0.0, swap_short=0.0,  # TODO transcribe
        swap_weekday_multipliers=_WED3, leverage=_FX_LEV,
    ),
    "USDCAD": Instrument(
        symbol="USDCAD", digits=5, contract_size=100_000,
        commission_per_lot_round_trip=4, quote_currency_is_usd=False,
        volume_step=0.01, min_volume=0.01, max_volume=500.0,
        swap_long=0.0, swap_short=0.0,  # TODO transcribe
        swap_weekday_multipliers=_WED3, leverage=_FX_LEV,
    ),
    "USDCHF": Instrument(
        symbol="USDCHF", digits=5, contract_size=100_000,
        commission_per_lot_round_trip=4, quote_currency_is_usd=False,
        volume_step=0.01, min_volume=0.01, max_volume=500.0,
        swap_long=0.0, swap_short=0.0,  # TODO transcribe
        swap_weekday_multipliers=_WED3, leverage=_FX_LEV,
    ),
    "USDJPY": Instrument(
        symbol="USDJPY", digits=3, contract_size=100_000,
        commission_per_lot_round_trip=4, quote_currency_is_usd=False,
        volume_step=0.01, min_volume=0.01, max_volume=500.0,
        swap_long=-0.1, swap_short=-0.6, swap_weekday_multipliers=_WED3,
        leverage=_FX_LEV,
    ),
    "XAUUSD": Instrument(
        symbol="XAUUSD", digits=2, contract_size=100,
        commission_per_lot_round_trip=4, quote_currency_is_usd=True,
        volume_step=0.01, min_volume=0.01, max_volume=500.0,
        swap_long=-12.6, swap_short=-4.6, swap_weekday_multipliers=_WED3,
        leverage=_METAL_LEV,
    ),
    "XAGUSD": Instrument(
        symbol="XAGUSD", digits=3, contract_size=5_000,   # verify
        commission_per_lot_round_trip=4,                   # verify (metals ~0.0008%/lot per one source)
        quote_currency_is_usd=True,
        volume_step=0.01, min_volume=0.01, max_volume=500.0,
        swap_long=0.0, swap_short=0.0,  # TODO transcribe
        swap_weekday_multipliers=_WED3, leverage=_METAL_LEV,
    ),
    # Indices: no commission (confirmed). contract_size=1 (USD per index point
    # per lot) and digits=2 are typical MT5 values -- verify all of it.
    "US500": Instrument(
        symbol="US500", digits=2, contract_size=1,
        commission_per_lot_round_trip=0, quote_currency_is_usd=True,
        volume_step=0.01, min_volume=0.01, max_volume=500.0,  # verify max
        swap_long=0.0, swap_short=0.0,  # TODO transcribe
        swap_weekday_multipliers=_WED3, leverage=_INDEX_LEV,
    ),
    "USTEC": Instrument(
        symbol="USTEC", digits=2, contract_size=1,
        commission_per_lot_round_trip=0, quote_currency_is_usd=True,
        volume_step=0.01, min_volume=0.01, max_volume=500.0,  # verify max
        swap_long=0.0, swap_short=0.0,  # TODO transcribe
        swap_weekday_multipliers=_WED3, leverage=_INDEX_LEV,
    ),
}


def get_instrument(symbol: str) -> Instrument:
    try:
        return SYMBOL_REGISTRY[symbol]
    except KeyError:
        raise KeyError(f"No instrument registered for symbol '{symbol}'")