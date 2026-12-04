"""SQLite price storage and USD valuation on a weekday grid."""
from datetime import datetime, timezone
import logging
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

LOGGER = logging.getLogger(__name__)
FX = {"INR": "USDINR=X", "JPY": "USDJPY=X"}
FX_REFERENCES = {"INR": "FRED:DEXINUS", "JPY": "FRED:DEXJPUS"}
ROOT = Path(__file__).resolve().parents[2]


def universe(path: Path = ROOT / "data/universe.csv") -> pd.DataFrame:
    frame = pd.read_csv(path).set_index("symbol")
    if not frame.index.is_unique or frame.isna().any().any():
        raise ValueError("Universe requires unique symbols and complete metadata.")
    if set(frame.currency) - {"USD", *FX}:
        raise ValueError("Universe contains a currency without a configured FX pair.")
    return frame


def database(mode: str, directory: Path = ROOT / "data", *, memory: bool = False) -> Engine:
    if mode not in {"market", "demo"}:
        raise ValueError("Mode must be market or demo.")
    if memory and mode != "demo":
        raise ValueError("In-memory storage is reserved for the synthetic demo.")
    if memory:
        engine = create_engine("sqlite:///:memory:")
    else:
        directory.mkdir(parents=True, exist_ok=True)
        engine = create_engine(f"sqlite:///{directory / (mode + '.sqlite')}")
    with engine.begin() as connection:
        connection.execute(text("PRAGMA journal_mode=WAL"))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS prices (
                symbol TEXT NOT NULL, date TEXT NOT NULL, price REAL,
                currency TEXT NOT NULL, source TEXT NOT NULL,
                retrieved_at TEXT NOT NULL, missing INTEGER NOT NULL,
                PRIMARY KEY(symbol, date)
            )
        """))
        connection.execute(text("""
            CREATE TABLE IF NOT EXISTS market_quotes (
                symbol TEXT NOT NULL, date TEXT NOT NULL, close REAL, volume REAL,
                dividend REAL, split REAL, source TEXT NOT NULL,
                PRIMARY KEY(symbol, date)
            )
        """))
    return engine


def save_prices(engine: Engine, symbol: str, prices: pd.Series, currency: str,
                source: str, quotes: pd.DataFrame | None = None) -> None:
    mode = Path(engine.url.database).stem
    if source.startswith("SYNTHETIC") != (mode in {"demo", ":memory:"}):
        raise ValueError("Price source and cache mode are inconsistent.")
    timestamp = datetime.now(timezone.utc).isoformat()
    rows = []
    for date, value in prices.items():
        missing = not np.isfinite(value) or value <= 0
        rows.append(dict(symbol=symbol, date=date.strftime("%Y-%m-%d"),
                         price=None if missing else float(value), currency=currency,
                         source=source, retrieved_at=timestamp, missing=int(missing)))
    if rows:
        with engine.begin() as connection:
            connection.execute(text("""
                INSERT INTO prices VALUES
                (:symbol,:date,:price,:currency,:source,:retrieved_at,:missing)
                ON CONFLICT(symbol,date) DO UPDATE SET price=excluded.price,
                currency=excluded.currency, source=excluded.source,
                retrieved_at=excluded.retrieved_at, missing=excluded.missing
                WHERE excluded.missing=0 OR prices.missing=1
            """), rows)
            if quotes is not None and not quotes.empty:
                records = quotes.rename_axis("date").reset_index()
                records["date"] = records.date.dt.strftime("%Y-%m-%d")
                records = records.assign(symbol=symbol, source=source).astype(object)
                connection.execute(text("""
                    INSERT INTO market_quotes VALUES (:symbol,:date,:close,:volume,:dividend,:split,:source)
                    ON CONFLICT(symbol,date) DO UPDATE SET close=excluded.close, volume=excluded.volume,
                    dividend=excluded.dividend, split=excluded.split, source=excluded.source
                """), records.where(records.notna(), None).to_dict("records"))


def observations(engine: Engine) -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM prices ORDER BY date, symbol",
                       engine, parse_dates=["date"])


def quote_observations(engine: Engine) -> pd.DataFrame:
    return pd.read_sql("SELECT * FROM market_quotes ORDER BY date, symbol",
                       engine, parse_dates=["date"])


def dollar_volume(quotes: pd.DataFrame, raw: pd.DataFrame, assets: pd.DataFrame) -> pd.DataFrame:
    result = quotes.copy()
    result["USD dollar volume"] = result.close * result.volume
    for currency in FX:
        rates = raw.loc[raw.symbol.eq(fx_symbol(raw, currency))].set_index("date").price
        mask = result.symbol.isin(assets.index[assets.currency.eq(currency)])
        result.loc[mask, "USD dollar volume"] /= result.loc[mask, "date"].map(rates)
    return result


def fx_symbol(raw: pd.DataFrame, currency: str) -> str:
    """Use one primary or fallback FX series for the entire history."""
    primary = FX[currency]
    return primary if (raw.symbol.eq(primary) & raw.price.gt(0)).any() else FX_REFERENCES[currency]


def demo_prices(engine: Engine, assets: pd.DataFrame) -> None:
    if Path(engine.url.database).name not in {"demo.sqlite", ":memory:"}:
        raise ValueError("Synthetic data requires the demo database.")
    dates = pd.bdate_range("2016-01-04", "2025-12-31")
    rng = np.random.default_rng(42)
    global_factor = rng.standard_normal(len(dates))
    classes = {name: rng.standard_normal(len(dates)) for name in sorted(assets.asset_class.unique())}
    for symbol, asset in assets.iterrows():
        scale = {"Fixed Income": .004, "Currency": .005, "Crypto": .04}.get(asset.asset_class, .013)
        increments = .00015 + scale * (
            .35 * global_factor + .45 * classes[asset.asset_class]
            + .7 * rng.standard_normal(len(dates)))
        save_prices(engine, symbol, pd.Series(100 * np.exp(increments.cumsum()), dates),
                    asset.currency, "SYNTHETIC demonstration")
    for currency, symbol in FX.items():
        prices = 100 * np.exp((.002 * rng.standard_normal(len(dates))).cumsum())
        save_prices(engine, symbol, pd.Series(prices, dates), currency, "SYNTHETIC demonstration")


def refresh_market(engine: Engine, assets: pd.DataFrame, start: str | None = None,
                   force: bool = False) -> dict[str, str]:
    import yfinance as yf

    if Path(engine.url.database).name != "market.sqlite":
        raise ValueError("Market refresh requires the market database.")
    yf.set_tz_cache_location(str(Path(engine.url.database).parent / ".yfinance-cache"))
    today = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    requested = pd.Timestamp(start) if start else today - pd.DateOffset(years=10)
    metadata = dict(assets.currency) | {symbol: code for code, symbol in FX.items()}
    result = {}
    for symbol, currency in metadata.items():
        with engine.connect() as connection:
            latest = connection.execute(text("""
                SELECT MAX(date), MAX(retrieved_at), MIN(date) FROM prices
                WHERE symbol=:symbol AND missing=0 AND source='Yahoo Finance via yfinance'
            """), {"symbol": symbol}).one()
        if not force and latest[1] and pd.Timestamp(latest[1]).date() == today.date() and requested >= pd.Timestamp(latest[2]):
            result[symbol] = "Cached"
            continue
        incremental = latest[0] and not force and (start is None or requested >= pd.Timestamp(latest[2]))
        beginning = max(requested, pd.Timestamp(latest[0]) - pd.Timedelta(days=14)) if incremental else requested
        try:
            ticker = yf.Ticker(symbol)

            def fetch(first: pd.Timestamp) -> tuple[pd.Series, pd.DataFrame]:
                history = ticker.history(start=first.strftime("%Y-%m-%d"),
                                         end=today.strftime("%Y-%m-%d"), auto_adjust=False, actions=True, keepna=True,
                                         raise_errors=True, timeout=8)
                if history.empty:
                    raise ValueError("Provider returned no observations.")
                quote_currency = (getattr(ticker, "history_metadata", {}) or {}).get("currency")
                if quote_currency not in {None, currency}:
                    raise ValueError("Provider currency differs from universe metadata.")
                history.index = history.index.tz_localize(None).normalize()
                if not history.index.is_unique:
                    raise ValueError("Provider returned duplicate session dates.")
                series = history["Adj Close"]
                if not (np.isfinite(series) & series.gt(0)).any():
                    raise ValueError("Provider returned no valid adjusted closes.")
                columns = {"Close": "close", "Volume": "volume", "Dividends": "dividend", "Stock Splits": "split"}
                quotes = history.reindex(columns=columns).rename(columns=columns)
                return series, quotes

            series, quotes = fetch(beginning)
            if incremental:
                with engine.connect() as connection:
                    existing = pd.read_sql(text("""
                        SELECT date, price FROM prices WHERE symbol=:symbol AND date>=:start AND missing=0
                    """), connection, params={"symbol": symbol, "start": beginning.strftime("%Y-%m-%d")},
                        parse_dates=["date"]).set_index("date").price
                overlap = pd.concat([existing.rename("stored"), series.rename("new")], axis=1).dropna()
                if not overlap.empty and not np.allclose(overlap.stored, overlap.new, rtol=1e-5, atol=1e-8):
                    series, quotes = fetch(min(requested, pd.Timestamp(latest[2])))
            grid = series.index.union(pd.bdate_range(series.index.min(), series.index.max()))
            save_prices(engine, symbol, series.reindex(grid), currency, "Yahoo Finance via yfinance", quotes)
            result[symbol] = f"Refreshed {len(series)} observations"
        except Exception as error:
            LOGGER.warning("Refresh failed for %s: %s", symbol, error)
            result[symbol] = f"Error: {error}"
    return result


def usd_prices(raw: pd.DataFrame, assets: pd.DataFrame, stale_limit: int = 3) -> pd.DataFrame:
    if raw.empty:
        return pd.DataFrame(columns=assets.index)
    daily = raw.pivot(index="date", columns="symbol", values="price").sort_index()
    weekdays = pd.bdate_range(daily.index.min(), daily.index.max(), name="date")
    daily = daily.reindex(weekdays)
    if stale_limit:
        daily = daily.ffill(limit=stale_limit)
    converted = daily.reindex(columns=assets.index).copy()
    for symbol, currency in assets.currency.items():
        if currency != "USD":
            fx = daily.get(fx_symbol(raw, currency), pd.Series(np.nan, index=daily.index))
            converted[symbol] = converted[symbol] / fx
    return converted


def common_returns(prices: pd.DataFrame) -> pd.DataFrame:
    """Use a contiguous common block so daily statistics cannot compress missing dates."""
    returns = asset_returns(prices)
    valid = returns.notna().all(axis=1)
    groups = (~valid).cumsum()
    blocks = list(returns.loc[valid].groupby(groups.loc[valid], sort=False))
    return max((block for _, block in reversed(blocks)), key=len) if blocks else returns.iloc[:0]


def stress_prices(raw: pd.DataFrame, assets: pd.DataFrame) -> pd.DataFrame:
    """Require observed USD endpoints and a supported local exchange session."""
    from atlas.quality import expected_sessions

    prices = usd_prices(raw, assets, stale_limit=0)
    if prices.empty:
        return prices
    for symbol in prices.columns:
        if symbol.endswith(".T"):
            dates = prices.index
            name = "XTKS"
        elif symbol.endswith(".NS"):
            dates = prices.index[prices.index.year == 2026]
            name = "XNSE"
        else:
            continue
        if len(dates):
            closed = dates.difference(expected_sessions(name, dates[0], dates[-1]))
            prices.loc[closed, symbol] = np.nan
    return prices


def research_returns(prices: pd.DataFrame, mode: str) -> pd.DataFrame:
    """Sample market research on the USD exchange calendar before compounding."""
    if mode == "market" and not prices.empty:
        import exchange_calendars as xcals

        first, last = prices.index[[0, -1]]
        if first == last:
            return common_returns(prices)
        calendar = xcals.get_calendar("XNYS", start=first, end=last)
        sessions = calendar.sessions
        prices = prices.reindex(sessions.tz_localize(None).rename(prices.index.name))
    return common_returns(prices)


def asset_returns(prices: pd.DataFrame) -> pd.DataFrame:
    return prices.pct_change(fill_method=None).replace([np.inf, -np.inf], np.nan)
