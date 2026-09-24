from nyxa_backtester import *
from nyxa_backtester.indicators.helper_functions import calculate_vwap_std, get_daily_anchor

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
    data = data[-15000:]
    vwap = calculate_vwap(data['close'], data['tick_volume'])

    ax = plot_vwap(vwap, data['close'])
    plt.show()

    vwap_reanchor = calculate_vwap_reanchor(data['close'], data['tick_volume'])
    upper, lower = vwap_bands(vwap_reanchor, calculate_vwap_std(data['close'], data['tick_volume'], get_daily_anchor(data)), 2.0)
    ax = plot_vwap(vwap_reanchor, data['close'])
    ax.plot(upper)
    ax.plot(lower)
    plt.show()