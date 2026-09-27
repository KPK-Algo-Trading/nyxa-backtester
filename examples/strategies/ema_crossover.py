from nyxa_backtester import *
import pandas as pd
import numpy as np
from pathlib import Path

import datetime as dt


DATA_DIR = Path(__file__).parent.parent / "data"

def get_data()-> tuple[pd.DataFrame, Instrument]:
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    data = resample_data(data, '1h')
    data = validate_data(data)
    EURUSD = get_instrument("EURUSD")

    print("Data loaded")
    return (data, EURUSD)

def calculate_lots(instrument: Instrument, entry_price: float, stop_loss: float):
    risk_amount = 100.0
    stop_distance_points = abs(entry_price - stop_loss) / instrument.point_size
    risk_per_lot = stop_distance_points * instrument.tick_value(entry_price)
    return risk_amount / risk_per_lot

def entry_condition(ema_20, ema_40, index) -> bool:
    if (ema_20.iloc[index-1] < ema_40.iloc[index-1]) and (ema_20.iloc[index] > ema_40.iloc[index]):
        return True
    return False

def exit_condition(ema_20, ema_40, index) -> bool:
    if (ema_20.iloc[index-1] > ema_40.iloc[index-1]) and (ema_20.iloc[index] < ema_40.iloc[index]):
        return True
    return False

def apply_swaps(broker: Broker, row) -> Broker:
    if row.name.hour == 0 and row.name.minute == 0 and len(broker.get_all_positions()) == 1:
        broker.apply_swap(1, row.name, row["close"])

    return broker

# Add swaps
def backtest() -> Broker:
    data, EURUSD = get_data()
    print(data.head())
    broker = Broker(100_000)
    length = len(data)-1

    ema_20 = calculate_ema(data['close'], 20)
    ema_40 = calculate_ema(data['close'], 40)

    for current_bar in range(1, length):    
        row = data.iloc[current_bar]
        next_bar = data.iloc[current_bar + 1]

        next_bar = data.iloc[current_bar+1]
        SL = next_bar["open"]-0.05
        TP = next_bar["open"]+0.05

        lots = round_lots(calculate_lots(EURUSD, next_bar['open'], SL), EURUSD)

        entry_cost = total_entry_exit_cost(EURUSD, lots, spread_points=row['spread'], slippage_points=5)

        if (entry_condition(ema_20, ema_40, current_bar)) and len(broker.get_all_positions()) == 0:
            print(f"Otwarto pozycje {row.name}, koszt: {entry_cost}")
            broker.open_position(1, EURUSD, "long", lots, next_bar['open'], current_bar+1, SL, TP, entry_cost)
        if (exit_condition(ema_20, ema_40, current_bar)) and len(broker.get_all_positions()) == 1:
            print(f"Zamknieto pozycje {row.name}")
            broker.close_position(1, row['close'], current_bar, "crossover", 0.0)

        broker = apply_swaps(broker, row)
        broker.check_for_exits(EURUSD, current_bar, row['close'], 0.0, row['spread'])
        broker.check_margin_call({"EURUSD" :row['close']}, current_bar)
        broker.record_equity(current_bar, {"EURUSD" :row['close']})

    return broker

if __name__ == "__main__":
    broker = backtest()
    print(broker.equity_curve[-1])
    print(compute_metrics(broker, 252*24, 100_000))

    # ax = plot_equity_curve(broker=broker)
    # plt.show()

    monte_carlo = generate_monte_carlo_paths(broker=broker, initial_equity=100_000, paths=1000, method="bootstrap")

    fig, axes = plt.subplots(2, 2, figsize=(14, 8), constrained_layout=True)

    plot_equity_curve(broker, ax=axes[0, 0])
    plot_monte_carlo(monte_carlo, ax=axes[0, 1])
    plot_final_equity_distribution(monte_carlo, ax=axes[1, 0])
    plot_max_drawdown_distribution(monte_carlo, ax=axes[1, 1])

    equity_volatility = equity_rolling_volatility(broker, window=500, annualize_factor=252*24)
    equity_volatility *= 100    # turning log returns back to %

    ax2 = plot_portfolio_volatility(equity_volatility)

    plt.tight_layout()
    plt.show()