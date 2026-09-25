import pandas as pd
import numpy as np

def calculate_ema(price: pd.Series, window:int = 20, adjust: bool = False) -> pd.Series:
    return price.ewm(span=window, adjust=False).mean()

def calculate_sma(price: pd.Series, window:int = 20) -> pd.Series:
    return price.rolling(window=window).mean()

def calculate_adx(high: pd.Series, low: pd.Series, close: pd.Series, lookback: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    plus_dm = high.diff()
    minus_dm = low.diff()
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm > 0] = 0
    
    tr1 = pd.DataFrame(high - low)
    tr2 = pd.DataFrame(abs(high - close.shift(1)))
    tr3 = pd.DataFrame(abs(low - close.shift(1)))
    frames = [tr1, tr2, tr3]
    tr = pd.concat(frames, axis = 1, join = 'inner').max(axis = 1)
    atr = tr.rolling(lookback).mean()
    
    plus_di = 100 * (plus_dm.ewm(alpha = 1/lookback).mean() / atr)
    minus_di = abs(100 * (minus_dm.ewm(alpha = 1/lookback).mean() / atr))
    dx = (abs(plus_di - minus_di) / abs(plus_di + minus_di)) * 100
    adx = ((dx.shift(1) * (lookback - 1)) + dx) / lookback
    adx_smooth = adx.ewm(alpha = 1/lookback).mean()
    return plus_di, minus_di, adx_smooth