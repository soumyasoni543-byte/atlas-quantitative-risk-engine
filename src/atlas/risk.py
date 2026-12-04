"""Return metrics, downside risk and out-of-sample VaR coverage."""

import numpy as np
import pandas as pd
from math import ceil
from scipy.special import xlogy
from scipy.stats import chi2, norm

DAYS = 252


def drawdown(returns: pd.Series) -> pd.Series:
    wealth = (1 + returns).cumprod()
    return wealth / wealth.cummax().clip(lower=1) - 1


def performance(returns: pd.Series, benchmark: pd.Series | None = None,
                risk_free: float = .02) -> pd.Series:
    if (len(returns) < 2 or not np.isfinite(returns).all() or (returns <= -1).any()
            or not np.isfinite(risk_free) or risk_free <= -1):
        raise ValueError("Performance requires finite observations above -100% and valid risk-free rate.")
    daily_rf = np.expm1(np.log1p(risk_free) / DAYS)
    excess = returns - daily_rf
    cagr = np.expm1(np.log1p(returns).mean() * DAYS)
    vol = returns.std() * np.sqrt(DAYS)
    downside = np.sqrt(np.mean(np.minimum(excess, 0) ** 2) * DAYS)
    dd = drawdown(returns).min()

    def divide(numerator: float, denominator: float) -> float:
        return numerator / denominator if np.isfinite(denominator) and abs(denominator) > 1e-14 else np.nan

    result = {"Annualised return": cagr, "Annualised volatility": vol,
              "Sharpe": divide(excess.mean() * DAYS, vol),
              "Sortino": divide(excess.mean() * DAYS, downside),
              "Calmar": divide(cagr, -dd), "Maximum drawdown": dd,
              "Annual arithmetic return": returns.mean() * DAYS}
    if benchmark is not None:
        pair = pd.concat([returns.rename("portfolio"), benchmark.rename("benchmark")], axis=1).dropna()
        asset, market = pair.portfolio - daily_rf, pair.benchmark - daily_rf
        beta = divide(asset.cov(market), market.var())
        active = asset - market
        tracking = active.std() * np.sqrt(DAYS)
        result.update({"Beta": beta, "Alpha": (asset.mean() - beta * market.mean()) * DAYS,
                       "Treynor": divide(asset.mean() * DAYS, beta), "Tracking error": tracking,
                       "Information ratio": divide(active.mean() * DAYS, tracking)})
    return pd.Series(result, name="Value")


def tail_risk(returns: pd.Series, confidence: float, paths: int = 50_000,
              seed: int = 42) -> pd.Series:
    if (len(returns) < 2 or not np.isfinite(returns).all()
            or not .5 < confidence < 1 or paths < 2):
        raise ValueError("Invalid tail risk inputs.")
    losses = -returns.to_numpy()
    cutoff = np.quantile(losses, confidence, method="inverted_cdf")
    count = (1 - confidence) * len(losses)
    descending = np.sort(losses)[::-1]
    whole = int(count)
    expected_shortfall = (descending[:whole].sum() + (count - whole) * descending[whole]) / count
    sampled = np.random.default_rng(seed).normal(losses.mean(), losses.std(ddof=1), paths)
    return pd.Series({"Historical VaR": cutoff,
                      "Parametric VaR": losses.mean() + norm.ppf(confidence) * losses.std(ddof=1),
                      "Monte Carlo VaR": np.quantile(sampled, confidence),
                      "Expected shortfall": expected_shortfall})


