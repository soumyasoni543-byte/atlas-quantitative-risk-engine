"""Run reproducible market-data, model and workbook audit diagnostics."""
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import load_workbook

from atlas import quality, risk, stress
from atlas.data import database, observations, quote_observations, research_returns, stress_prices, universe, usd_prices
from atlas.portfolio import backtest, rebalance_dates, run_portfolio
from atlas.simulation import simulate

SYMBOLS = ["SPY", "AGG", "GLD", "VNQ"]


def check_workbook(path: Path) -> None:
    workbook = load_workbook(path, read_only=True)
    required = {"Summary", "Assumptions", "Holdings", "Risk", "Return history",
                "Optimisation", "Stress", "Attribution", "Sources", "Checks"}
    if set(workbook.sheetnames) != required:
        raise ValueError(f"Unexpected sheets in {path}")
    for sheet in workbook:
        if not sheet["B2"].value or not sheet["B3"].value or not sheet["B5"].value:
            raise ValueError(f"Missing title, data mode or header in {sheet.title}")
    history, attribution, checks = (workbook[name] for name in ("Return history", "Attribution", "Checks"))
    wealth = workbook["Assumptions"]["C6"].value
    max_wealth = max_attribution = 0.
    rows = 0
    for row, (daily, component, check) in enumerate(zip(history.iter_rows(min_row=6),
            attribution.iter_rows(min_row=6), checks.iter_rows(min_row=6), strict=True), 6):
        assert daily[5].value == f"=E{row}*(1+C{row})"
        assert daily[4].value == ("=Assumptions!$C$6" if row == 6 else f"=F{row-1}")
        assert check[2].value == f"='Return history'!F{row}-'Return history'!G{row}"
        assert daily[5].number_format.startswith('"$"') and daily[2].number_format.startswith("0.00%")
        wealth *= 1 + daily[2].value
        max_wealth = max(max_wealth, abs(wealth - daily[6].value))
        max_attribution = max(max_attribution, abs(sum(cell.value for cell in component[2:-2]) - daily[2].value))
        rows += 1
    assert max_wealth < 1e-6 and max_attribution < 1e-10
    assert workbook["Summary"]["C6"].value == f"='Return history'!F{rows + 5}"
    print(f"{path.name}: {len(required)} tabs, {rows} rows, max wealth difference {max_wealth:.4g}, "
          f"max attribution difference {max_attribution:.4g}")
    workbook.close()


def main() -> None:
    meta = universe()
    print("Configured assets:", meta.asset_class.value_counts().to_dict())
    for mode in ("demo", "market"):
        engine = database(mode)
        try:
            raw = observations(engine)
            quotes = quote_observations(engine)
        finally:
            engine.dispose()
        valid = raw.loc[raw.missing.eq(0)]
        print(mode.upper(), "missing stored rows", int(raw.missing.sum()))
        print(valid.groupby("source").agg(series=("symbol", "nunique"), rows=("date", "size"),
                                         first=("date", "min"), last=("date", "max")).to_string())
        if mode == "market" and not raw.empty:
            observed = stress_prices(raw, meta)
            weights = pd.Series(1 / len(meta), index=meta.index)
            for name, dates in stress.WINDOWS.items():
                table = stress.historical(observed, weights, *dates)
                excluded = ", ".join(table.index[~table.Covered]) or "None"
                print(name, dates, f"covered={table.Covered.sum()}/{len(table)}", f"excluded={excluded}")
            calendars = quality.trading_sessions(raw, meta, quotes)
            print("Calendar checks:", calendars.groupby(["Calendar", "Status"]).agg(
                series=("Expected sessions", "size"), expected=("Expected sessions", "sum"),
                missing=("Missing sessions", "sum"), unexpected=("Unexpected dates", "sum")).to_string())
            reviewed = quality.actions(raw, quotes)
            dividend = reviewed.loc[reviewed["Dividend checked"], "Adjustment return residual"].abs()
            print(f"Corporate actions: {len(dividend)} comparable dividends, "
                  f"{(dividend > .0005).sum()} residuals above 5bp, "
                  f"{reviewed['Split checked'].sum()} comparable splits, "
                  f"{reviewed['Split gross return flag'].sum()} split gross-return flags")
        report = Path(f"reports/atlas-{mode}.xlsx")
        if report.exists():
            check_workbook(report)
        if mode != "market":
            continue
        returns = research_returns(usd_prices(raw, meta.loc[SYMBOLS]), mode)
        if len(returns) < 254:
            print("Insufficient actual prices for the reference portfolio.")
            continue
        strategies = backtest(returns)
        first = strategies["Equal weight"].history.index[0]
        bench = returns.SPY.loc[first:]
        comparison = {}
        for name, result in strategies.items():
            comparison[name] = risk.performance(result.history.Return, bench).to_dict() | {
                "Traded/opening wealth": result.history.Turnover.sum(),
                "Trading costs": result.history.Cost.sum()}
        comparison["SPY gross"] = risk.performance(bench, bench).to_dict()
        balanced = pd.Series({"SPY": .6, "AGG": .4})
        benchmark = run_portfolio(returns.loc[bench.index, balanced.index],
            dict.fromkeys(rebalance_dates(bench.index, "M"), balanced), cost_bps=0)
        comparison["60/40 gross"] = risk.performance(benchmark.history.Return, bench).to_dict()
        fields = ["Annualised return", "Annualised volatility", "Sharpe", "Maximum drawdown",
                  "Traded/opening wealth", "Trading costs"]
        print(f"Walk-forward {first.date()} through {bench.index[-1].date()}; {len(bench)} observations")
        print(pd.DataFrame(comparison).T[fields].round(6).to_string())
        weights = pd.Series(.25, index=returns.columns)
        for model in ("Gaussian", "Student-t", "Bootstrap"):
            result = simulate(returns, weights, model=model)
            print(f"{model} covariance error {result.log_covariance_relative_error:.6f}")
            print(result.convergence.round(6).to_string())


if __name__ == "__main__":
    main()
