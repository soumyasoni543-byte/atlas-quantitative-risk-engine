"""Correlated log-return simulations and sampling uncertainty."""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import binom

from atlas.portfolio import covariance, validate_weights


@dataclass(frozen=True)
class Simulation:
    bands: pd.DataFrame
    terminal: np.ndarray
    loss_probability: float
    convergence: pd.DataFrame
    log_covariance_relative_error: float


def simulate(returns: pd.DataFrame, weights: pd.Series, initial: float = 100_000,
             paths: int = 50_000, horizon: int = 252, seed: int = 42,
             batch: int = 2_000, model: str = "Gaussian", degrees: float = 5) -> Simulation:
    validate_weights(weights)
    if (initial <= 0 or not np.isfinite(initial) or paths < 2 or horizon < 1 or batch < 1
            or (returns <= -1).any().any() or paths * (horizon + 1) > 50_000_000):
        raise ValueError("Invalid simulation inputs or path-by-horizon memory limit exceeded.")
    if model not in {"Gaussian", "Student-t", "Bootstrap"}:
        raise ValueError("Unknown simulation model.")
    if model == "Student-t" and (not np.isfinite(degrees) or degrees <= 2):
        raise ValueError("Student-t degrees of freedom must exceed two.")
    log_returns = np.log1p(returns.loc[:, weights.index])
    matrix = covariance(log_returns).to_numpy()
    mean = log_returns.mean().to_numpy()
    history = log_returns.to_numpy()
    if model == "Bootstrap":
        centered = history - mean
        matrix = centered.T @ centered / len(history)
    else:
        chol = np.linalg.cholesky(matrix)
    generator = np.random.default_rng(seed)
    scale_rng = np.random.default_rng(np.random.SeedSequence([seed, 1]))
    values = np.empty((paths, horizon + 1))
    first_day = np.empty((paths, len(weights)))
    values[:, 0] = initial
    # Draw each path in contiguous order so batch size does not change the sample.
    batch = min(batch, max(1, 2_000_000 // (horizon * len(weights))))
    for start in range(0, paths, batch):
        stop = min(start + batch, paths)
        shape = (stop - start, horizon)
        if model == "Bootstrap":
            daily = history[generator.integers(0, len(history), shape)]
        else:
            shocks = generator.standard_normal((*shape, len(weights))) @ chol.T
            if model == "Student-t":
                scale = np.sqrt((degrees - 2) / scale_rng.chisquare(degrees, shape))
                shocks *= scale[..., None]
            daily = shocks + mean
        first_day[start:stop] = daily[:, 0]
        with np.errstate(over="raise", invalid="raise"):
            growth = np.exp(daily) @ weights.to_numpy()
            values[start:stop, 1:] = initial * np.cumprod(growth, axis=1)
    bands = pd.DataFrame(np.quantile(values, [.01, .05, .5, .95, .99], axis=0).T,
                         columns=["1%", "5%", "Median", "95%", "99%"])
    bands.index.name = "Trading day"
    terminal = values[:, -1].copy()
    error = np.linalg.norm(np.atleast_2d(np.cov(first_day, rowvar=False)) - matrix)
    reference = np.linalg.norm(matrix)
    return Simulation(bands, terminal, float(np.mean(terminal < initial)),
                      convergence(terminal, initial), float(error / reference) if reference else np.nan)


def convergence(terminal: np.ndarray, initial: float) -> pd.DataFrame:
    """Nested path prefixes, Wilson loss intervals and distribution-free quantile intervals."""
    records = []
    for size in sorted({max(2, len(terminal) // 10), max(2, len(terminal) // 2), len(terminal)}):
        values = np.sort(terminal[:size])
        probability = float(np.mean(values < initial))
        z = 1.959963984540054
        center = (probability + z*z / (2*size)) / (1 + z*z / size)
        half = z * np.sqrt(probability * (1 - probability) / size + z*z / (4*size**2)) / (1 + z*z / size)
        low = int(binom.ppf(.025, size, .05)) - 1
        high = int(binom.ppf(.975, size, .05))
        records.append((size, probability, max(0., center - half), min(1., center + half),
                        np.quantile(values, .05), values[low] if low >= 0 else np.nan,
                        values[high] if high < size else np.nan))
    return pd.DataFrame(records, columns=["Paths", "Loss probability", "Loss probability lower",
                                         "Loss probability upper", "Wealth 5th percentile",
                                         "Wealth percentile lower", "Wealth percentile upper"]).set_index("Paths")
