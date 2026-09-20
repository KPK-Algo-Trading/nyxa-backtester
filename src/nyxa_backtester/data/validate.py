import pandas as pd
import numpy as np

def validate_data(
    df: pd.DataFrame,
    price_columns: list[str] = ('open', 'high', 'low', 'close'),
    drop_duplicates: bool = True,
    drop_invalid_ohlc: bool = True,
    require_datetime_index: bool = True,
) -> pd.DataFrame:
    df = df.copy()

    # --- Index checks ---
    if require_datetime_index and not isinstance(df.index, pd.DatetimeIndex):
        raise TypeError(
            f"validate_data expects a DatetimeIndex, got {type(df.index).__name__}. "
            "Did you forget to set_index() on the timestamp column?"
        )

    if not df.index.is_monotonic_increasing:
        print("  warning: index is not sorted — sorting by timestamp")
        df = df.sort_index()

    if drop_duplicates:
        dupe_count = df.index.duplicated().sum()
        if dupe_count:
            print(f"  warning: dropping {dupe_count} duplicate timestamp(s)")
            df = df[~df.index.duplicated(keep='first')]

    # --- Missing columns ---
    missing_cols = [c for c in price_columns if c not in df.columns]
    if missing_cols:
        print(f"  warning: missing expected column(s) {missing_cols}")
    present_price_cols = [c for c in price_columns if c in df.columns]

    # --- NaN / null handling ---
    na_count = df[present_price_cols].isna().any(axis=1).sum() if present_price_cols else 0
    if na_count:
        print(f"  warning: dropping {na_count} row(s) with NaN in price columns")
        df = df.dropna(subset=present_price_cols)

    # --- Non-positive prices (bad ticks / zero-fill artifacts) ---
    if present_price_cols:
        non_positive = (df[present_price_cols] <= 0).any(axis=1)
        if non_positive.any():
            print(f"  warning: dropping {non_positive.sum()} row(s) with non-positive price(s)")
            df = df[~non_positive]

    # --- OHLC internal consistency ---
    has_ohlc = all(c in df.columns for c in ('open', 'high', 'low', 'close'))
    if has_ohlc and drop_invalid_ohlc:
        invalid = (
            (df['high'] < df['low']) |
            (df['high'] < df['open']) |
            (df['high'] < df['close']) |
            (df['low'] > df['open']) |
            (df['low'] > df['close'])
        )
        if invalid.any():
            print(f"  warning: dropping {invalid.sum()} row(s) with inconsistent OHLC values")
            df = df[~invalid]

    return df