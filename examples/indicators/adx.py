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

    pdi, mdi, adx = calculate_adx(data['high'], data['low'], data['close'], lookback=14)

    fig, (ax1, ax2) = plt.subplots(2,1)
    ax1.plot(data['close'])
    ax2.plot(adx)

    plt.show()