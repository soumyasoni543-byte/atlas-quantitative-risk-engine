"""Prepare a data cache or generate a portfolio workbook."""
import argparse
import logging
from pathlib import Path

import pandas as pd

from atlas.data import database, demo_prices, observations, refresh_market, research_returns, stress_prices, universe, usd_prices


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["demo", "refresh", "report", "reference", "factors"])
    parser.add_argument("--symbols", nargs="+", help="Restrict a market refresh to configured symbols")
    parser.add_argument("--stooq", nargs="+", default=[], help="Eligible US tickers for Stooq reference closes")
    parser.add_argument("--mode", choices=["demo", "market"], default="demo")
    parser.add_argument("--start", help="Explicit historical start date, YYYY-MM-DD")
    parser.add_argument("--force", action="store_true", help="Re-fetch full requested market history")
    parser.add_argument("--output", type=Path, default=Path("reports/atlas.xlsx"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    meta = universe()
    mode = {"demo": "demo", "refresh": "market", "reference": "market", "factors": "market"}.get(args.action, args.mode)

    engine = database(mode)
    try:
        if args.action == "refresh":
            if args.symbols:
                meta = meta.loc[args.symbols]
            status = refresh_market(engine, meta, args.start, args.force)
            for symbol, message in status.items():
                print(f"{symbol}: {message}")
            if any(message.startswith("Error:") for message in status.values()):
                raise SystemExit(1)
            return
        if args.action == "reference":
            from atlas.providers import refresh_reference
            eligible = meta.currency.eq("USD") & ~meta.asset_class.isin(["Crypto", "Currency"])
            if set(args.stooq) - set(meta.index[eligible]):
                parser.error("Stooq references require configured USD US-listed ETFs or stocks.")
            status = refresh_reference(engine, args.start or "2008-01-01", args.stooq)
            for symbol, message in status.items():
                print(f"{symbol}: {message}")
            if any(message.startswith("Error:") for message in status.values()):
                raise SystemExit(1)
            return
        if args.action == "factors":
            from atlas.providers import refresh_factors
            frame = refresh_factors(Path(engine.url.database).parent / "french-daily.csv")
            print(f"{len(frame)} French factor rows: {frame.index.min()} through {frame.index.max()}")
            return
        if mode == "demo" and (args.action == "demo" or observations(engine).empty):
            demo_prices(engine, meta)
        raw = observations(engine)
        valid = raw.loc[raw.missing.eq(0)]
        print(f"{mode.upper()}: {valid.symbol.nunique()} series, {len(valid)} observations, "
              f"{valid.date.min()} to {valid.date.max()}")
        if args.action == "report":
            from atlas.reporting import write_report
            from atlas.portfolio import rebalance_dates, run_portfolio

            symbols = ["SPY", "AGG", "GLD", "VNQ"]
            prices = usd_prices(raw, meta.loc[symbols])
            returns = research_returns(prices, mode)
            weights = pd.Series(1 / len(symbols), index=symbols)
            result = run_portfolio(returns, dict.fromkeys(rebalance_dates(returns.index, "M"), weights))
            observed = stress_prices(raw, meta.loc[symbols]) if mode == "market" else prices
            print(write_report(args.output, mode, result, returns, observed, weights, meta, raw,
                               100_000, 10, "M", .02, returns.SPY))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
