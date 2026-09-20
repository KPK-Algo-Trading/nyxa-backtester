# nyxa-backtester

Internal Python backtesting engine for FX/metals/index CFD strategies.

## Install
`pip install -e .` or `pip install -r requirements.txt`

## Quick start
[10-15 line example: load data, define a strategy, run a backtest, print metrics]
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

## Core guarantees
- No lookahead bias: enforced by tests/test_causality.py, run on every indicator
- Margin-call realism: equity floor halts simulation, no trading through negative equity
- IS/OOS discipline: optimizer.py cannot access OOS data during selection

## Docs
See docs/ for architecture, module reference, and strategy-writing guide.