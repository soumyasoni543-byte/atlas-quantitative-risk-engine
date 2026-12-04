"""Independent numerical benchmarks and phase-two regression checks."""
import math

import numpy as np
import pandas as pd
import pytest

from atlas import diagnostics, risk, stress
from atlas.data import asset_returns, database, research_returns, save_prices, stress_prices, usd_prices
from atlas.quality import expected_sessions, trading_sessions
from atlas.portfolio import backtest, covariance, frontier, optimise, run_portfolio
from atlas.providers import parse_reference
from atlas.simulation import simulate


def test_performance_hand_fixture():
    returns = pd.Series([.01, -.02, .03, -.01])
    performance = risk.performance(returns, risk_free=0)
    expected_std = math.sqrt((.0075**2 + .0225**2 + .0275**2 + .0125**2) / 3)
    assert performance["Annual arithmetic return"] == pytest.approx(.63)
    assert performance["Annualised return"] == pytest.approx((1.01 * .98 * 1.03 * .99)**63 - 1)
    assert performance["Annualised volatility"] == pytest.approx(expected_std * math.sqrt(252))
    assert performance.Sharpe == pytest.approx(.63 / (expected_std * math.sqrt(252)))
    assert performance.Sortino == pytest.approx(.63 / math.sqrt(252 * (.02**2 + .01**2) / 4))
    assert performance["Maximum drawdown"] == pytest.approx(-.02)


def test_independent_normal_and_empirical_tail():
    returns = pd.Series([.02, .01, 0., -.01, -.02])
    expected_normal = math.sqrt(.001 / 4) * 1.64485362695147
    summary = risk.tail_risk(returns, .95, paths=250_000)
    assert summary["Historical VaR"] == .02
    assert summary["Expected shortfall"] == pytest.approx(.02)
    assert summary["Parametric VaR"] == pytest.approx(expected_normal)
    assert summary["Monte Carlo VaR"] == pytest.approx(expected_normal, abs=.00022)
    fractional = risk.tail_risk(returns, .7)
    assert fractional["Expected shortfall"] == pytest.approx((.02 + .5 * .01) / 1.5)


def test_monitor_uses_empirical_rank_and_no_current_day():
    series = pd.Series([-.04, -.03, -.02, -.01, -.99, .1])
    result = risk.var_monitor(series, .75, 4)
    assert result.iloc[0].VaR == .03
    assert result.iloc[0]["Expected shortfall"] == pytest.approx(.04)
    assert bool(result.iloc[0].Exception)
    assert not bool(result.iloc[1].Exception)


def test_christoffersen_transition_likelihood():
    # 19 zero-to-zero, 10 zero-to-one, 10 one-to-zero, 20 one-to-one.
    hits = pd.Series(([0, 0, 0, 1, 1, 1] * 10) + [0]).iloc[1:]
    result = risk.independence(hits)
    assert [result[f"n{i}{j}"] for i, j in [(0, 0), (0, 1), (1, 0), (1, 1)]] == [19, 10, 10, 20]
    pooled = 30 / 59
    log_null = 30 * math.log(pooled) + 29 * math.log1p(-pooled)
    log_alt = sum(h * math.log(h / n) + (n-h) * math.log1p(-h / n) for h, n in [(10, 29), (20, 30)])
    expected = math.erfc(math.sqrt(log_alt - log_null))
    assert result["Christoffersen p-value"] == pytest.approx(expected)
    assert math.isnan(risk.independence(pd.Series([0, 0, 1]))["Christoffersen p-value"])


def test_shrinkage_and_correlation_hand_fixture():
    data = pd.DataFrame({"A": [-.01, 0, .01], "B": [-.02, 0, .02]})
    cov = covariance(data, .25)
    np.testing.assert_allclose(cov, [[.0001, .00015], [.00015, .0004]], atol=1e-11)
    w = pd.Series([.25, .75], index=data.columns)
    results = diagnostics.concentration(w, cov)
    expected_vol = math.sqrt(.25**2*.0001 + 2*.25*.75*.00015 + .75**2*.0004)
    assert results["HHI"] == .625
    assert results["Effective holdings"] == 1.6
    assert results["Diversification ratio"] == pytest.approx(.0175 / expected_vol)
    assert results["Risk contribution residual"] == pytest.approx(0, abs=1e-13)
    marg = risk.contributions(w, cov).Marginal
    assert marg.A == pytest.approx((.25*.0001 + .75*.00015) / expected_vol)
    assert diagnostics.correlation_stress(w, cov, 1)["Stressed volatility"] == pytest.approx(.0175)


def test_tangency_minvar_and_frontier_closed_form():
    data = pd.DataFrame({"A": [.011, -.009, .011, -.009],
                         "B": [.022, .022, -.018, -.018]})
    assert optimise(data, "Maximum Sharpe", risk_free=0).weights.A == pytest.approx(2/3, abs=1e-5)
    efficient = frontier(data, points=5, risk_free=0)
    for _, row in efficient.iterrows():
        b = (row.Return / 252 - .001) / .001
        expected = math.sqrt(252 * (4/3) * ((1-b)**2 * .01**2 + b**2 * .02**2))
        assert row.Volatility == pytest.approx(expected, abs=1e-7)


