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

EquityPath = list[tuple[int, float]]

def plot_monte_carlo(
    shuffled: list[EquityPath],
    ax: Axes | None = None,
    figsize: tuple[int, int] = (10, 5),
) -> Axes:
    """
    Plots all Monte Carlo equity paths.

    Creates a new figure/axes if ax is None.
    Never calls plt.show() or plt.savefig().
    """

    if not shuffled:
        raise ValueError("shuffled cannot be empty")

    if ax is None:
        _, ax = plt.subplots(figsize=figsize)

    for path in shuffled:
        if not path:
            continue

        bar_indices, equity_values = zip(*path)

        ax.plot(
            bar_indices,
            equity_values,
            alpha=0.1,
        )

    ax.set_xlabel("Bar index")
    ax.set_ylabel("Equity (USD)")
    ax.set_title("Monte Carlo Equity Paths")

    return ax

def plot_final_equity_distribution(
    shuffled: list[EquityPath],
    ax: Axes | None = None,
    figsize: tuple[int, int] = (10, 5),
) -> Axes:
    """
    Plots the distribution of final equity across Monte Carlo paths.
    """

    if not shuffled:
        raise ValueError("shuffled cannot be empty")

    if ax is None:
        _, ax = plt.subplots(figsize=figsize)

    final_equities = [
        path[-1][1]
        for path in shuffled
        if path
    ]

    if not final_equities:
        raise ValueError("No valid equity paths")

    ax.hist(final_equities, bins=50)

    ax.set_xlabel("Final equity (USD)")
    ax.set_ylabel("Frequency")
    ax.set_title("Final Equity Distribution")

    return ax

def plot_max_drawdown_distribution(
    shuffled: list[EquityPath],
    ax: Axes | None = None,
    figsize: tuple[int, int] = (10, 5),
) -> Axes:
    """
    Plots the distribution of maximum drawdown across
    Monte Carlo equity paths.
    """

    if not shuffled:
        raise ValueError("shuffled cannot be empty")

    if ax is None:
        _, ax = plt.subplots(figsize=figsize)

    max_drawdowns = []

    for path in shuffled:
        if not path:
            continue

        equity = np.array([value for _, value in path])

        running_max = np.maximum.accumulate(equity)
        drawdown = equity - running_max

        max_drawdowns.append(drawdown.min())

    if not max_drawdowns:
        raise ValueError("No valid equity paths")

    ax.hist(max_drawdowns, bins=50)

    ax.set_xlabel("Maximum drawdown (USD)")
    ax.set_ylabel("Frequency")
    ax.set_title("Maximum Drawdown Distribution")

    return ax

def plot_portfolio_volatility(volatility: pd.Series, ax: Axes | None = None, label: str | None = None, figsize: tuple[int, int] = (10,5)) -> Axes:
    if ax is None:
        _, ax = plt.subplots(figsize=figsize)

    ax.plot(volatility, label=label)
    ax.set_xlabel("Bar index")
    ax.set_ylabel("Volatility")
    ax.set_title("Portfolio Volatility")

    if label:
        ax.legend()

    return ax