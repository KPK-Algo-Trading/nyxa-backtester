from nyxa_backtester import *
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"


def costs_example():
    data = import_csv_data(str(DATA_DIR / "EURUSD.csv"))
    eur = get_instrument("EURUSD")

    bar = data.iloc[0]
    lots = 1.0
    spread_points = bar["spread"]  # real spread straight from the data, per chat's confirmed convention

    print(f"Bar: {data.index[0]}, spread={spread_points} points")
    print(f"spread_cost: {spread_cost(eur, lots, spread_points):.2f} USD")
    print(f"commission_cost: {commission_cost(eur, lots):.2f} USD")

    # swap_cost is per-night-held and SIGNED (can be a credit, not just a
    # cost) -- date determines which weekday multiplier applies
    trade_date = data.index[0].date()
    print(f"swap_cost (long, {trade_date}): {swap_cost(eur, lots, 'long', trade_date):.4f} USD")

    # slippage_points is a caller-supplied value -- costs.py stays agnostic
    # to how it was derived (fixed, bps-of-price, ATR-scaled; see costs.py's
    # slippage_cost docstring for the conversion formulas)
    slippage_points = 2
    total = total_entry_exit_cost(eur, lots, spread_points, slippage_points)
    print(f"total_entry_exit_cost (spread+commission+slippage): {total:.2f} USD")
    print("  (excludes swap -- swap is per-night-held, called separately; see costs.py docstring)")


if __name__ == '__main__':
    costs_example()