def test_fx_multiplicative_portfolio_return():
    date = pd.bdate_range("2024-01-01", periods=2)
    raw = pd.DataFrame({"date": list(date) * 3, "symbol": ["I", "I", "U", "U", "FRED:DEXINUS", "FRED:DEXINUS"],
                        "price": [800., 880., 100., 105., 80., 88.]})
    meta = pd.DataFrame({"currency": ["INR", "USD"]}, index=["I", "U"])
    prices = usd_prices(raw, meta, 0)
    returns = asset_returns(prices).dropna()
    w = pd.Series([.4, .6], index=meta.index)
    assert run_portfolio(returns, {date[1]: w}, 100, 0).history.Wealth.iloc[0] == pytest.approx(103)


def test_reference_parser_and_source_isolation(tmp_path):
    frame = pd.DataFrame({"date": ["2024-01-01", "2024-01-02"], "rate": ["80", "."]})
    series = parse_reference(frame, "date", "rate")
    assert series.iloc[0] == 80 and np.isnan(series.iloc[1])
    demo, market = database("demo", tmp_path), database("market", tmp_path)
    with pytest.raises(ValueError):
        save_prices(demo, "FX", series, "INR", "FRED")
    with pytest.raises(ValueError):
        save_prices(market, "FX", series, "INR", "SYNTHETIC")
    demo.dispose()
    market.dispose()


@pytest.mark.parametrize("model", ["Gaussian", "Student-t", "Bootstrap"])
def test_simulation_modes_reproducible_and_covariance(model):
    data = pd.DataFrame(np.random.default_rng(42).normal(0, .01, (300, 2)), columns=["A", "B"])
    w = pd.Series([.4, .6], index=data.columns)
    first = simulate(data, w, 100, 15_000, 3, batch=1000, model=model)
    repeat = simulate(data, w, 100, 15_000, 3, batch=115, model=model)
    np.testing.assert_allclose(first.terminal, repeat.terminal)
    assert first.log_covariance_relative_error < .08
    row = first.convergence.iloc[-1]
    assert row["Loss probability lower"] < first.loss_probability < row["Loss probability upper"]


def test_backtest_cash_and_drift_by_hand():
    dates = pd.bdate_range("2024-01-01", periods=8)
    sample = pd.DataFrame({"A": [.001, .002, .004, .000, .1, 0, 0, .1],
                           "B": [.003, .001, .002, .010, 0, .1, 0, 0]}, index=dates)
    result = backtest(sample, 3, 4, 100, 100)["Equal weight"]
    paid = 100 / 1.01
    np.testing.assert_allclose(result.history.Wealth, np.array([1.05, 1.1, 1.1, 1.155]) * paid)
    np.testing.assert_allclose(result.history.Cost, [100-paid, 0, 0, 0])
    assert result.end_weights.A == pytest.approx(1.21 / (1.21 + 1.1))


def test_stress_requires_both_observed_endpoints():
    assert len(stress.WINDOWS) == 7
    date = pd.to_datetime(["2011-07-22", "2011-10-03"])
    values = pd.DataFrame({"A": [10., 8.], "B": [np.nan, 5.]}, index=date)
    result = stress.historical(values, pd.Series({"A": .5, "B": .5}), *stress.WINDOWS["European sovereign debt crisis"])
    assert result.Covered.to_dict() == {"A": True, "B": False}
    assert bool(result.loc["B", "End observed"])
    assert np.isnan(stress.total_loss(result))


def test_market_clock_compounds_through_exchange_holiday():
    dates = pd.bdate_range("2024-07-01", "2024-07-05")
    prices = pd.DataFrame({"A": [100., 100., 100., 110., 121.]}, index=dates)
    market = research_returns(prices, "market")
    assert pd.Timestamp("2024-07-04") not in market.index
    assert market.A.iloc[-1] == pytest.approx(.21)
    assert len(research_returns(prices, "demo")) == 4


def test_exchange_specific_calendar_audit():
    nse = expected_sessions("XNSE", pd.Timestamp("2026-01-25"), pd.Timestamp("2026-02-02"))
    assert pd.Timestamp("2026-01-26") not in nse
    assert pd.Timestamp("2026-02-01") in nse
    dates = pd.to_datetime(["2018-12-21", "2018-12-24", "2018-12-25"])
    raw = pd.DataFrame({"date": dates, "symbol": "7203.T", "missing": 0, "price": [100., 100., 99.]})
    quotes = raw.assign(close=raw.price, volume=[100., 0., 100.])
    assets = pd.DataFrame({"asset_class": ["Equity"], "currency": ["JPY"]}, index=["7203.T"])
    row = trading_sessions(raw, assets, quotes).loc["7203.T"]
    assert row["Closed-session placeholders"] == 1
    assert row["Unexpected dates"] == 0
    fx = raw.assign(symbol="USDJPY=X", price=100.)
    prices = stress_prices(pd.concat([raw, fx]), assets)
    assert pd.isna(prices.loc["2018-12-24", "7203.T"])
    assert prices.loc["2018-12-25", "7203.T"] == pytest.approx(.99)
