from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    """Static, per-symbol facts needed for cost and fill math.

    Values are transcribed directly from each broker's MT5 Specification
    panel (Digits, Contract size, Minimal/Maximal volume, Volume step,
    Swap long/short, Swap rates table). Commission is NOT in the MT5 spec
    panel -- it's an account-level fee, filled in separately.

    Deliberately excludes spread: spread is dynamic market data from the
    CSV's own `spread` column (in points), not a static instrument
    property. See execution/costs.py.

    Assumes a USD account currency (per chat: 100% USD account, and every
    traded symbol either quotes in USD or has USD as its base). Non-USD
    account currency, and cross pairs with neither leg in USD, are out of
    scope for now -- tick_value() below would need a real conversion-rate
    lookup for that case, not just a price argument.
    """

    symbol: str                            # "EURUSD", "XAUUSD", etc.
    digits: int                            # MT5 "Digits" field, e.g. 5 for EURUSD
    contract_size: float                   # MT5 "Contract size", e.g. 100_000 for EURUSD
    commission_per_lot_round_trip: float | None  # account-currency cost per lot, round trip (NOT in MT5 spec panel)
    quote_currency_is_usd: bool            # True: EURUSD/GBPUSD/AUDUSD/XAUUSD/XAGUSD/US500/USTEC (USD is quote -> tick_value is static)
                                            # False: USDCAD/USDCHF/USDJPY (USD is base -> tick_value needs current price to convert)
    volume_step: float = 0.01              # MT5 "Volume step"
    min_volume: float = 0.01               # MT5 "Minimal volume"
    max_volume: float = 500.0              # MT5 "Maximal volume"
    swap_long: float = 0.0                 # MT5 "Swap long", in points, base per-night rate (long side)
    swap_short: float = 0.0                # MT5 "Swap short", in points, base per-night rate (short side)
    swap_weekday_multipliers: tuple[float, float, float, float, float, float, float] = (1, 1, 1, 1, 1, 0, 0)
        # One multiplier per Python weekday() index: (Mon, Tue, Wed, Thu, Fri, Sat, Sun).
        # Transcribed directly from the symbol's own "Swap rates" table -- not assumed to
        # follow the common Wednesday=3x convention. EURUSD's spec showed
        # Mon=1, Tue=1, Wed=3, Thu=1, Fri=1 (Sat/Sun not listed -> market closed, 0).
        # Stored explicitly per weekday (not a single "triple day" flag) so a broker
        # doing something nonstandard -- e.g. splitting the weekend charge across two
        # days, or a symbol with a different rollover day -- is representable as-is,
        # not forced into the common-case assumption.

    def __post_init__(self) -> None:
        if self.digits <= 0:
            raise ValueError(f"{self.symbol}: digits must be positive, got {self.digits}")
        if self.contract_size <= 0:
            raise ValueError(f"{self.symbol}: contract_size must be positive, got {self.contract_size}")
        if self.volume_step <= 0:
            raise ValueError(f"{self.symbol}: volume_step must be positive, got {self.volume_step}")
        if self.min_volume <= 0:
            raise ValueError(f"{self.symbol}: min_volume must be positive, got {self.min_volume}")
        if self.max_volume < self.min_volume:
            raise ValueError(
                f"{self.symbol}: max_volume ({self.max_volume}) must be >= min_volume ({self.min_volume})"
            )
        if self.commission_per_lot_round_trip is not None and self.commission_per_lot_round_trip < 0:
            raise ValueError(
                f"{self.symbol}: commission_per_lot_round_trip must be >= 0, "
                f"got {self.commission_per_lot_round_trip}"
            )
        if len(self.swap_weekday_multipliers) != 7:
            raise ValueError(
                f"{self.symbol}: swap_weekday_multipliers must have exactly 7 entries "
                f"(Mon..Sun), got {len(self.swap_weekday_multipliers)}"
            )
        if any(m < 0 for m in self.swap_weekday_multipliers):
            raise ValueError(
                f"{self.symbol}: swap_weekday_multipliers must all be >= 0, "
                f"got {self.swap_weekday_multipliers}"
            )

    @property
    def point_size(self) -> float:
        """Smallest price increment, derived from Digits (10 ** -digits)."""
        return 10 ** -self.digits

    def swap_multiplier_for_weekday(self, weekday: int) -> float:
        """weekday: Python date.weekday() convention, Mon=0..Sun=6."""
        if not (0 <= weekday <= 6):
            raise ValueError(f"weekday must be 0-6, got {weekday}")
        return self.swap_weekday_multipliers[weekday]

    def tick_value(self, price: float | None = None) -> float:
        """Account-currency (USD) value of a 1-point move, for 1.0 lot.

        USD-quote symbols: static, price not needed.
        USD-base symbols: requires the current price to convert profit
        (denominated in the base currency's counter, e.g. CAD/CHF/JPY)
        back into USD -- the conversion rate IS this instrument's own
        price, since USD is the base.
        """
        if self.quote_currency_is_usd:
            return self.point_size * self.contract_size
        if price is None:
            raise ValueError(
                f"{self.symbol}: tick_value() requires `price` for USD-base "
                f"symbols (quote_currency_is_usd=False)"
            )
        if price <= 0:
            raise ValueError(f"{self.symbol}: price must be positive, got {price}")
        return (self.point_size * self.contract_size) / price

    def pnl_for_move(self, price_diff: float, lots: float, price: float | None = None) -> float:
        """Account-currency (USD) P&L for a raw price move of `price_diff`
        (e.g. exit_price - entry_price), for `lots`.

        Sign of price_diff is passed straight through, so direction
        (long/short) is the caller's responsibility: for a long, pass
        (exit_price - entry_price); for a short, pass (entry_price -
        exit_price) so a favorable move comes out positive either way.

        Built on tick_value() rather than re-deriving the USD-base
        conversion here, so it inherits the same USD-quote/USD-base
        asymmetry (price required for USD-base symbols) without a second
        place for that logic to drift out of sync.
        """
        points_moved = price_diff / self.point_size
        return points_moved * self.tick_value(price) * lots