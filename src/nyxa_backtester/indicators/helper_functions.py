import pandas as pd
import numpy as np

def calculate_vwap_std(price: pd.Series, volume: pd.Series, anchor: pd.Series) -> pd.Series:
    """
    std formula from vwap
    sigma_t=(∑t(V_i*(P_i)^2)/∑tV_i)-VWAP^2
    """
    group = anchor.cumsum()

    cumulative_volume = volume.groupby(group).cumsum()

    cumulative_pv = (
        (price * volume)
        .groupby(group)
        .cumsum()
    )

    cumulative_p2v = (
        (price ** 2 * volume)
        .groupby(group)
        .cumsum()
    )

    vwap = cumulative_pv / cumulative_volume

    variance = (
        cumulative_p2v / cumulative_volume
        - vwap ** 2
    ).clip(lower=0)

    return variance ** 0.5


def get_daily_anchor(data: pd.DataFrame):
    anchor = data.index.to_series().dt.date != data.index.to_series().dt.date.shift(1)
    return anchor