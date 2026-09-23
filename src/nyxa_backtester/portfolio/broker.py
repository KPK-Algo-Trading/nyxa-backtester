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
 
    Tracks a SINGLE open position at a time, matching Stage 1's
    one-strategy-one-instrument scope. equity is always REALIZED equity --
    it only changes on open_position (entry cost), close_position (realized
    P&L, exit cost), and apply_swap. It never moves from an unrealized
    price change; mark_to_market_equity() computes that separately, on
    demand, without mutating state.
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
        """Opens a position, subtracting entry_cost (a positive magnitude,
        e.g. from execution.costs.total_entry_exit_cost) from equity
        immediately.
 
        Raises RuntimeError if a position is already open (this Broker
        supports one position at a time) or if the account is already
        stopped out (per Stage 1: once halted, the simulation shouldn't
        silently keep trading -- an explicit error here, rather than a
        silent no-op, forces the engine loop to actually check
        broker.stopped_out and stop calling this).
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
            take_profit=take_profit
            )})

    def _unrealized_pnl(self, position_id: int, current_price: float) -> float:
        pos = self.get_position(position_id)
        if pos is None:
            return 0.0

        price_diff = (current_price - pos.entry_price if pos.direction == "long" else pos.entry_price - current_price)

        return pos.instrument.pnl_for_move(price_diff, pos.lots, price=current_price)

    def mark_to_market_equity(self, current_price: float) -> float:
        """
        equity + unrealized P&L at current_price if a position is open,
        else just equity. Pure -- does not mutate any state. This is the
        value the margin-call floor checks against (per the VWAP Z-score
        study's fix: a real account gets margin-called on mark-to-market
        equity, not on realized equity alone).
        """
        sum = 0
        for id, position in self.positions.items():
            sum+=self._unrealized_pnl(id, current_price)
        return self.equity + sum

    def close_position(self, position_id: int, exit_price: float, exit_bar_index: int, exit_type: str, exit_cost: float) -> ClosedTrade:
        """
        Realizes P&L at exit_price (via Instrument.pnl_for_move),
        subtracts exit_cost (a positive magnitude), updates equity, clears
        the position, and returns a ClosedTrade record.
 
        Note the pnl on the returned ClosedTrade is net of exit_cost only,
        NOT entry_cost (which was already subtracted from equity back in
        open_position and isn't tracked per-position here) -- equity itself
        is correct either way; this is just about what a single
        ClosedTrade's `pnl` field represents if you go compute per-trade
        statistics from closed_trades later.
 
        Raises RuntimeError if no position is open.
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
            pnl=pnl - exit_cost,
        )
        self.closed_trades.append(trade)
        del self.positions[position_id]
        return trade
 
    def apply_swap(self, position_id: int, trade_date: dt.date, price: float | None = None) -> float:
        """
        Applies one night's swap for the currently open position,
        calling execution.costs.swap_cost and adding the SIGNED result
        directly to equity (a credit or a cost, per swap_cost's own sign
        convention -- see costs.py).
 
        Only call this when the engine has determined the current bar IS a
        rollover bar (per chat: 00:00 in the data's own timestamps) AND a
        position is open -- this method itself doesn't check the bar's
        timestamp, since it has no bar/time context of its own; that
        decision belongs to the engine loop.
 
        price: required for USD-base instruments, same as everywhere else.
 
        Raises RuntimeError if no position is open.
        """
        pos = self.get_position(position_id)
        
        amount = swap_cost(pos.instrument, pos.lots, pos.direction, trade_date, price=price)
        self.equity += amount
        return amount
 
    def check_margin_call(self, current_price: float, bar_index: int) -> bool:
        """If mark-to-market equity has hit stop_out_equity, force-liquidates
        the open position at current_price, sets equity to that
        mark-to-market value directly (no separate exit_cost applied here --
        a real margin-call liquidation doesn't neatly charge a normal
        round-trip cost), marks the broker stopped_out, and returns True so
        the caller (engine loop) knows to halt further bars.
 
        Idempotent: if already stopped_out, returns True immediately
        without re-triggering (no position would be open to liquidate again
        anyway).
 
        Returns False if no position is open, or if mark-to-market equity
        is still above the floor.
        """
        if self.stopped_out:
            return True
        if len(self.positions) == 0:
            return False
 
        mtm_equity = self.mark_to_market_equity(current_price)
        if mtm_equity > self.stop_out_equity:
            return False


        for id, position in list(self.positions.items()):
            pos = position
            equity_before = self.equity
            # Clamp to stop_out_equity exactly, never below -- per the VWAP
            # Z-score study's established convention, equity crossing/staying
            # below zero is numerically meaningless for downstream Sharpe/return
            # math, not just "poor." A real account's exact liquidation price
            # can overshoot the floor in a fast-moving/gapping bar; clamping
            # here discards that overshoot as a number, but stopped_out=True
            # already records that a breach happened, and margin_call_count
            # plus stopped_out_bar preserve WHEN -- just not how far past the
            # floor mark-to-market equity actually reached.
            self.equity = self.stop_out_equity
            realized_pnl = self.equity - equity_before
    
            self.closed_trades.append(ClosedTrade(
                instrument_symbol=pos.instrument.symbol,
                direction=pos.direction,
                lots=pos.lots,
                entry_price=pos.entry_price,
                entry_bar_index=pos.entry_bar_index,
                exit_price=current_price,
                exit_bar_index=bar_index,
                exit_type="margin_call",
                pnl=realized_pnl,
            ))
            del self.positions[id]


        self.stopped_out = True
        self.stopped_out_bar = bar_index
        self.margin_call_count += 1
        return True
 
    def record_equity(self, bar_index: int, current_price: float) -> None:
        """Appends (bar_index, mark_to_market_equity) to equity_curve.
        Call once per bar from the engine loop, regardless of whether a
        position is open, to build a complete mark-to-market curve rather
        than one that only moves on realized events."""
        self.equity_curve.append((bar_index, self.mark_to_market_equity(current_price)))


    def check_for_exits(self, bar_index: int, current_price: float, exit_costs: float, spread_points: float) -> None:
        for id, position in list(self.positions.items()):

            spread_value = spread_points * position.instrument.point_size
            bid = current_price
            ask = current_price + spread_value

            if position.direction == "long":
                if bid >= position.take_profit:
                    self.close_position(id, current_price-spread_points, bar_index, "take_profit", exit_cost=exit_costs)
                if bid <= position.stop_loss:
                    self.close_position(id, current_price+spread_points, bar_index, "stop_loss", exit_cost=exit_costs)

            if position.direction == "short":
                if ask <= position.take_profit:
                    self.close_position(id, current_price-spread_points, bar_index, "take_profit", exit_cost=exit_costs)
                if ask >= position.stop_loss:
                    self.close_position(id, current_price+spread_points, bar_index, "stop_loss", exit_cost=exit_costs)
 