def var_monitor(returns: pd.Series, confidence: float, window: int = 252) -> pd.DataFrame:
    """One-step empirical forecasts and strict exceptions using prior returns only."""
    if not .5 < confidence < 1 or window < 2 or not np.isfinite(returns).all():
        raise ValueError("Invalid VaR coverage inputs.")
    losses = -returns
    rank = ceil(window * confidence) - 1
    forecast = losses.shift(1).rolling(window).apply(lambda x: np.partition(x, rank)[rank], raw=True).dropna()
    mass = window * (1 - confidence)
    whole = int(mass)

    def expected_shortfall(sample):
        tail = np.sort(sample)[::-1]
        return (tail[:whole].sum() + (mass - whole) * tail[whole]) / mass

    es = losses.shift(1).rolling(window).apply(expected_shortfall, raw=True)
    result = pd.DataFrame({"Loss": losses, "VaR": forecast, "Expected shortfall": es}).dropna()
    result["Exception"] = result.Loss > result.VaR
    return result


def independence(exceptions: pd.Series) -> dict[str, float]:
    """Christoffersen first-order independence LR with a sparse-table guard."""
    hits = exceptions.to_numpy(dtype=bool)
    counts = np.bincount(2 * hits[:-1].astype(int) + hits[1:], minlength=4).reshape(2, 2)
    totals = counts.sum(axis=1)
    columns = counts.sum(axis=0)
    p_value = np.nan
    if counts.sum() and (np.outer(totals, columns) / counts.sum() >= 5).all():
        conditional = counts[:, 1] / totals
        pooled = columns[1] / counts.sum()
        alt = (xlogy(counts[:, 1], conditional) + xlogy(counts[:, 0], 1 - conditional)).sum()
        null = xlogy(columns[1], pooled) + xlogy(columns[0], 1 - pooled)
        p_value = chi2.sf(max(0, 2 * (alt - null)), 1)
    out = {f"n{i}{j}": int(counts[i, j]) for i in range(2) for j in range(2)}
    return out | {"Christoffersen p-value": p_value}


def coverage(returns: pd.Series, confidence: float, window: int = 252) -> dict[str, float]:
    monitor = var_monitor(returns, confidence, window)
    breaches = monitor.loc[monitor.Exception]
    n, exceptions = len(monitor), len(breaches)
    rate = 1 - confidence
    p_value = np.nan
    if n * rate >= 5:
        observed = exceptions / n
        null = xlogy(exceptions, rate) + xlogy(n - exceptions, 1 - rate)
        fitted = xlogy(exceptions, observed) + xlogy(n - exceptions, 1 - observed)
        p_value = chi2.sf(max(0, 2 * (fitted - null)), df=1)
    return {"Forecasts": n, "Exceptions": exceptions, "Expected exceptions": n * rate,
            "Kupiec p-value": p_value, "Mean breach loss": breaches.Loss.mean(),
            "Mean ES on breach days": breaches["Expected shortfall"].mean(),
            **independence(monitor.Exception)}


def contributions(weights: pd.Series, cov: pd.DataFrame) -> pd.DataFrame:
    matrix = cov.loc[weights.index, weights.index].to_numpy()
    weighted = matrix @ weights.to_numpy()
    vol = np.sqrt(weights.to_numpy() @ weighted)
    if not np.isfinite(vol) or vol <= 0:
        raise ValueError("Risk contributions require positive portfolio volatility.")
    marginal = pd.Series(weighted / vol, index=weights.index)
    return pd.DataFrame({"Marginal": marginal, "Component": marginal * weights,
                         "Share": marginal * weights / vol})


def rolling(returns: pd.Series, benchmark: pd.Series, window: int = 63,
            risk_free: float = .02) -> pd.DataFrame:
    excess = returns - np.expm1(np.log1p(risk_free) / DAYS)
    vol = returns.rolling(window).std() * np.sqrt(DAYS)
    aligned = benchmark.reindex(returns.index)
    return pd.DataFrame({"Volatility": vol, "Sharpe": excess.rolling(window).mean() * DAYS / vol.where(vol > 0),
                         "Beta": returns.rolling(window).cov(aligned) / aligned.rolling(window).var().replace(0, np.nan),
                         "Correlation": returns.rolling(window).corr(aligned)})
