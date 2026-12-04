"""Constrained allocation and self-financing portfolio accounting."""
from dataclasses import dataclass
from collections.abc import Mapping

import numpy as np
import pandas as pd
from scipy.optimize import linprog, minimize


@dataclass(frozen=True)
class Allocation:
    weights: pd.Series
    status: str
    annual_return: float
    annual_volatility: float


def covariance(returns: pd.DataFrame, shrinkage: float = .15) -> pd.DataFrame:
    if len(returns) < 2 or returns.shape[1] == 0 or not np.isfinite(returns).all().all():
        raise ValueError("Covariance requires at least two complete observations.")
    if not 0 <= shrinkage <= 1:
        raise ValueError("Shrinkage must lie in [0, 1].")
    sample = returns.cov()
    diagonal = np.diag(np.diag(sample))
    scale = max(float(np.diag(sample).max()), 1e-12)
    return (1 - shrinkage) * sample + shrinkage * diagonal + np.eye(len(sample)) * scale * 1e-8


def validate_weights(weights: pd.Series, classes: pd.Series | None = None,
                     limits: Mapping[str, float] | None = None) -> None:
    if (weights.empty or not weights.index.is_unique or not np.isfinite(weights).all()
            or (weights < -1e-8).any() or not np.isclose(weights.sum(), 1, atol=1e-7, rtol=0)):
        raise ValueError("Weights must be finite, long-only and sum to 100%.")
    if limits:
        if classes is None or classes.reindex(weights.index).isna().any():
            raise ValueError("Asset classes are required for class limits.")
        for name, limit in limits.items():
            if not 0 <= limit <= 1 or weights[classes.reindex(weights.index).eq(name)].sum() > limit + 1e-7:
                raise ValueError(f"Asset-class limit violated: {name}")


def optimise(returns: pd.DataFrame, method: str, risk_free: float = .02,
             classes: pd.Series | None = None, limits: Mapping[str, float] | None = None,
             target: float | None = None, shrinkage: float = .15) -> Allocation:
    """Optimize in sample using annualized arithmetic moments."""
    cov = covariance(returns, shrinkage).to_numpy() * 252
    mean = returns.mean().to_numpy() * 252
    n = len(mean)
    upper, caps = [], []
    for name, limit in (limits or {}).items():
        if classes is None or classes.reindex(returns.columns).isna().any() or not 0 <= limit <= 1:
            raise ValueError("Invalid asset-class limit or missing classification.")
        if limit < 1:
            upper.append(classes.reindex(returns.columns).eq(name).to_numpy(dtype=float))
            caps.append(limit)
    equal, totals = [np.ones(n)], [1.]
    if target is not None:
        if not np.isfinite(target):
            raise ValueError("Target return must be finite.")
        if np.ptp(mean) > 1e-10:
            equal.append(mean)
            totals.append(target)
        elif abs(target - mean[0]) > 1e-8:
            raise ValueError("Infeasible return target for identical asset means.")
    feasible = linprog(np.zeros(n), A_ub=upper or None, b_ub=caps or None,
                       A_eq=equal, b_eq=totals, bounds=(0, 1), method="highs")
    if not feasible.success:
        raise ValueError(f"Infeasible allocation: {feasible.message}")

    def variance(w: np.ndarray) -> float:
        return float(w @ cov @ w)

    def objective(w: np.ndarray) -> float:
        value = max(variance(w), 1e-16)
        if method == "Maximum Sharpe":
            return float(-(w @ mean - risk_free) / np.sqrt(value))
        if method == "Risk parity":
            shares = w * (cov @ w) / value
            return float(np.sum((shares - 1 / n) ** 2))
        return value

    def gradient(w: np.ndarray) -> np.ndarray:
        marginal = cov @ w
        value = max(variance(w), 1e-16)
        if method == "Maximum Sharpe":
            return -mean / np.sqrt(value) + (w @ mean - risk_free) * marginal / value**1.5
        if method == "Risk parity":
            shares = w * marginal / value
            jacobian = (np.diag(marginal) + w[:, None] * cov
                        - 2 * np.outer(shares, marginal)) / value
            return 2 * (shares - 1 / n) @ jacobian
        return 2 * marginal

    if method not in {"Equal weight", "Minimum variance", "Maximum Sharpe", "Risk parity", "Markowitz"}:
        raise ValueError("Unknown allocation method.")
    equality_matrix = np.asarray(equal)
    cap_matrix = np.asarray(upper)
    constraints = [{"type": "eq", "fun": lambda w: equality_matrix @ w - totals,
                    "jac": lambda w: equality_matrix}]
    if upper:
        constraints.append({"type": "ineq", "fun": lambda w: caps - cap_matrix @ w,
                            "jac": lambda w: -cap_matrix})
    even = np.full(n, 1 / n)
    if method == "Equal weight":
        if target is not None:
            raise ValueError("Equal weighting does not accept a return target.")
        weights, status = even, "Closed form"
    else:
        starts = [feasible.x, even] if method in {"Maximum Sharpe", "Risk parity"} else [feasible.x]
        fits = [minimize(objective, start, bounds=[(0., 1.)] * n, constraints=constraints,
                         jac=gradient, method="SLSQP",
                         options={"ftol": 1e-11, "maxiter": 1000}) for start in starts]
        valid = [fit for fit in fits if fit.success and
                 np.max(np.abs(np.asarray(equal) @ fit.x - totals)) < 1e-7
                 and (not upper or np.min(caps - np.asarray(upper) @ fit.x) >= -1e-7)]
        if not valid:
            raise ValueError("Solver did not converge: " + str(fits[0].message))
        fit = min(valid, key=lambda item: item.fun)
        weights, status = fit.x, str(fit.message)
    series = pd.Series(weights, index=returns.columns, name="Weight")
    validate_weights(series, classes, limits)
    return Allocation(series, status, float(weights @ mean), np.sqrt(variance(weights)))


