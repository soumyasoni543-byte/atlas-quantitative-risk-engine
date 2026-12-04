"""European Black–Scholes–Merton analytics with continuous dividend yield."""
from dataclasses import dataclass
import math

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm


@dataclass(frozen=True)
class Option:
    price: float
    delta: float
    gamma: float
    vega: float
    theta: float
    rho: float


def black_scholes(spot: float, strike: float, time: float, rate: float, vol: float,
                  kind: str = "call", dividend: float = 0) -> Option:
    if (not all(map(math.isfinite, (spot, strike, time, rate, vol, dividend)))
            or min(spot, strike, time, vol) <= 0 or kind not in {"call", "put"}):
        raise ValueError("Use positive spot, strike, time and volatility and call or put.")
    root = math.sqrt(time)
    d1 = (math.log(spot / strike) + (rate - dividend + vol ** 2 / 2) * time) / (vol * root)
    d2 = d1 - vol * root
    ds, dk = math.exp(-dividend * time), math.exp(-rate * time)
    sign = 1 if kind == "call" else -1
    cdf1, cdf2 = norm.cdf(sign * d1), norm.cdf(sign * d2)
    density = norm.pdf(d1)
    return Option(sign * (spot * ds * cdf1 - strike * dk * cdf2),
                  sign * ds * cdf1, ds * density / (spot * vol * root),
                  spot * ds * density * root,
                  -spot * ds * density * vol / (2 * root)
                  + sign * (dividend * spot * ds * cdf1 - rate * strike * dk * cdf2),
                  sign * strike * time * dk * cdf2)


def implied_vol(price: float, spot: float, strike: float, time: float, rate: float,
                kind: str = "call", dividend: float = 0) -> float:
    black_scholes(spot, strike, time, rate, .2, kind, dividend)
    a, b = spot * math.exp(-dividend * time), strike * math.exp(-rate * time)
    lower, upper = (max(0, a - b), a) if kind == "call" else (max(0, b - a), b)
    if not lower <= price < upper:
        raise ValueError("Option price lies outside no-arbitrage bounds.")
    if price == lower:
        return 0.
    return brentq(lambda vol: black_scholes(spot, strike, time, rate, vol, kind, dividend).price - price,
                  1e-12, 100, xtol=1e-12)


def payoff(strike: float, premium: float, kind: str) -> pd.DataFrame:
    if strike <= 0 or premium < 0 or kind not in {"call", "put"}:
        raise ValueError("Invalid payoff inputs.")
    spots = np.linspace(strike * .4, strike * 1.6, 121)
    intrinsic = np.maximum((spots - strike) * (1 if kind == "call" else -1), 0)
    return pd.DataFrame({"Expiry spot": spots, "Payoff": intrinsic, "Net payoff": intrinsic - premium})


def hedge_example(spots: pd.Series, strike: float, maturity: float, rate: float,
                  vol: float, kind: str = "call") -> pd.DataFrame:
    """Hedge one short option through expiry, with equally spaced trading times."""
    if len(spots) < 2 or (spots <= 0).any() or not np.isfinite(spots).all():
        raise ValueError("Provide at least two positive finite spot observations.")
    dt = maturity / (len(spots) - 1)
    opening = black_scholes(float(spots.iloc[0]), strike, maturity, rate, vol, kind)
    cash, shares = opening.price - opening.delta * spots.iloc[0], opening.delta
    rows = [(spots.iloc[0], shares, cash, opening.price, 0.)]
    for i, spot in enumerate(spots.iloc[1:], 1):
        cash *= math.exp(rate * dt)
        if i < len(spots) - 1:
            option = black_scholes(float(spot), strike, maturity - dt * i, rate, vol, kind)
            market, target = option.price, option.delta
        else:
            market, target = max((spot - strike) * (1 if kind == "call" else -1), 0), 0.
        cash -= (target - shares) * spot
        shares = target
        rows.append((spot, shares, cash, market, cash + shares * spot - market))
    return pd.DataFrame(rows, index=spots.index,
                        columns=["Spot", "Shares", "Cash", "Option liability", "Hedged P&L"])
