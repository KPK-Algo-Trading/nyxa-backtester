from nyxa_backtester import *
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

def test_data_loading():
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    assert data.iloc[0].loc['close'] == 1.43222
    assert data.iloc[-1].loc['close'] == 1.14355

    data = resample_data(data, timeframe='15min')
    assert data.iloc[0].loc['close'] == 1.43293

    data.loc[data.index[512], 'close'] = None
    data = validate_data(data)
    assert data.iloc[512].loc['close'] is not None