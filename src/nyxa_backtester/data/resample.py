import pandas as pd

def resample_data(df: pd.DataFrame, timeframe: str = '5min', drop_empty_bars: bool = True, OHLCV_AGGREGATION_USER: dict[str, str] = None) -> pd.DataFrame:
    OHLCV_AGGREGATION = {
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
        'tick_volume': 'sum',
    }

    if OHLCV_AGGREGATION_USER is not None:
        OHLCV_AGGREGATION = OHLCV_AGGREGATION_USER

    available = {
        column: rule for column, rule in OHLCV_AGGREGATION.items()
        if column in df.columns
    }
    missing = set(OHLCV_AGGREGATION) - set(available)
    if missing:
        print(f'  warning: asset is missing column(s) {sorted(missing)}')

    recomputed_df = df.resample(timeframe).agg(available)

    # Carry any extra (non-OHLCV) columns through with last().
    extra_columns = [c for c in df.columns if c not in OHLCV_AGGREGATION]
    if extra_columns:
        recomputed_df = recomputed_df.join(
            df[extra_columns].resample(timeframe).last()
        )

    if drop_empty_bars:
        recomputed_df = recomputed_df.dropna(subset=['close'])

    return recomputed_df