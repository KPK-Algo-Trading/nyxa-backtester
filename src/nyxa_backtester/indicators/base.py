import pandas as pd
import numpy as np

def calculate_vwap(price: pd.Series, volume: pd.Series) -> pd.Series:
    return ((price*volume).cumsum()/volume.cumsum())

def calculate_vwap_reanchor(price: pd.Series, volume: pd.Series) -> pd.Series:
    if not price.index.equals(volume.index):
        raise ValueError("price and volume must have the same index")

    pv = price*volume

    cumulative_pv = pv.groupby(price.index.date).cumsum()
    cumulative_volume = volume.groupby(volume.index.date).cumsum()

    return cumulative_pv / cumulative_volume

def vwap_bands(vwap: pd.Series, std: pd.Series, deviations: float = 2.0) -> tuple[pd.Series, pd.Series]:

    upper = vwap + deviations * std
    lower = vwap - deviations * std

    return upper, lower

def keltner_channels(close: pd.Series, atr: pd.Series, ema_window: int = 20, k: float = 2.0,) -> tuple[pd.Series, pd.Series, pd.Series]:
    middle = close.ewm(span=ema_window, adjust=False).mean()
    band_width = k * atr

    return (middle, middle + band_width, middle - band_width)