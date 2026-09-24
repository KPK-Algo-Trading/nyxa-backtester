from dataclasses import dataclass, field
import datetime as dt

from ..instruments.instrument import Instrument
from ..execution.costs import swap_cost

@dataclass
class Position:
    instrument: Instrument
    direction: str      # "long" or "short"
    lots: float
    entry_price: float
    entry_bar_index: int
    stop_loss: float
    take_profit: float
    entry_cost: float
    swap_costs: float

@dataclass
class ClosedTrade:
    instrument_symbol: str
    direction: str
    lots: float
    entry_price: float
    entry_bar_index: int
    exit_price: float
    exit_bar_index: int
    exit_type: str          # "stop", "take_profit", "margin_call" or user defined
    pnl: float


class Broker:
    """
    Pure state + per-bar methods. Deliberately has NO loop of its own --
    engine/backtest.py owns the bar-by-bar iteration and calls these methods
    explicitly, so a user can build their own loop around this same state
    machine rather than being locked into one fixed engine shape.

    Tracks multiple concurrent open positions, keyed by a caller-assigned
    position_id, potentially across several instruments at once. equity is
    always REALIZED equity, account-wide -- it only changes on
    open_position (entry cost), close_position (realized P&L, exit cost),
    apply_swap, and check_margin_call. It never moves from an unrealized
    price change; mark_to_market_equity() computes that separately, on
    demand, across every open position regardless of instrument, without
    mutating state.

    Price convention: account-level methods (mark_to_market_equity,
    check_margin_call, record_equity) take a `current_prices` dict keyed
    by instrument.symbol, since a single scalar price can't correctly
    value positions across more than one instrument at once (EURUSD's
    ~1.10 and USDJPY's ~150 are not comparable numbers). check_for_exits
    is the one exception: SL/TP levels and spread are only meaningful
    within a single instrument's own price scale, so it takes one
    Instrument and one current_price, and the caller calls it once per
    traded instrument, per bar, with that instrument's own current price.
    """

    def __init__(self, initial_equity: float, stop_out_equity: float = 0.0):
        if initial_equity <= 0:
            raise ValueError(f"initial_equity must be positive, got {initial_equity}")

        if stop_out_equity < 0:
            raise ValueError(f"stop_out_equity must be >= 0, got {stop_out_equity}")

        self.equity = initial_equity
        self.stop_out_equity = stop_out_equity
        self.positions: dict[int, Position] = {}
        self.equity_curve: list[tuple[int, float]] = []     # (bar_index, market_to_market_equity)
        self.closed_trades: list[ClosedTrade] = []
        self.stopped_out = False
        self.stopped_out_bar: int | None = None
        self.margin_call_count = 0

    def get_all_positions(self):
        return self.positions

    def get_equity_curve(self) -> list[tuple[int, float]]:
        return self.equity_curve

    def get_position(self, position_id: int) -> Position:
        if position_id not in self.positions:
            raise RuntimeError(f"Position with id {position_id} does not exist!")
        return self.positions[position_id]

    def open_position(self, position_id: int, instrument: Instrument, direction: str, lots: float, entry_price: float, entry_bar_index: int, stop_loss: float, take_profit: float, entry_cost: float) -> None:
        """Opens a position under position_id, subtracting entry_cost (a
        positive magnitude, e.g. from execution.costs.total_entry_exit_cost)
        from equity immediately.

        Raises RuntimeError if the account is already stopped out, or if
        position_id is already open (reusing an id would otherwise
        silently overwrite the existing position with no ClosedTrade and
        no P&L realization for it).
        """
        if self.stopped_out:
            raise RuntimeError( "Broker is stopped out (margin call) -- cannot open a new "
                "position. Check broker.stopped_out before calling open_position()."
            )

        if position_id in self.positions:
            raise RuntimeError(f"Position with id {position_id} already exists!")

        if direction not in ("long", "short"):
            raise ValueError(f"direction must be 'long' or 'short', got {direction!r}")

        if lots <= 0:
            raise ValueError(f"lots must be positive, got {lots}")

        self.equity -= entry_cost
        self.positions.update({position_id : Position(
            instrument=instrument,
            direction=direction,
            lots=lots,
            entry_price=entry_price,
            entry_bar_index=entry_bar_index,
            stop_loss=stop_loss,
            take_profit=take_profit,
            entry_cost=entry_cost,
            swap_costs=0.0,
            )})

    def _unrealized_pnl(self, position_id: int, current_price: float) -> float:
        pos = self.get_position(position_id)

        price_diff = (current_price - pos.entry_price if pos.direction == "long" else pos.entry_price - current_price)

        return pos.instrument.pnl_for_move(price_diff, pos.lots, price=current_price)

    def mark_to_market_equity(self, current_prices: dict[str, float]) -> float:
        """
        equity + unrealized P&L, summed across EVERY open position
        regardless of instrument. Each position's own instrument.symbol is
        looked up in current_prices to get its price -- this is what lets
        the sum stay correct with several instruments open at once, unlike
        a single scalar price. Pure -- does not mutate any state. This is
        the value the margin-call floor checks against (per the VWAP
        Z-score study's fix: a real account gets margin-called on
        mark-to-market equity, not on realized equity alone).

        Raises KeyError if any open position's instrument symbol is
        missing from current_prices -- silently treating a missing price
        as "no contribution" would understate account equity rather than
        fail loudly.
        """
        total = 0.0
        for id, position in self.positions.items():
            symbol = position.instrument.symbol
            if symbol not in current_prices:
                raise KeyError(
                    f"mark_to_market_equity: no current price supplied for "
                    f"open position id {id}'s instrument {symbol!r}"
                )
            total += self._unrealized_pnl(id, current_prices[symbol])
        return self.equity + total

    def close_position(self, position_id: int, exit_price: float, exit_bar_index: int, exit_type: str, exit_cost: float) -> ClosedTrade:
        """
        Realizes P&L at exit_price (via Instrument.pnl_for_move),
        subtracts exit_cost (a positive magnitude), updates equity, removes
        the position under position_id, and returns a ClosedTrade record.
        Other open positions are untouched.

        Raises RuntimeError if position_id isn't open.
        """
        pos = self.get_position(position_id)

        price_diff = (
            exit_price - pos.entry_price
            if pos.direction == "long"
            else pos.entry_price - exit_price
        )
        pnl = pos.instrument.pnl_for_move(price_diff, pos.lots, price=exit_price)
        self.equity += pnl - exit_cost

        trade = ClosedTrade(
            instrument_symbol=pos.instrument.symbol,
            direction=pos.direction,
            lots=pos.lots,
            entry_price=pos.entry_price,
            entry_bar_index=pos.entry_bar_index,
            exit_price=exit_price,
            exit_bar_index=exit_bar_index,
            exit_type=exit_type,
            pnl=pnl - exit_cost - pos.entry_cost + pos.swap_costs,
        )
        self.closed_trades.append(trade)
        del self.positions[position_id]
        return trade

    def apply_swap(self, position_id: int, trade_date: dt.date, price: float | None = None) -> float:
        """
        Applies one night's swap for the position under position_id,
        adding the SIGNED result directly to equity. Only affects that one
        position_id; other open positions are untouched.

        Raises RuntimeError if position_id isn't open.
        """
        pos = self.get_position(position_id)

        amount = swap_cost(pos.instrument, pos.lots, pos.direction, trade_date, price=price)
        self.equity += amount
        self.positions[position_id].swap_costs += amount
        return amount

    def check_margin_call(self, current_prices: dict[str, float], bar_index: int) -> bool:
        """Account-level margin call: mark-to-market equity is summed
        across EVERY open position (via mark_to_market_equity, using each
        position's own instrument's price from current_prices) -- not just
        one instrument's slice of the account. A healthy USDJPY position
        can't be ignored when deciding whether the whole account has
        breached its floor, and a breach caused by one instrument still
        liquidates the WHOLE account, matching how a real margin call
        works.

        If breached: force-liquidates every open position at its own
        instrument's current price (from current_prices), records each
        one's own true mark-to-market P&L on its ClosedTrade, clamps
        equity to stop_out_equity ONCE at the end (so the clamp only
        discards the aggregate overshoot past the floor, not any single
        position's own computed number), marks the broker stopped_out,
        and returns True so the caller knows to halt further bars.

        Idempotent: if already stopped_out, returns True immediately
        without re-triggering.

        Returns False if no position is open, or if mark-to-market equity
        is still above the floor.
        """
        if self.stopped_out:
            return True
        if len(self.positions) == 0:
            return False

        mtm_equity = self.mark_to_market_equity(current_prices)
        if mtm_equity > self.stop_out_equity:
            return False

        for id, position in list(self.positions.items()):
            pos = position
            exit_price = current_prices[pos.instrument.symbol]
            realized_pnl = self._unrealized_pnl(id, exit_price)

            self.closed_trades.append(ClosedTrade(
                instrument_symbol=pos.instrument.symbol,
                direction=pos.direction,
                lots=pos.lots,
                entry_price=pos.entry_price,
                entry_bar_index=pos.entry_bar_index,
                exit_price=exit_price,
                exit_bar_index=bar_index,
                exit_type="margin_call",
                pnl=realized_pnl - pos.entry_cost + pos.swap_costs,
            ))
            del self.positions[id]

        # Clamp ONCE, after every leg's true P&L has already been recorded
        # above -- discards only the aggregate overshoot past the floor,
        # not any individual position's own computed number.
        self.equity = self.stop_out_equity

        self.stopped_out = True
        self.stopped_out_bar = bar_index
        self.margin_call_count += 1
        return True

    def record_equity(self, bar_index: int, current_prices: dict[str, float]) -> None:
        """Appends (bar_index, mark_to_market_equity) to equity_curve.
        Call once per bar from the engine loop, regardless of whether a
        position is open, to build a complete mark-to-market curve rather
        than one that only moves on realized events."""
        self.equity_curve.append((bar_index, self.mark_to_market_equity(current_prices)))

    def check_for_exits(self, instrument: Instrument, bar_index: int, current_price: float, exit_costs: float, spread_points: float) -> None:
        """Force-closes any open position IN THIS instrument whose
        stop_loss or take_profit has been touched, given that instrument's
        own current bid (current_price) and spread. Scoped to one
        instrument per call because SL/TP levels and price are only
        meaningful within one instrument's own price scale -- e.g. a
        USDJPY position's stop_loss=149 must never be compared against a
        EURUSD current_price=1.1055. Call this once per traded instrument,
        per bar, with that instrument's own current price.

        Exit fills at bid for a long (you're selling to close) and at ask
        for a short (you're buying to close) -- spread_points is converted
        to a price-unit offset via instrument.point_size before use, since
        spread_points itself is a raw points count, not a price.
        """
        for id, position in list(self.positions.items()):
            if position.instrument != instrument:
                continue

            spread_value = spread_points * position.instrument.point_size
            bid = current_price
            ask = current_price + spread_value

            if position.direction == "long":
                if bid >= position.take_profit:
                    self.close_position(id, position.take_profit, bar_index, "take_profit", exit_cost=exit_costs)
                    continue
                if bid <= position.stop_loss:
                    self.close_position(id, bid, bar_index, "stop_loss", exit_cost=exit_costs)
                    continue

            if position.direction == "short":
                if ask <= position.take_profit:
                    self.close_position(id, position.take_profit, bar_index, "take_profit", exit_cost=exit_costs)
                    continue
                if ask >= position.stop_loss:
                    self.close_position(id, ask, bar_index, "stop_loss", exit_cost=exit_costs)
                    continue