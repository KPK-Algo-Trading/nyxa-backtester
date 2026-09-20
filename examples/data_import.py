from nyxa_backtester import *
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

def data_loading():
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    data = resample_data(data, timeframe='15min')
    data = validate_data(data)
    
    print(data.head())


if __name__ == '__main__':
    data_loading()