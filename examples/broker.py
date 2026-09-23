from nyxa_backtester import *
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"


def broker_example():
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    eur = get_instrument("EURUSD")
    jpy = get_instrument("USDJPY")

    broker = Broker(initial_equity=10_000, stop_out_equity=0.0)

    # --- Open two concurrent positions under distinct position_ids ---
    entry_bar_index, entry_price = entry_fill_price(data, signal_bar_index=0)
    entry_bar = data.iloc[entry_bar_index]

    lots_eur = round_lots(0.1, eur)
    entry_cost_eur = total_entry_exit_cost(eur, lots_eur, entry_bar["spread"], slippage_points=5)
    stop_loss = entry_price - 0.0050
    take_profit = entry_price + 0.0100
    broker.open_position(1, eur, "long", lots_eur, entry_price, entry_bar_index,
                          stop_loss=stop_loss, take_profit=take_profit, entry_cost=entry_cost_eur)
    print(f"[id=1] Opened {lots_eur} lots EURUSD long @ {entry_price:.5f}, "
          f"equity after entry_cost: {broker.equity:.2f}")

    lots_jpy = round_lots(0.1, jpy)
    entry_cost_jpy = total_entry_exit_cost(jpy, lots_jpy, spread_points=15, slippage_points=5, price=150.00)
    broker.open_position(2, jpy, "short", lots_jpy, entry_price=150.00, entry_bar_index=entry_bar_index,
                          stop_loss=151.00, take_profit=148.00, entry_cost=entry_cost_jpy)
    print(f"[id=2] Opened {lots_jpy} lots USDJPY short @ 150.00, "
          f"equity after entry_cost: {broker.equity:.2f}")

    print(f"Open positions: {list(broker.get_all_positions().keys())}")

    # --- Mark-to-market: PURE, sums unrealized P&L across BOTH positions, doesn't change equity ---
    next_close = data.iloc[entry_bar_index + 1]["close"]
    mtm = broker.mark_to_market_equity({"EURUSD": next_close, "USDJPY": 150.0})
    print(f"Mark-to-market at next EURUSD close ({next_close:.5f}): {mtm:.2f} "
          f"(realized equity unchanged: {broker.equity:.2f})")

    # --- Swap: SIGNED, applied per-position_id ---
    trade_date = data.index[entry_bar_index].date()
    swap_amount_eur = broker.apply_swap(1, trade_date)
    print(f"[id=1] Swap on {trade_date}: {swap_amount_eur:.4f} USD, equity now: {broker.equity:.2f}")

    # --- check_margin_call: no-op here since equity is healthy ---
    triggered = broker.check_margin_call(current_prices={"EURUSD": next_close, "USDJPY": 150.0}, bar_index=entry_bar_index + 1)
    print(f"Margin call triggered: {triggered} (expected False -- equity is healthy)")

    # --- Close position 1, leave position 2 open ---
    exit_bar_index = entry_bar_index + 2
    exit_price = data.iloc[exit_bar_index]["close"]
    trade = broker.close_position(1, exit_price=exit_price, exit_bar_index=exit_bar_index,
                                   exit_type="manual", exit_cost=0.0)
    print(f"[id=1] Closed @ {exit_price:.5f}: pnl={trade.pnl:.2f}, equity={broker.equity:.2f}")
    print(f"Still open: {list(broker.get_all_positions().keys())}")

    # --- Close position 2 to finish clean ---
    trade2 = broker.close_position(2, exit_price=150.00, exit_bar_index=exit_bar_index,
                                    exit_type="manual", exit_cost=0.0)
    print(f"[id=2] Closed @ 150.00: pnl={trade2.pnl:.2f}, final equity={broker.equity:.2f}")
    print(f"closed_trades: {len(broker.closed_trades)}")


if __name__ == '__main__':
    broker_example()