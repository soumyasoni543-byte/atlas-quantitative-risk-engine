"""OpenPyXL export for a reproducible portfolio research snapshot."""
from collections.abc import Mapping
from pathlib import Path
from typing import BinaryIO

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.chart import LineChart, Reference

from atlas import risk, stress
from atlas.data import fx_symbol
from atlas.portfolio import Portfolio, optimise

PERCENT = "0.00%;(0.00%);0.00%"
USD = '"$"#,##0.00;("$"#,##0.00);"$"0.00'
NUMBER = "0.0000;(0.0000);0.0000"
NAVY = "142239"
TEAL = "CDEEE7"


def write_report(output: Path | BinaryIO, mode: str, portfolio: Portfolio,
                 returns: pd.DataFrame, prices: pd.DataFrame, weights: pd.Series,
                 meta: pd.DataFrame, raw: pd.DataFrame, initial: float, cost_bps: float,
                 frequency: str, risk_free: float, benchmark: pd.Series,
                 limits: Mapping[str, float] | None = None) -> Path | BinaryIO:
    if mode not in {"demo", "market"}:
        raise ValueError("Unknown report data mode.")
    wb = Workbook()
    wb.remove(wb.active)

    def sheet(name, title, headers, records, formats=None):
        ws = wb.create_sheet(name)
        ws["B2"] = title
        ws["B3"] = "SYNTHETIC DEMO" if mode == "demo" else "MARKET CACHE"
        ws["B2"].font = Font(name="Calibri", size=14, bold=True, color=NAVY)
        ws["B3"].font = Font(name="Calibri", size=10, bold=True, color="22796C")
        ws.column_dimensions["A"].width = 2
        ws.sheet_view.showGridLines = False
        ws.freeze_panes = "C6"
        for c, value in enumerate(headers, 2):
            cell = ws.cell(5, c, value)
            cell.fill = PatternFill("solid", fgColor=NAVY)
            cell.font = Font(name="Calibri", size=10, color="FFFFFF", bold=True)
        widths = [len(str(col)) + 4 for col in headers]
        for r, record in enumerate(records, 6):
            for c, value in enumerate(record, 2):
                if pd.isna(value):
                    value = None
                if isinstance(value, np.generic):
                    value = value.item()
                cell = ws.cell(r, c, value)
                formula = cell.data_type == "f"
                cell.font = Font(name="Calibri", size=10, color="13704D" if formula and "!" in value else NAVY)
                if not formula and isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
                    cell.data_type = "s"
                if r % 2 == 0:
                    cell.fill = PatternFill("solid", fgColor="EDF4F7")
                if formats and c - 2 in formats:
                    cell.number_format = formats[c - 2]
                if isinstance(value, pd.Timestamp):
                    cell.number_format = "yyyy-mm-dd"
                if value is not None and not formula:
                    widths[c - 2] = max(widths[c - 2], min(64, len(str(value)) + 2) if isinstance(value, str) else 15)
        for c, width in enumerate(widths, 2):
            ws.column_dimensions[get_column_letter(c)].width = max(width, 15)
        ws.auto_filter.ref = f"B5:{get_column_letter(len(headers) + 1)}{ws.max_row}"
        ws.sheet_properties.tabColor = "2C8E80"
        return ws

    history = portfolio.history
    realised = history.Return
    metrics = risk.performance(realised, benchmark, risk_free)
    end_row = len(history) + 5
    overview = sheet("Summary", "ATLAS portfolio research", ["Metric", "Value"], [
        ("Ending wealth (USD)", f"='Return history'!F{end_row}"),
        ("Net return", "=C6/Assumptions!C6-1"),
        ("Annualised return", "=Risk!C6"),
        ("Annualised volatility", "=Risk!C7"),
        ("Maximum drawdown", "=Risk!C11"),
        ("First return date", history.index.min()),
        ("Last return date", history.index.max()),
    ])
    overview["C6"].number_format = USD
    for r in range(7, 11):
        overview.cell(r, 3).number_format = PERCENT
    sheet("Assumptions", "Portfolio assumptions", ["Assumption", "Value"], [
        ("Initial capital (USD)", initial), ("Trading cost (bps)", cost_bps), ("Rebalancing", frequency),
        ("Risk-free rate", risk_free), ("Annual trading observations", 252),
        ("Covariance shrinkage", .15), ("Benchmark", benchmark.name or "Benchmark"),
        ("Vintage", mode), ("Historical stress coverage", "Exact certified endpoints required"),
        ("Hypothetical scenario", "Equity −20%, FX −10%, rates +100 bps, commodities −15%"),
        *[(f"{name} cap", value) for name, value in (limits or {}).items()],
    ])
    holdings = sheet("Holdings", "Targets and closing holdings",
                     ["Symbol", "Asset class", "Target weight", "Closing weight", "Closing value (USD)"],
                     ((symbol, meta.at[symbol, "asset_class"], weight, portfolio.end_weights[symbol],
                       f"=E{row}*Summary!$C$6") for row, (symbol, weight) in enumerate(weights.items(), 6)),
                     {2: PERCENT, 3: PERCENT, 4: USD})
    holdings.sheet_properties.tabColor = "5CC4B5"
    metrics_sheet = sheet("Risk", "Performance and tail risk", ["Metric", "Value"],
                          [*metrics.items(), *((f"{cl:.0%} {name}", value)
                             for cl in [.95, .99] for name, value in risk.tail_risk(realised, cl).items())],
                          {1: NUMBER})
    percent_metrics = {"Annualised return", "Annualised volatility", "Maximum drawdown", "Tracking error", "Alpha"}
    for row in range(6, metrics_sheet.max_row + 1):
        label = metrics_sheet.cell(row, 2).value
        if label in percent_metrics or label.startswith(("95%", "99%")):
            metrics_sheet.cell(row, 3).number_format = PERCENT

    def history_rows():
        for row, (date, values) in enumerate(history.iterrows(), 6):
            opening = "=Assumptions!$C$6" if row == 6 else f"=F{row - 1}"
            yield (date, values.Return, benchmark.get(date), opening, f"=E{row}*(1+C{row})",
                   values.Wealth, values.Cost, values.Turnover, *returns.loc[date])

    history_ws = sheet("Return history", "Daily return and wealth history",
                       ["Date", "Portfolio return", "Benchmark return", "Opening wealth", "Closing wealth",
                        "Python wealth", "Trading cost", "Turnover", *returns.columns],
                       history_rows(), {0: "yyyy-mm-dd", 1: PERCENT, 2: PERCENT, 3: USD, 4: USD, 5: USD, 6: USD,
                                        **{i: PERCENT for i in range(7, 8 + returns.shape[1])}})
    chart = LineChart()
    chart.title = "Portfolio wealth (USD)"
    chart.add_data(Reference(history_ws, min_col=6, min_row=5, max_row=end_row), titles_from_data=True)
    chart.set_categories(Reference(history_ws, min_col=2, min_row=6, max_row=end_row))
    chart.x_axis.tickLblPos = "none"
    chart.width = 22
    overview.add_chart(chart, "E5")

    allocation_rows = []
    for method in ["Equal weight", "Minimum variance", "Maximum Sharpe", "Risk parity"]:
        try:
            fit = optimise(returns, method, risk_free, meta.asset_class, limits)
            allocation_rows.append((method, fit.status, fit.annual_return, fit.annual_volatility, *fit.weights))
        except ValueError as exc:
            allocation_rows.append((method, str(exc), None, None, *[None] * returns.shape[1]))
    sheet("Optimisation", "In-sample allocation estimates",
          ["Method", "Solver status", "Annual return", "Annual volatility", *returns.columns],
          allocation_rows, {i: PERCENT for i in range(2, 4 + returns.shape[1])})

    scenarios = {"Hypothetical": stress.hypothetical(meta, weights)}
    if mode == "market":
        for name, dates in stress.WINDOWS.items():
            scenarios[name] = stress.historical(prices, weights, *dates)
    sheet("Stress", "Fixed-weight stress losses",
          ["Scenario", "Symbol", "Target weight", "Asset return", "Loss contribution", "Covered",
           "Portfolio loss", "Start observed", "End observed"],
          ((name, symbol, *values.iloc[:4], stress.total_loss(table) if i == 0 else None,
            values.get("Start observed"), values.get("End observed"))
           for name, table in scenarios.items() for i, (symbol, values) in enumerate(table.iterrows())),
          {2: PERCENT, 3: PERCENT, 4: PERCENT, 6: PERCENT})
    contribution = portfolio.contributions
    last = get_column_letter(3 + contribution.shape[1])
    attribution = sheet("Attribution", "Daily net return attribution",
                        ["Date", *contribution.columns, "Contribution sum", "Portfolio return"],
                        ((date, *row, f"=SUM(C{i}:{get_column_letter(2 + contribution.shape[1])}{i})",
                          f"='Return history'!C{i}")
                         for i, (date, row) in enumerate(contribution.iterrows(), 6)),
                        {i: PERCENT for i in range(1, 3 + contribution.shape[1])})
    covered_symbols = set(returns.columns) | ({benchmark.name} & set(meta.index))
    provenance = raw.loc[raw.symbol.isin(covered_symbols
                         | {fx_symbol(raw, c) for c in meta.loc[list(covered_symbols), "currency"] if c != "USD"})]
    grouped = provenance.groupby(["symbol", "source", "currency"], as_index=False).agg(
        first_date=("date", "min"), last_date=("date", "max"), last_retrieved=("retrieved_at", "max"),
        missing=("missing", "sum"))
    sheet("Sources", "Market and FX provenance",
          ["Symbol", "Source", "Currency", "First grid date", "Last grid date", "Latest retrieval (UTC)", "Missing rows"],
          grouped.itertuples(index=False, name=None))
    checks = sheet("Checks", "Daily reconciliation to Python",
                   ["Date", "Wealth difference (USD)", "Attribution difference"],
                   ((date, f"='Return history'!F{i}-'Return history'!G{i}",
                     f"=Attribution!{last}{i}-Attribution!{get_column_letter(4 + contribution.shape[1])}{i}")
                    for i, date in enumerate(history.index, 6)),
                   {1: "0.00", 2: "0.000000"})
    for col, threshold in [("C", "0.000001"), ("D", "0.0000000001")]:
        for operator, limit in [("greaterThan", threshold), ("lessThan", "-" + threshold)]:
            checks.conditional_formatting.add(f"{col}6:{col}{end_row}", CellIsRule(
                operator=operator, formula=[limit], fill=PatternFill("solid", fgColor="FFC9CC")))
    if isinstance(output, Path):
        output.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output)
    return output
