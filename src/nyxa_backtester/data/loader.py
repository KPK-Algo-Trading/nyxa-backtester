import pandas as pd
import numpy as np

def import_csv_data(file_location: str, sep: str = ',', index_col: int = 0, parse_dates: bool = True) -> pd.DataFrame:
    return pd.read_csv(file_location, sep=sep, index_col=index_col, parse_dates=parse_dates)