import pandas as pd
import numpy as np

def validate_data(df: pd.DataFrame) -> pd.DataFrame:
    return df.dropna()