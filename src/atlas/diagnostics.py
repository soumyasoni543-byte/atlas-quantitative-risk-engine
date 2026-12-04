"""Concentration, correlation shocks and observable liquidity proxies."""
import numpy as np
import pandas as pd

from atlas.portfolio import validate_weights
from atlas.risk import contributions


def concentration(weights: pd.Series, covariance: pd.DataFrame) -> pd.Series:
    validate_weights(weights)
    cov = covariance.loc[weights.index, weights.index]
    vol = float(np.sqrt(weights @ cov @ weights))
    hhi = float(weights @ weights)
    component = contributions(weights, cov).Component.sum()
    return pd.Series({"HHI": hhi, "Effective holdings": 1 / hhi,
                      "Diversification ratio": float(weights @ np.sqrt(np.diag(cov))) / vol,
                      "Portfolio volatility": vol, "Component volatility sum": component,
                      "Risk contribution residual": component - vol})


def downside_correlation(returns: pd.DataFrame, benchmark: pd.Series) -> tuple[pd.DataFrame, int]:
    downside = returns.loc[benchmark.reindex(returns.index).lt(0)]
    return downside.corr(min_periods=3), len(downside)


def correlation_stress(weights: pd.Series, covariance: pd.DataFrame, severity: float = .75) -> pd.Series:
    """Blend correlations toward perfect positive dependence and hold asset volatilities fixed."""
    validate_weights(weights)
    if not 0 <= severity <= 1:
        raise ValueError("Correlation stress severity must be in [0, 1].")
    cov = covariance.loc[weights.index, weights.index]
    vols = np.sqrt(np.diag(cov))
    stressed = (1 - severity) * cov + severity * np.outer(vols, vols)
    base = float(np.sqrt(weights @ cov @ weights))
    shocked = float(np.sqrt(weights @ stressed @ weights))
    result = {"Base volatility": base, "Stressed volatility": shocked, "Volatility increase": shocked - base}
    return pd.Series(result)


def liquidity_proxy(quotes: pd.DataFrame, weights: pd.Series, capital: float,
                    participation: float = .1) -> pd.DataFrame:
    """Estimate days to trade using authentic USD raw close × units traded."""
    validate_weights(weights)
    if not 0 < participation <= 1 or not np.isfinite(capital) or capital <= 0:
        raise ValueError("Liquidity requires positive capital and participation in (0, 1].")
    out = []
    for symbol, weight in weights.items():
        history = quotes.loc[quotes.symbol.eq(symbol)].sort_values("date").tail(20)
        dollars = history["USD dollar volume"].where(history["USD dollar volume"].gt(0)).dropna()
        adv = dollars.mean() if len(dollars) >= 5 else np.nan
        out.append((symbol, len(dollars), adv, weight * capital / (adv * participation)))
    return pd.DataFrame(out, columns=["Symbol", "Volume observations", "Mean USD daily volume",
                                      "Estimated trading days"]).set_index("Symbol")
