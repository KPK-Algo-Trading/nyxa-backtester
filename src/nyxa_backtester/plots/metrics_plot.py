import matplotlib.pyplot as plt
from matplotlib.axes import Axes

from ..portfolio.broker import Broker
from ..reporting.metrics import *

def plot_equity_curve(broker: Broker, ax: Axes | None = None, label: str | None = None, figsize: tuple[int, int] = (10,5)) -> Axes:
    """
    Plots (bar_index, equity) onto ax. Creates a new figure/axes if ax
    is None. Never calls plt.show() or plt.savefig() -- that's the
    caller's decision, not this function's.
    """
    equity_curve = broker.get_equity_curve()

    if ax is None:
        _, ax = plt.subplots(figsize=figsize)

    bar_indices, equity_values = zip(*equity_curve)
    ax.plot(bar_indices, equity_values, label=label)
    ax.set_xlabel("Bar index")
    ax.set_ylabel("Equity (USD)")
    ax.set_title("Equity curve")

    if label:
        ax.legend()

    return ax