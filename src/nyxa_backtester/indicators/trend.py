import pandas as pd
import numpy as np

def calculate_ema(price: pd.Series, window:int = 20, adjust: bool = False) -> pd.Series:
    return price.ewm(span=window, adjust=False).mean()

def calculate_sma(price: pd.Series, window:int = 20) -> pd.Series:
    return price.rolling(window=window).mean()