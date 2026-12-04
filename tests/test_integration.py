import io
import socket
import sys
from pathlib import Path
from types import ModuleType

import pandas as pd
import pytest
import streamlit as st
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from atlas.data import asset_returns, database, demo_prices, observations, universe, usd_prices
from atlas.portfolio import rebalance_dates, run_portfolio
from atlas.reporting import write_report


def test_deployment_entrypoint_does_not_use_global_dashboard_package(tmp_path, monkeypatch):
    entrypoint = Path("streamlit_app.py").resolve()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "dashboard", ModuleType("dashboard"))
    app = AppTest.from_file(str(entrypoint), default_timeout=90).run()
    assert not app.exception
    assert not app.error
    assert app.title[0].value == "Executive Overview"
    assert "SYNTHETIC DEMO" in app.info[0].value


@pytest.fixture
def public_dashboard(monkeypatch):
    def reject(*args, **kwargs):
        raise AssertionError("The public dashboard tried to connect to a network socket.")

    monkeypatch.setattr(socket.socket, "connect", reject)
    monkeypatch.setattr(socket.socket, "connect_ex", reject)
    return AppTest.from_file("streamlit_app.py", default_timeout=90).run()


def test_workbook_reconciliation(tmp_path):
    meta = universe().loc[["SPY", "AGG"]]
    engine = database("demo", tmp_path)
    demo_prices(engine, meta)
    raw = observations(engine)
    engine.dispose()
    prices = usd_prices(raw, meta).iloc[:45]
    returns = asset_returns(prices).dropna()
    weights = pd.Series(.5, index=meta.index)
    portfolio = run_portfolio(returns, dict.fromkeys(rebalance_dates(returns.index, "M"), weights))
    path = write_report(tmp_path / "report.xlsx", "demo", portfolio, returns, prices, weights, meta,
                        raw, 100_000, 10, "M", .02, returns.SPY)
    book = load_workbook(path)
    history = book["Return history"]
    attribution = book["Attribution"]
    checks = book["Checks"]
    wealth = 100_000
    for row in range(6, history.max_row + 1):
        assert history[f"F{row}"].value == f"=E{row}*(1+C{row})"
        assert history[f"E{row}"].value == ("=Assumptions!$C$6" if row == 6 else f"=F{row-1}")
        assert checks[f"C{row}"].value == f"='Return history'!F{row}-'Return history'!G{row}"
        assert checks[f"D{row}"].value == f"=Attribution!F{row}-Attribution!G{row}"
        wealth *= 1 + history[f"C{row}"].value
        assert wealth == pytest.approx(history[f"G{row}"].value, abs=1e-7, rel=0)
        assert sum(attribution.cell(row, column).value for column in (3, 4, 5)) == pytest.approx(
            history[f"C{row}"].value, abs=1e-12, rel=0)
    assert wealth == pytest.approx(portfolio.history.Wealth.iloc[-1])
    assert book["Summary"]["B3"].value == "SYNTHETIC DEMO"
    assert len(book.sheetnames) == 10


@pytest.mark.parametrize("page", ["Executive Overview", "Global Markets", "Portfolio Builder", "Optimisation",
                                  "Risk Analytics", "Monte Carlo", "Stress Testing", "Derivatives",
                                  "Factor Analysis", "Backtesting", "Data Quality"])
def test_dashboard_pages(page, public_dashboard):
    app = public_dashboard
    app.sidebar.radio[0].set_value(page).run()
    assert not app.exception
    assert not app.error
    assert app.title[0].value == page
    assert "SYNTHETIC DEMO" in app.info[0].value
    assert not any(item.label == "Data source" for item in app.sidebar.selectbox)


@pytest.mark.parametrize("page,label,paths", [
    ("Monte Carlo", "Run simulation", 100),
    ("Backtesting", "Run walk-forward", None),
    ("Executive Overview", "Prepare Excel report", None),
])
def test_dashboard_actions(page, label, paths, public_dashboard, monkeypatch):
    app = public_dashboard
    payloads = []
    original = st.download_button

    def audited_download(label, data, *args, **kwargs):
        payloads.append(data)
        return original(label, data, *args, **kwargs)

    monkeypatch.setattr(st, "download_button", audited_download)
    app.sidebar.radio[0].set_value(page).run()
    if paths:
        next(item for item in app.number_input if item.label == "Paths").set_value(paths)
    next(button for button in app.button if button.label == label).click().run()
    assert not app.exception
    assert not app.error
    assert len(app.get("download_button")) == 1 if page == "Executive Overview" else len(app.get("plotly_chart")) >= 1
    if page == "Executive Overview":
        with io.BytesIO(payloads[0]) as payload:
            book = load_workbook(payload, read_only=True)
            assert book["Summary"]["B3"].value == "SYNTHETIC DEMO"
            assert book["Checks"].max_row == 2612
            book.close()
