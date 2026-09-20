import pandas as pd
import numpy as np

def import_csv_data(file_location: str, sep: str = ',') -> pd.DataFrame:
    return pd.read_csv(file_location, sep)