from nyxa_backtester import *
import pandas as pd
import numpy as np
from pathlib import Path


DATA_DIR = Path(__file__).parent.parent / "data"

def get_data()-> tuple[pd.DataFrame, Instrument]:
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    data = resample_data(data, '1h')
    data = validate_data(data)
    EURUSD = get_instrument("EURUSD")

    print("Data loaded")
    return (data, EURUSD)

def ema(df, window=20):
    return df["close"].ewm(span=window, adjust=False).mean()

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


# Add swaps
def backtest() -> Broker:
    data, EURUSD = get_data()
    broker = Broker(100_000)
    length = len(data)-1

    ema_20 = ema(data)
    ema_40 = ema(data, 40)

    for current_bar in range(1, length):    
        row = data.iloc[current_bar]
        next_bar = data.iloc[current_bar + 1]

        next_bar = data.iloc[current_bar+1]
        SL = next_bar["open"]-0.1
        TP = next_bar["open"]+0.1

        lots = round_lots(calculate_lots(EURUSD, next_bar['open'], SL), EURUSD)

        entry_cost = total_entry_exit_cost(EURUSD, lots, spread_points=row['spread'], slippage_points=5)

        if (entry_condition(ema_20, ema_40, current_bar)) and len(broker.get_all_positions()) == 0:
            print(f"Otwarto pozycje {row.index}")
            broker.open_position(1, EURUSD, "long", lots, next_bar['open'], current_bar+1, SL, TP, entry_cost)
        if (exit_condition(ema_20, ema_40, current_bar)) and len(broker.get_all_positions()) == 1:
            print(f"Zamknieto pozycje {row.index}")
            broker.close_position(1, row['close'], current_bar, "crossover", 0.0)

        broker.check_for_exits(current_bar, row['close'], 0.0, row['spread'])
        broker.check_margin_call(row['close'], current_bar)
        broker.record_equity(current_bar, row['close'])

    return broker

if __name__ == "__main__":
    broker = backtest()
    print(broker.equity_curve[-1])
    print(compute_metrics(broker, 252*24, 100_000))