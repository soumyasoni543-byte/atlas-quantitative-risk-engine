"""Public reference data kept separate from tradable adjusted-price series."""
import io
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd
from sqlalchemy.engine import Engine

from atlas.data import save_prices
from atlas.factors import fetch_french, SOURCE as FRENCH_SOURCE

FRED = {"DEXINUS": "INR", "DEXJPUS": "JPY", "SP500": "USD"}
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
STOOQ_URL = "https://stooq.com/q/d/l/"


def csv_response(url: str, parameters: dict[str, str]) -> pd.DataFrame:
    request = Request(url + "?" + urlencode(parameters), headers={"User-Agent": "ATLAS research/0.2"})
    with urlopen(request, timeout=15) as response:
        return pd.read_csv(io.BytesIO(response.read()))


def parse_reference(frame: pd.DataFrame, date: str, value: str) -> pd.Series:
    if not {date, value}.issubset(frame.columns):
        raise ValueError("Provider returned an unexpected CSV schema.")
    dates = pd.to_datetime(frame[date], format="%Y-%m-%d")
    values = pd.to_numeric(frame[value].replace(".", np.nan), errors="raise")
    result = pd.Series(values.to_numpy(), index=pd.DatetimeIndex(dates)).sort_index()
    if result.empty or not result.index.is_unique or not (result.gt(0) & np.isfinite(result)).any():
        raise ValueError("Provider returned no unique usable observations.")
    return result


def refresh_reference(engine: Engine, start: str, stooq_symbols: list[str]) -> dict[str, str]:
    """Store FRED series and opt-in Stooq reference prices under separate identifiers."""
    if Path(engine.url.database).name != "market.sqlite":
        raise ValueError("Reference ingestion requires the market database.")
    start_date = pd.Timestamp(start)
    results = {}
    for code, currency in FRED.items():
        try:
            raw = csv_response(FRED_URL, {"id": code, "cosd": start_date.strftime("%Y-%m-%d")})
            series = parse_reference(raw, "observation_date", code)
            save_prices(engine, "FRED:" + code, series, currency, "FRED " + code)
            results[code] = f"{series.notna().sum()} reference observations"
        except (OSError, ValueError) as error:
            results[code] = f"Error: {error}"
    for symbol in stooq_symbols:
        if not symbol.isascii() or not symbol.isalnum():
            raise ValueError("Stooq symbols must be configured US alphanumeric tickers.")
        try:
            raw = csv_response(STOOQ_URL, {"s": symbol.lower() + ".us", "i": "d",
                                          "d1": start_date.strftime("%Y%m%d")})
            series = parse_reference(raw, "Date", "Close")
            save_prices(engine, "STOOQ:" + symbol, series, "USD", "Stooq daily reference close")
            results[symbol] = f"{series.notna().sum()} reference observations"
        except (OSError, ValueError) as error:
            results[symbol] = f"Error: {error}"
    return results


def refresh_factors(path: Path) -> pd.DataFrame:
    frame = fetch_french()
    frame = frame.assign(source=FRENCH_SOURCE, retrieved_at=pd.Timestamp.now(tz="UTC").isoformat())
    temporary = path.with_suffix(".tmp")
    frame.to_csv(temporary, index_label="date")
    temporary.replace(path)
    return frame
