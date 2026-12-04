"""Corporate-action and exchange-session diagnostics for market observations."""
import numpy as np
import pandas as pd

NSE_2026_CLOSURES = pd.DatetimeIndex(pd.to_datetime([
    "2026-01-26", "2026-03-03", "2026-03-26", "2026-03-31", "2026-04-03",
    "2026-04-14", "2026-05-01", "2026-05-28", "2026-06-26", "2026-09-14",
    "2026-10-02", "2026-10-20", "2026-11-10", "2026-11-24", "2026-12-25",
]))
NSE_2026_SPECIAL = pd.DatetimeIndex(["2026-02-01", "2026-11-08"])


def expected_sessions(name: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DatetimeIndex:
    """Return closures and special openings from the supported cash calendars."""
    if name == "XNSE":
        first, last = max(start, pd.Timestamp("2026-01-01")), min(end, pd.Timestamp("2026-12-31"))
        sessions = pd.bdate_range(first, last).difference(NSE_2026_CLOSURES)
        return sessions.union(NSE_2026_SPECIAL[(NSE_2026_SPECIAL >= first) & (NSE_2026_SPECIAL <= last)])
    import exchange_calendars as xcals

    # Pad the construction range so equal dates and holiday endpoints are valid.
    calendar = xcals.get_calendar(name, start=start - pd.Timedelta(days=7), end=end + pd.Timedelta(days=7))
    sessions = calendar.sessions.tz_localize(None)
    return sessions[(sessions >= start) & (sessions <= end)]


def actions(raw: pd.DataFrame, quotes: pd.DataFrame) -> pd.DataFrame:
    """Compare Yahoo adjusted return to its close and distribution convention."""
    joined = quotes.merge(raw[["symbol", "date", "price"]], on=["symbol", "date"], how="left")
    joined = joined.loc[joined.close.gt(0) & joined.price.gt(0)].sort_values(["symbol", "date"])
    series = joined.groupby("symbol")
    previous_close = series.close.shift()
    previous_adjusted = series.price.shift()
    distribution = joined.dividend.fillna(0)
    adjusted_gross = joined.price / previous_adjusted
    expected_gross = joined.close / (previous_close - distribution).where(previous_close > distribution)
    joined["Adjustment return residual"] = adjusted_gross - expected_gross
    joined["Dividend checked"] = distribution.gt(0) & expected_gross.notna() & joined.split.fillna(0).eq(0)
    joined["Split checked"] = joined.split.gt(0) & adjusted_gross.notna()
    joined["Split gross return flag"] = joined["Split checked"] & ~adjusted_gross.between(.5, 2)
    return joined


def trading_sessions(raw: pd.DataFrame, assets: pd.DataFrame,
                     quotes: pd.DataFrame | None = None) -> pd.DataFrame:
    """Count missing sessions within observed history using exchange calendars."""
    us = assets.currency.eq("USD") & ~assets.asset_class.eq("Crypto") & ~assets.index.str.contains("=")
    calendars = dict.fromkeys(assets.index[us], "XNYS")
    calendars.update({symbol: "XTKS" for symbol in assets.index if symbol.endswith(".T")})
    calendars.update({symbol: "XNSE" for symbol in assets.index if symbol.endswith(".NS")})
    out = []
    for symbol, name in calendars.items():
        dates = pd.DatetimeIndex(raw.loc[raw.symbol.eq(symbol) & raw.missing.eq(0), "date"]).sort_values()
        if dates.empty:
            continue
        try:
            first, last = dates[0], dates[-1]
            if name == "XNSE":
                first = max(first, pd.Timestamp("2026-01-01"))
                last = min(last, pd.Timestamp("2026-12-31"))
            if first > last:
                continue
            sessions = expected_sessions(name, first, last)
            unexpected = dates[(dates >= first) & (dates <= last)].difference(sessions)
            placeholders = pd.DatetimeIndex([])
            if quotes is not None:
                marks = quotes.loc[quotes.symbol.eq(symbol)].sort_values("date")
                repeats = marks.volume.eq(0) & marks.close.gt(0) & marks.close.eq(marks.close.shift())
                placeholders = unexpected.intersection(marks.loc[repeats, "date"])
            missing = sessions.difference(dates)
            out.append((symbol, name, len(sessions), len(missing), len(unexpected.difference(placeholders)),
                        "Checked", len(placeholders), first, last,
                        ", ".join(missing.strftime("%Y-%m-%d")),
                        ", ".join(unexpected.difference(placeholders).strftime("%Y-%m-%d"))))
        except (ValueError, IndexError) as error:
            out.append((symbol, name, np.nan, np.nan, np.nan, str(error), np.nan, None, None, "", ""))
    return pd.DataFrame(out, columns=["Symbol", "Calendar", "Expected sessions", "Missing sessions",
                                      "Unexpected dates", "Status", "Closed-session placeholders",
                                      "Audit start", "Audit end", "Missing dates",
                                      "Unclassified dates"]).set_index("Symbol")
