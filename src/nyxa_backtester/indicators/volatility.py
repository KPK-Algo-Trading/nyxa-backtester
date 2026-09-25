import pandas as pd
import numpy as np

def calculate_atr(close: pd.Series, high: pd.Series, low: pd.Series, period: int = 14) -> pd.Series:
    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    
    true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    atr = true_range.ewm(alpha=1 / period, adjust=False).mean()
    
    return atr
