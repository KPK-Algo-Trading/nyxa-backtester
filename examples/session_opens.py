"""Minimal example: call a function at each Tokyo / London / NY open.

Needs time_utils.py next to this file and your usual nyxa_backtester imports.
"""
from pathlib import Path

import numpy as np
from nyxa_backtester import import_csv_data, resample_data, validate_data

from time_utils import unify_time

DATA_DIR = Path(__file__).parent / "data"


# Each function gets the data and the row position i of the open bar.
# Known at the open: df.iloc[:i] (earlier bars) and df.open.iloc[i].
# NOT known: df.high / low / close at i or later -> using them is look-ahead.
def tokyo_open(df, i):
    prev = df.iloc[max(0, i - 120):i]
    print("Tokyo ", df.index[i], "prior 2h range:", round(prev.high.max() - prev.low.min(), 5))


def london_open(df, i):
    prev = df.iloc[max(0, i - 120):i]
    print("London", df.index[i], "prior 2h range:", round(prev.high.max() - prev.low.min(), 5))


def ny_open(df, i):
    prev = df.iloc[max(0, i - 120):i]
    print("NY    ", df.index[i], "prior 2h range:", round(prev.high.max() - prev.low.min(), 5))


if __name__ == "__main__":
    df = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    df = resample_data(df, "1min")
    df = unify_time(df)          # naive broker clock -> UTC (default clock: NY close + 7h)
    df = validate_data(df)       # if it complains about the tz-aware index, run it before unify_time

    # local clock of each market, as "HH:MM" strings (DST handled by the timezone database)
    tokyo = df.index.tz_convert("Asia/Tokyo").strftime("%H:%M")
    london = df.index.tz_convert("Europe/London").strftime("%H:%M")
    ny = df.index.tz_convert("America/New_York").strftime("%H:%M")

    for i in np.flatnonzero(tokyo == "09:00"):
        tokyo_open(df, i)
    for i in np.flatnonzero(london == "08:00"):
        london_open(df, i)
    for i in np.flatnonzero(ny == "08:00"):
        ny_open(df, i)