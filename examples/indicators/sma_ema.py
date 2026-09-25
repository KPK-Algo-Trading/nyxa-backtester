from nyxa_backtester import *

import pandas as pd
import numpy as np

from pathlib import Path

DATA_DIR = Path(__file__).parent.parent / "data"

def get_data():
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    data = resample_data(data, '5min')
    data = validate_data(data)

    return data

if __name__ == "__main__":
    data = get_data()
    data = data[-1000:]
    
    plt.plot(data['close'])
    plt.plot(calculate_ema(data['close'], window=20))
    plt.plot(calculate_sma(data['close'], window=100))

    plt.show()