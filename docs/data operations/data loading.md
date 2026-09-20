# nyxa-backtester

Internal Python backtesting engine for FX/metals/index CFD strategies.

## Data loading

### Functions explained
```python
# Imports data from CSV
import_csv_data(file_location: str, sep: str = ',', index_col: int = 0, parse_dates: bool = True) 

# Resamples data to a different timeframe
resample_data(df: pd.DataFrame, timeframe: str = '5min', drop_empty_bars: bool = True, OHLCV_AGGREGATION_USER: dict[str, str] = None) 

# Makes sure data is clean
def validate_data(
    df: pd.DataFrame,
    price_columns: list[str] = ('open', 'high', 'low', 'close'),
    drop_duplicates: bool = True,
    drop_invalid_ohlc: bool = True,
    require_datetime_index: bool = True,
)
```

### Example script
```python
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
```

### Default aggregation
```python
OHLCV_AGGREGATION = {
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
        'tick_volume': 'sum',
    }
```

## Core guarantees
- Clean data 
- Ability to import data from different sources

