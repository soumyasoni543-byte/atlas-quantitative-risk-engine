"""Daily excess-return regression and Kenneth French three-factor import."""
import io
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np
import pandas as pd
import statsmodels.api as sm

SOURCE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_daily_CSV.zip"


def parse_french(payload: bytes) -> pd.DataFrame:
    with ZipFile(io.BytesIO(payload)) as archive:
        lines = archive.read(archive.namelist()[0]).decode("latin1").splitlines()
    rows = [line.strip() for line in lines if line.split(",")[0].strip().isdigit()
            and len(line.split(",")[0].strip()) == 8]
    if not rows:
        raise ValueError("No daily factor observations found.")
    frame = pd.read_csv(io.StringIO("\n".join(rows)), header=None,
                        names=["Date", "Mkt-RF", "SMB", "HML", "RF"])
    frame.index = pd.to_datetime(frame.pop("Date").astype(str), format="%Y%m%d")
    return frame.replace([-99.99, -999], np.nan).div(100).sort_index()


def fetch_french() -> pd.DataFrame:
    with urlopen(SOURCE, timeout=20) as response:
        return parse_french(response.read())


def synthetic_factors(benchmark: pd.Series, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    daily_rf = np.expm1(np.log1p(.02) / 252)
    return pd.DataFrame({"Mkt-RF": benchmark - daily_rf,
                         "SMB": rng.normal(0, .006, len(benchmark)),
                         "HML": rng.normal(0, .006, len(benchmark)), "RF": daily_rf},
                        index=benchmark.index)


def regress(returns: pd.Series, factors: pd.DataFrame,
            model: str = "CAPM") -> tuple[pd.DataFrame, dict[str, float]]:
    if model not in {"CAPM", "Fama-French 3"}:
        raise ValueError("Unknown factor model.")
    columns = ["Mkt-RF"] if model == "CAPM" else ["Mkt-RF", "SMB", "HML"]
    aligned = factors[columns + ["RF"]].join(returns.rename("Portfolio"), how="inner").dropna()
    if len(aligned) < max(30, len(columns) + 2) or not np.isfinite(aligned).all().all():
        raise ValueError("At least 30 aligned finite observations are required.")
    design = sm.add_constant(aligned[columns], has_constant="add")
    if np.linalg.matrix_rank(design) < design.shape[1]:
        raise ValueError("Factor design is rank deficient.")
    result = sm.OLS(aligned.Portfolio - aligned.RF, design).fit(cov_type="HAC", cov_kwds={"maxlags": 5})
    return pd.DataFrame({"Coefficient": result.params, "Std error": result.bse,
                         "t statistic": result.tvalues, "p-value": result.pvalues}), {
                             "R-squared": result.rsquared, "Observations": result.nobs}
