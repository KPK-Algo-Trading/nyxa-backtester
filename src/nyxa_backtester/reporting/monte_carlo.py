import numpy as np
from ..portfolio.broker import Broker

EquityPath = list[tuple[int, float]]


def _resample(pnls: np.ndarray, rng: np.random.Generator,
              method: str, block_size: int) -> np.ndarray:
    n = len(pnls)
    if method == "shuffle":          # same trades, new order: final equity is constant
        return rng.permutation(pnls)
    if method == "bootstrap":        # with replacement: final equity varies
        if block_size <= 1:
            return rng.choice(pnls, size=n, replace=True)
        block_size = min(block_size, n)
        n_blocks = -(-n // block_size)
        starts = rng.integers(0, n - block_size + 1, size=n_blocks)
        return np.concatenate([pnls[s:s + block_size] for s in starts])[:n]
    raise ValueError(f"method must be 'shuffle' or 'bootstrap', got {method!r}")


def generate_monte_carlo_paths(
    broker: Broker,
    initial_equity: float,
    paths: int,
    method: str = "bootstrap",
    block_size: int = 1,
    seed: int | None = None,
) -> list[EquityPath]:
    if paths <= 0:
        raise ValueError(f"Number of monte carlo paths needs to be positive, got {paths}")
    if not broker.closed_trades:
        raise ValueError("No closed trades to resample")

    rng = np.random.default_rng(seed)
    pnls = np.array([t.pnl for t in broker.closed_trades], dtype=float)
    floor = broker.stop_out_equity

    out: list[EquityPath] = []
    for _ in range(paths):
        equity = initial_equity + np.cumsum(_resample(pnls, rng, method, block_size))
        breach = np.flatnonzero(equity <= floor)
        if breach.size:                      # ruined: stays at the floor
            equity[breach[0]:] = floor
        curve = np.concatenate(([initial_equity], equity))
        out.append(list(enumerate(curve.tolist())))
    return out