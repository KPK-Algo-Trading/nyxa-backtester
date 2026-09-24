import pandas as pd
import numpy as np

from matplotlib.axes import Axes
import matplotlib.pyplot as plt

def plot_vwap(vwap: pd.Series, price: pd.Series, ax: Axes | None = None, label: str | None = None, figsize: tuple[int, int] = (10,5)) -> Axes:
    if not price.index.equals(vwap.index):
            raise ValueError("price and volume must have the same index")

    if ax is None:
        _, ax = plt.subplots(figsize=figsize)
    
    ax.plot(vwap.index, vwap, label=label)
    ax.plot(price.index, price, label=label)
    ax.set_xlabel("Bar index")
    ax.set_ylabel("Equity (USD)")
    ax.set_title("Equity curve")
    
    if label:
        ax.legend()
    
    return ax