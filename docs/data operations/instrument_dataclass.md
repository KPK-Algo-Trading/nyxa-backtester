# nyxa-backtester

## Instruments

Static, per-symbol facts needed for cost and fill math (`instruments/instrument.py`),
and a manually-populated lookup of them by symbol (`instruments/registry.py`).

Values are transcribed by hand from each broker's MT5 Specification panel
(Digits, Contract size, Minimal/Maximal volume, Volume step, Swap long/short,
Swap rates table) -- not inferred or loaded from a CSV, since a stray bad
value in a data file has silently corrupted results before. Commission is
NOT in MT5's spec panel; it's an account-level fee, filled in separately per
symbol from the broker's fee schedule.

**Assumes a USD account currency.** Every currently-registered symbol either
quotes in USD or has USD as its base. Non-USD account currency, and cross
pairs with neither leg in USD, are out of scope -- `tick_value()` would need
a real conversion-rate lookup for that case, not just a `price` argument.

### `Instrument`

A frozen dataclass (immutable -- a parameter sweep or test run can't
accidentally mutate a shared instance mid-backtest). Deliberately excludes
spread: spread is dynamic market data read from each CSV's own `spread`
column (in points), not a static instrument property. See `execution/costs.py`.

```python
@dataclass(frozen=True)
class Instrument:
    symbol: str                            # "EURUSD", "XAUUSD", etc.
    digits: int                            # MT5 "Digits", e.g. 5 for EURUSD
    contract_size: float                   # MT5 "Contract size", e.g. 100_000 for EURUSD
    commission_per_lot_round_trip: float | None  # account-currency cost per lot, round trip. None = not yet filled in.
    quote_currency_is_usd: bool            # True: USD is the quote currency (EURUSD, XAUUSD, ...) -> tick_value is static
                                            # False: USD is the base (USDCAD, USDCHF, USDJPY) -> tick_value needs price
    volume_step: float = 0.01              # MT5 "Volume step"
    min_volume: float = 0.01               # MT5 "Minimal volume"
    max_volume: float = 500.0              # MT5 "Maximal volume"
    swap_long: float = 0.0                 # MT5 "Swap long", in points, base per-night rate (long side)
    swap_short: float = 0.0                # MT5 "Swap short", in points, base per-night rate (short side)
    swap_weekday_multipliers: tuple[float, ...] = (1, 1, 1, 1, 1, 0, 0)  # (Mon, Tue, Wed, Thu, Fri, Sat, Sun)
```

`commission_per_lot_round_trip=None` is a deliberate placeholder, distinct
from `0.0`. `None` means "not filled in yet" and will raise loudly the
moment something tries to use it in a cost calculation; `0.0` would mean
"confirmed zero cost" and silently understate results if left unfilled by
mistake.

`swap_weekday_multipliers` stores all 7 weekday multipliers explicitly
(rather than a single "which day is triple-swap" flag), so a broker doing
something nonstandard -- splitting the weekend charge across two days, or
using a different rollover day than Wednesday -- is representable as-is,
not forced into the common-case assumption. Index convention matches Python's
`date.weekday()`: Mon=0 ... Sun=6.

#### Properties and methods

```python
# Smallest price increment, derived from Digits (10 ** -digits).
# Not stored directly, so there's only one place a broker's Digits value
# gets transcribed -- avoids point_size and digits silently disagreeing.
Instrument.point_size -> float

# Which of the 7 weekday multipliers applies to a given day.
# weekday: Python date.weekday() convention (Mon=0..Sun=6). Raises ValueError
# outside 0-6.
Instrument.swap_multiplier_for_weekday(weekday: int) -> float

# Account-currency (USD) value of a 1-point move, for 1.0 lot.
# USD-quote symbols (quote_currency_is_usd=True): static, price not needed.
# USD-base symbols (quote_currency_is_usd=False): requires the current price
# to convert profit back into USD -- the conversion rate IS the instrument's
# own price, since USD is the base. Raises ValueError if price is missing
# or non-positive for a USD-base symbol.
Instrument.tick_value(price: float | None = None) -> float

# Account-currency (USD) P&L for a raw price move (e.g. exit - entry), for
# `lots`. Sign of price_diff passes straight through -- direction (long/
# short) is the caller's job: pass (exit-entry) for a long, (entry-exit)
# for a short, so a favorable move always comes out positive. Built on
# tick_value() internally, so it inherits the same USD-base price
# requirement without a second place for that conversion logic to drift.
Instrument.pnl_for_move(price_diff: float, lots: float, price: float | None = None) -> float
```

#### Validation (`__post_init__`)

Constructing an `Instrument` with any of the following raises `ValueError`
immediately, rather than letting a bad hand-transcribed value propagate
silently into a backtest:

- `digits <= 0`
- `contract_size <= 0`
- `volume_step <= 0`
- `min_volume <= 0`
- `max_volume < min_volume`
- `commission_per_lot_round_trip < 0` (`None` is allowed -- see above)
- `swap_weekday_multipliers` not exactly 7 entries
- any `swap_weekday_multipliers` entry `< 0`

### `registry.py`

A plain module-level dict, populated by hand, one entry per symbol. Chosen
over a CSV loader deliberately: the per-symbol facts here are static and
rarely change, and a small set of explicit `Instrument(...)` calls in code
is easier to review for a transcription error than a value sitting quietly
in a CSV row.

```python
SYMBOL_REGISTRY: dict[str, Instrument] = {
    "EURUSD": Instrument(...),
    "XAUUSD": Instrument(...),
    # remaining symbols added as their MT5 specs are transcribed
}

def get_instrument(symbol: str) -> Instrument:
    ...  # raises KeyError with the symbol name if not registered
```

### Example script

```python
from instruments.registry import get_instrument

eur = get_instrument("EURUSD")
print(eur.point_size)            # 1e-05
print(eur.tick_value())          # 1.0 (USD per point per lot)
print(eur.swap_multiplier_for_weekday(2))  # 3 (Wednesday)
print(eur.pnl_for_move(1.1050 - 1.1000, lots=1.0))  # 500.0 (USD, long +50 pips)

# USD-base symbol (once registered) needs a price:
# usdjpy = get_instrument("USDJPY")
# usdjpy.tick_value(price=150.00)
# usdjpy.pnl_for_move(150.50 - 150.00, lots=1.0, price=150.50)
```

### Currently registered

| Symbol | Digits | Contract size | Quote is USD | Commission |
|---|---|---|---|---|
| EURUSD | 5 | 100,000 | Yes | $4/lot |
| XAUUSD | 2 | 100 | Yes | $4/lot |
| USDJPY | 3 | 100,000 | No (USD is base) | $4/lot |

Remaining symbols (GBPUSD, AUDUSD, USDCAD, USDCHF, XAGUSD, US500,
USTEC) are stubbed as commented-out placeholders in `registry.py`, to be
filled in from their own MT5 spec screenshots.

## Core guarantees
- No instrument's cost-relevant fields are inferred or defaulted silently --
  either they're transcribed from a real broker spec, or construction fails
- `commission_per_lot_round_trip=None` fails loudly the moment it's used,
  rather than a `0.0` default silently understating costs
- `swap_weekday_multipliers` supports any broker's real swap-rate table,
  not just the common Wednesday=3x convention
- USD-base vs USD-quote symbols are handled as genuinely different cases in
  `tick_value()`, not approximated with one formula
- `pnl_for_move()` builds on `tick_value()` rather than re-deriving the
  USD-base conversion, so P&L math and point-value math can't drift out of
  sync with each other