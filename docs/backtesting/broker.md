# nyxa-backtester

## Broker

Pure state + per-bar methods for tracking equity and **multiple concurrent
open positions** (`portfolio/broker.py`). Deliberately has **no loop of its
own** — `engine/backtest.py` (or your own loop) drives it by calling these
methods explicitly, bar by bar. This is what lets you build a custom
backtesting loop around the same state machine instead of being locked into
one fixed engine shape.

Positions are tracked in a `dict[int, Position]` keyed by a caller-assigned
`position_id`, so a single Broker instance can hold several simultaneous
positions (e.g. one per instrument, or several concurrent entries on the
same instrument) rather than the one-position-at-a-time model of earlier
versions. `equity` is always **realized** equity — it only changes via
`open_position` (entry cost), `close_position` (realized P&L, exit cost),
`apply_swap`, and `check_margin_call` (on a forced liquidation). It never
moves from an unrealized price change; `mark_to_market_equity()` computes
that separately, on demand, across every open position, without mutating
any state.

### Functions explained
```python
Broker(initial_equity: float, stop_out_equity: float = 0.0)
# Raises ValueError on initial_equity <= 0 or stop_out_equity < 0.

# Opens a position under position_id, subtracting entry_cost (a positive
# magnitude, e.g. from execution.costs.total_entry_exit_cost) from equity
# immediately. Raises RuntimeError if stopped_out.
# KNOWN ISSUE: does NOT currently raise if position_id is already open --
# see "Known issues" below.
broker.open_position(position_id, instrument, direction, lots, entry_price, entry_bar_index, stop_loss, take_profit, entry_cost) -> None

# Look up a single open position by id. Raises RuntimeError if position_id
# isn't currently open.
broker.get_position(position_id: int) -> Position

# Returns the positions dict directly (not a copy).
broker.get_all_positions() -> dict[int, Position]

# equity + unrealized P&L, summed across every open position, at
# current_price. PURE -- never mutates state. This is what the margin-call
# floor checks against (mark-to-market equity, not realized equity alone --
# per the VWAP Z-score study's fix).
broker.mark_to_market_equity(current_price: float) -> float

# Realizes P&L at exit_price (via Instrument.pnl_for_move) for the position
# under position_id, subtracts exit_cost, updates equity, removes that
# position, returns a ClosedTrade. Other open positions are untouched.
# Raises RuntimeError if position_id isn't open.
broker.close_position(position_id, exit_price, exit_bar_index, exit_type, exit_cost) -> ClosedTrade

# Applies ONE night's swap for the position under position_id, adding the
# SIGNED result (credit or cost -- see costs.md) directly to equity. Only
# affects that one position_id; other open positions are untouched. Only
# call this when the caller has determined the current bar IS a rollover
# bar (00:00) -- this method has no bar/time context of its own.
# Raises RuntimeError if position_id isn't open.
broker.apply_swap(position_id, trade_date: dt.date, price: float | None = None) -> float

# If mark-to-market equity (summed across ALL open positions) has hit
# stop_out_equity: force-liquidates EVERY open position at current_price,
# CLAMPS equity to exactly stop_out_equity (never below -- see "Why equity
# is clamped" below), sets stopped_out=True, and returns True so the caller
# knows to halt further bars. Idempotent -- calling again after already
# stopped_out returns True without re-triggering.
# Returns False if no position is open, or mark-to-market equity is still
# above the floor.
# KNOWN ISSUE: when more than one position is liquidated in the same call,
# only the first one closed gets a correct realized_pnl on its ClosedTrade
# -- see "Known issues" below.
broker.check_margin_call(current_price: float, bar_index: int) -> bool

# Appends (bar_index, mark_to_market_equity) to equity_curve. Call once per
# bar regardless of position state, to build a complete mark-to-market curve.
broker.record_equity(bar_index: int, current_price: float) -> None

# Loops every open position and force-closes any whose stop_loss or
# take_profit has been touched by [current_price, current_price + spread],
# via close_position(). exit_costs is a flat exit cost applied to every
# closed position; spread_points is the instrument's current spread in
# points.
# KNOWN ISSUE -- do not rely on this yet, see "Known issues" below.
broker.check_for_exits(bar_index: int, current_price: float, exit_costs: float, spread_points: float) -> None
```

### State
```python
broker.equity              # float, REALIZED equity only
broker.positions            # dict[int, Position] -- keyed by caller-assigned position_id
broker.equity_curve         # list[(bar_index, mark_to_market_equity)]
broker.closed_trades        # list[ClosedTrade]
broker.stopped_out          # bool
broker.stopped_out_bar      # int | None
broker.margin_call_count    # int
```

### Why equity is clamped, not left at its real (possibly negative) value
A single adverse bar can move mark-to-market equity well past the
stop-out floor in one step (a gap, a fast crash) — the "true" liquidation
value at that instant can be deeply negative. Early testing of this Broker
reproduced exactly that (`-14,024` USD on a stress test) before this
decision was made. Per the VWAP Z-score study's established convention —
equity crossing/staying below zero corrupts every Sharpe/return
calculation downstream, not just looks bad — `check_margin_call` clamps
equity to exactly `stop_out_equity` on liquidation. `stopped_out=True`,
`stopped_out_bar`, and `margin_call_count` still record that a breach
happened and when; only the exact overshoot-past-the-floor magnitude is
discarded.

### Known issues (unresolved as of this multi-position revision)
These are documented rather than silently worked around, so a strategy
built against this Broker today doesn't inherit an assumption that turns
out to be wrong:

1. **`open_position` doesn't guard against a reused `position_id`.**
   Calling it twice with the same id silently replaces the first entry in
   `positions` — the original position's state is discarded with no
   `ClosedTrade` and no P&L realization. Callers must guarantee id
   uniqueness themselves for now.
2. **`check_margin_call` misattributes P&L when liquidating more than one
   position in the same call.** It clamps `self.equity` to
   `stop_out_equity` on every loop iteration rather than once at the end,
   so only the first position closed (in dict iteration order) gets an
   accurate `realized_pnl` on its `ClosedTrade`; every subsequent one in
   that same call is recorded with `pnl == 0`. Total equity after the call
   is still correctly clamped — only the *per-trade* breakdown is wrong.
3. **`check_for_exits` has a unit mismatch and a double-close risk.** Exit
   prices are computed from raw `spread_points` instead of the
   already-converted `spread_value` (`spread_points * point_size`), and the
   short-side exit price formula doesn't match the ask-side fill it should
   use. Its two `if` checks per position also aren't mutually exclusive,
   so a bar that (incorrectly, given the price bug) satisfies both
   conditions would call `close_position` twice on an id already removed
   by the first call, raising `RuntimeError`. Don't wire this into a live
   backtest loop yet.

### Core guarantees
- `equity` only ever changes through explicit, named events (open, close,
  swap, margin call) — never as a side effect of a read like
  `mark_to_market_equity()`
- The margin-call floor clamps equity rather than letting it reflect a
  possibly deeply negative real value — matching the established
  convention that sub-zero equity corrupts downstream statistics
- Once `stopped_out`, `open_position` refuses to open any new position —
  the halt is enforced structurally, not left to the caller to remember to
  check
- `check_margin_call` is idempotent — safe to call every bar without
  needing to separately guard against re-triggering after a halt
- Multiple positions may be open at once, each tracked independently by
  its own `position_id` — closing, swapping, or exiting one never touches
  another (see "Known issues" above for the one gap in this guarantee:
  duplicate `position_id` reuse)