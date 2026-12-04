"""Fixed-weight scenario exposures and historical endpoint shocks."""
import numpy as np
import pandas as pd

from atlas.portfolio import validate_weights

WINDOWS = {"Global financial crisis": ("2008-09-12", "2009-03-09"),
           "European sovereign debt crisis": ("2011-07-22", "2011-10-03"),
           "China market sell-off": ("2015-06-12", "2015-08-25"),
           "2018 market correction": ("2018-10-03", "2018-12-24"),
           "COVID-19 crash": ("2020-02-19", "2020-03-23"),
           "2022 rate shock": ("2022-01-03", "2022-12-30"),
           "2023 banking turmoil": ("2023-03-08", "2023-03-24")}


def historical(prices: pd.DataFrame, weights: pd.Series, start: str, end: str) -> pd.DataFrame:
    start_date, end_date = pd.Timestamp(start), pd.Timestamp(end)
    if start_date >= end_date:
        raise ValueError("Stress window must end after its start.")
    levels = prices.reindex(index=[start_date, end_date], columns=weights.index)
    shocks = levels.iloc[1] / levels.iloc[0] - 1
    covered = levels.gt(0) & np.isfinite(levels)
    return loss_table(weights, shocks.where(covered.all())).assign(
        **{"Start observed": covered.iloc[0], "End observed": covered.iloc[1]})


def hypothetical(assets: pd.DataFrame, weights: pd.Series, equity: float = -.2,
                 fx: float = -.1, rates_bps: float = 100, commodity: float = -.15) -> pd.DataFrame:
    meta = assets.loc[weights.index]
    local = meta.asset_class.map({"Equity": equity, "Real Estate": equity,
                                  "Commodity": commodity}).fillna(0.)
    bonds = meta.asset_class.eq("Fixed Income")
    local.loc[bonds] = -meta.loc[bonds, "duration"] * rates_bps / 10_000
    currency = np.where(meta.currency.ne("USD") | meta.asset_class.eq("Currency"), fx, 0.)
    if (local < -1).any() or (currency < -1).any():
        raise ValueError("Scenario implies a negative price.")
    return loss_table(weights, (1 + local) * (1 + currency) - 1)


def loss_table(weights: pd.Series, shocks: pd.Series) -> pd.DataFrame:
    validate_weights(weights)
    shocks = shocks.reindex(weights.index)
    losses = (-shocks * weights).where(weights.ne(0), 0.)
    table = pd.DataFrame({"Weight": weights, "Asset return": shocks,
                          "Portfolio loss contribution": losses, "Covered": shocks.notna()})
    return table


def total_loss(table: pd.DataFrame) -> float:
    return float(table["Portfolio loss contribution"].sum(skipna=False))