def frontier(returns: pd.DataFrame, points: int = 16, **kwargs) -> pd.DataFrame:
    if points < 2:
        raise ValueError("Request at least two frontier observations.")
    minimum = optimise(returns, "Minimum variance", **kwargs)
    low = minimum.annual_return
    mean = returns.mean() * 252
    classes, limits = kwargs.get("classes"), kwargs.get("limits") or {}
    active_limits = {name: value for name, value in limits.items() if value < 1}
    upper = [classes.reindex(mean.index).eq(name).to_numpy(float) for name in active_limits]
    best = linprog(-mean.to_numpy(), A_ub=upper or None, b_ub=list(active_limits.values()) or None,
                   A_eq=[np.ones(len(mean))], b_eq=[1], bounds=(0, 1), method="highs")
    if not best.success:
        raise ValueError(best.message)
    high = max(low, -float(best.fun))
    if high - low <= 1e-8:
        return pd.DataFrame({"Return": [minimum.annual_return], "Volatility": [minimum.annual_volatility]})
    rows = [optimise(returns, "Markowitz", target=target, **kwargs) for target in
            np.linspace(low, high, points - 1, endpoint=False)]
    # The LP already establishes the upper-return allocation. The final
    # requested point approaches that boundary from the feasible interior.
    terminal = optimise(returns, "Markowitz", target=high - (high - low) * 1e-6, **kwargs)
    rows.append(terminal)
    return pd.DataFrame({"Return": [row.annual_return for row in rows],
                         "Volatility": [row.annual_volatility for row in rows]})


@dataclass(frozen=True)
class Portfolio:
    history: pd.DataFrame
    contributions: pd.DataFrame
    end_weights: pd.Series


def rebalance_dates(index: pd.DatetimeIndex, frequency: str) -> pd.DatetimeIndex:
    if frequency not in {"None", "M", "Q", "Y"}:
        raise ValueError("Unknown rebalancing frequency.")
    if frequency == "None":
        return index[:1]
    periods = index.to_period(frequency)
    return index[~periods.duplicated()]


def run_portfolio(returns: pd.DataFrame, targets: Mapping[pd.Timestamp, pd.Series],
                  initial: float = 100_000, cost_bps: float = 10) -> Portfolio:
    """Apply targets before the dated return. Trade cost is on absolute traded dollars."""
    if (returns.empty or not returns.index.is_monotonic_increasing or not returns.index.is_unique
            or not returns.columns.is_unique or not np.isfinite(returns).all().all()
            or (returns <= -1).any().any() or not np.isfinite(initial) or initial <= 0
            or not 0 <= cost_bps < 5_000):
        raise ValueError("Invalid portfolio returns, capital or trading cost.")
    if returns.index[0] not in targets or set(targets).difference(returns.index):
        raise ValueError("Targets must include the first return and use observed dates.")
    weights = np.zeros(returns.shape[1])
    wealth = initial
    rows, contributions = [], []
    cost_rate = cost_bps / 10_000
    for date, values in zip(returns.index, returns.to_numpy(), strict=True):
        start = wealth
        cost, traded = 0., 0.
        if date in targets:
            target = targets[date].reindex(returns.columns)
            if set(targets[date].index) != set(returns.columns):
                raise ValueError("Target symbols must match return columns.")
            validate_weights(target)
            desired = target.to_numpy()
            # Solve cash used for fees against post-fee desired holdings.
            post = wealth
            for _ in range(60):
                traded = np.abs(post * desired - wealth * weights).sum()
                updated = wealth - traded * cost_rate
                if abs(updated - post) <= wealth * 1e-13:
                    post = updated
                    break
                post = updated
            cost = wealth - post
            wealth, weights = post, desired
        component = wealth / start * weights * values
        grown = weights * (1 + values)
        wealth *= grown.sum()
        weights = grown / grown.sum()
        rows.append((wealth / start - 1, wealth, cost, traded / start))
        contributions.append([*component, -cost / start])
    history = pd.DataFrame(rows, index=returns.index, columns=["Return", "Wealth", "Cost", "Turnover"])
    attribution = pd.DataFrame(contributions, index=returns.index, columns=[*returns.columns, "Trading costs"])
    return Portfolio(history, attribution, pd.Series(weights, index=returns.columns))


def backtest(returns: pd.DataFrame, training: int = 252, testing: int = 21,
             initial: float = 100_000, cost_bps: float = 10,
             risk_free: float = .02) -> dict[str, Portfolio]:
    """Fit using data through t-2 and apply weights to return t."""
    if training < 2 or testing < 1 or len(returns) < training + 2:
        raise ValueError("Insufficient observations for training, execution lag and testing.")
    results = {}
    first = training + 1
    for method in ("Equal weight", "Minimum variance", "Maximum Sharpe", "Risk parity"):
        targets = {}
        for start in range(first, len(returns), testing):
            window = returns.iloc[start - training - 1:start - 1]
            targets[returns.index[start]] = optimise(window, method, risk_free).weights
        results[method] = run_portfolio(returns.iloc[first:], targets, initial, cost_bps)
    return results
