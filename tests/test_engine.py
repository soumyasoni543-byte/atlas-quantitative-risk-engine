import io
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from atlas import derivatives as opt, factors, risk, stress
from atlas.data import asset_returns, common_returns, database, demo_prices, observations, refresh_market, save_prices, universe, usd_prices
from atlas.portfolio import backtest, covariance, frontier, optimise, rebalance_dates, run_portfolio, validate_weights
from atlas.simulation import simulate


@pytest.fixture
def sample():
    return pd.DataFrame(np.random.default_rng(4).normal([.0004, .0002], [.01, .005], (80, 2)),
                        index=pd.bdate_range("2024-01-01", periods=80), columns=["A", "B"])


def test_universe():
    assets = universe()
    assert len(assets) == 58
    assert len(set(assets.asset_class)) == 6
    assert {"USD", "INR", "JPY"} == set(assets.currency)


def test_sqlite_fx_and_idempotency(tmp_path):
    engine = database("market", tmp_path)
    dates = pd.bdate_range("2024-01-01", periods=3)
    meta = pd.DataFrame({"currency": ["INR"]}, index=["ABC"])
    save_prices(engine, "ABC", pd.Series([800, 990, np.nan], dates), "INR", "fixture")
    save_prices(engine, "ABC", pd.Series([np.nan], dates[1:2]), "INR", "fixture")
    save_prices(engine, "USDINR=X", pd.Series([80, 90, 100], dates), "INR", "fixture")
    raw = observations(engine)
    assert (len(raw), raw.missing.sum()) == (6, 1)
    np.testing.assert_allclose(usd_prices(raw, meta).ABC, [10, 11, 9.9])
    np.testing.assert_allclose(asset_returns(usd_prices(raw, meta)).ABC.iloc[1:], [.1, -.1])
    assert np.isnan(usd_prices(raw, meta, stale_limit=0).ABC.iloc[-1])
    with pytest.raises(ValueError):
        demo_prices(engine, universe())
    engine.dispose()


def test_demo_isolated_and_deterministic(tmp_path):
    meta = universe().loc[["SPY", "7203.T"]]
    engine = database("demo", tmp_path)
    demo_prices(engine, meta)
    first = observations(engine)
    demo_prices(engine, meta)
    second = observations(engine)
    pd.testing.assert_series_equal(first.price, second.price)
    assert second.missing.sum() == 0
    assert not (tmp_path / "market.sqlite").exists()
    engine.dispose()


def test_refresh_cache_and_adjustment_restatement(tmp_path, monkeypatch):
    import yfinance as yf
    engine = database("market", tmp_path)
    meta = universe().loc[["SPY"]]
    stamp = pd.Timestamp.now(tz="UTC").tz_localize(None).normalize()
    dates = pd.bdate_range(stamp - pd.Timedelta(days=40), stamp - pd.Timedelta(days=1))
    start = dates[0].strftime("%Y-%m-%d")
    calls = []

    class Provider:
        def __init__(self, symbol):
            self.symbol = symbol

        def history(self, *, start, end, auto_adjust, **kwargs):
            assert not auto_adjust
            calls.append((self.symbol, start))
            return pd.DataFrame({"Close": revision[0], "Adj Close": revision[0]}, index=dates).loc[start:end]

    monkeypatch.setattr(yf, "Ticker", Provider)
    monkeypatch.setattr(yf, "set_tz_cache_location", lambda _: None)
    revision = [100.]
    assert refresh_market(engine, meta, start)["SPY"].startswith("Refreshed")
    assert refresh_market(engine, meta, start)["SPY"] == "Cached"
    assert len(calls) == 3
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE prices SET retrieved_at='2000-01-01T00:00:00+00:00'")
    revision[0] = 90.
    refresh_market(engine, meta, start)
    assert len(calls) == 9
    assert observations(engine).price.dropna().eq(90).all()
    engine.dispose()


def test_common_returns_do_not_compress_missing_dates():
    prices = pd.DataFrame({"A": [100, 101, 102, np.nan, 110, 111, 112]},
                          index=pd.bdate_range("2024-01-01", periods=7))
    result = common_returns(prices)
    assert result.index.equals(prices.index[-2:])


@pytest.mark.parametrize("weights", [[.4, .4], [1.1, -.1], [np.nan, 1]])
def test_invalid_weights(weights):
    with pytest.raises(ValueError):
        validate_weights(pd.Series(weights, index=["A", "B"]))


def test_rebalanced_accounting():
    dates = pd.bdate_range("2024-01-01", periods=2)
    returns = pd.DataFrame([[.1, 0], [0, .1]], index=dates, columns=["A", "B"])
    weights = pd.Series([.5, .5], index=returns.columns)
    result = run_portfolio(returns, {dates[0]: weights}, 100, 100)
    np.testing.assert_allclose(result.history.Wealth, np.array([105, 110]) / 1.01)
    np.testing.assert_allclose(result.contributions.sum(axis=1), result.history.Return)
    np.testing.assert_allclose(result.end_weights, [.5, .5])
    rebalanced = run_portfolio(returns, dict.fromkeys(dates, weights), 100, 0)
    assert rebalanced.history.Wealth.iloc[-1] == pytest.approx(110.25)


def test_rebalance_schedule():
    dates = pd.bdate_range("2024-01-30", "2024-02-02")
    assert list(rebalance_dates(dates, "M")) == [dates[0], dates[2]]
    assert list(rebalance_dates(dates, "None")) == [dates[0]]


def test_covariance_and_two_asset_optimum():
    values = pd.DataFrame({"A": [.01, -.01, .01, -.01], "B": [.02, .02, -.02, -.02]})
    cov = covariance(values)
    assert np.linalg.eigvalsh(cov).min() > 0
    assert cov.iloc[0, 1] == pytest.approx(0)
    np.testing.assert_allclose(optimise(values, "Minimum variance").weights, [.8, .2], atol=1e-5)
    np.testing.assert_allclose(optimise(values, "Risk parity").weights, [2/3, 1/3], atol=1e-5)


def test_frontier_and_caps(sample):
    classes = pd.Series({"A": "Equity", "B": "Bond"})
    capped = optimise(sample, "Maximum Sharpe", classes=classes, limits={"Equity": .35})
    assert capped.weights.A <= .350001
    points = frontier(sample, points=5, classes=classes, limits={"Equity": .35})
    assert points.Return.is_monotonic_increasing
    assert np.diff(points.Volatility).min(initial=0) >= -1e-6
    with pytest.raises(ValueError, match="Infeasible"):
        optimise(sample, "Minimum variance", classes=classes, limits={"Equity": .2, "Bond": .2})


def test_drawdown_tail_and_coverage():
    returns = pd.Series([-.1, .2, -.25, .2])
    np.testing.assert_allclose(risk.drawdown(returns), [-.1, 0, -.25, -.1])
    tail = risk.tail_risk(pd.Series([-.04, -.03, -.02, .01]), .75)
    assert tail["Historical VaR"] == pytest.approx(.03)
    assert tail["Expected shortfall"] == pytest.approx(.04)
    report = risk.coverage(pd.Series([0] * 100 + [-.1] + [0] * 100), .95, 20)
    assert report["Forecasts"] == 181
    assert report["Exceptions"] == 1
    assert 0 <= report["Kupiec p-value"] <= 1


def test_risk_contribution_and_capm_metrics(sample):
    weights = pd.Series([.4, .6], index=sample.columns)
    cov = covariance(sample)
    result = risk.contributions(weights, cov)
    assert result.Component.sum() == pytest.approx(np.sqrt(weights @ cov @ weights))
    assert result.Share.sum() == pytest.approx(1)
    metrics = risk.performance(sample.A * 2, sample.A, 0)
    assert metrics.Beta == pytest.approx(2)
    assert metrics.Alpha == pytest.approx(0)


def test_black_scholes_benchmark_and_parity():
    call = opt.black_scholes(100, 100, 1, .05, .2)
    put = opt.black_scholes(100, 100, 1, .05, .2, "put")
    assert call.price == pytest.approx(10.4505835722)
    assert put.price == pytest.approx(5.5735260223)
    assert call.price - put.price == pytest.approx(100 - 100 * np.exp(-.05))
    assert opt.implied_vol(put.price, 100, 100, 1, .05, "put") == pytest.approx(.2)
    with pytest.raises(ValueError):
        opt.implied_vol(101, 100, 100, 1, .05)


@pytest.mark.parametrize("kind", ["call", "put"])
def test_greeks_finite_difference(kind):
    args = np.array([100, 105, 1.2, .03, .24])
    model = opt.black_scholes(*args, kind, .01)
    for index, name, sign in [(0, "delta", 1), (2, "theta", -1), (3, "rho", 1), (4, "vega", 1)]:
        step = np.zeros(5)
        step[index] = 1e-4
        high = opt.black_scholes(*(args + step), kind, .01).price
        low = opt.black_scholes(*(args - step), kind, .01).price
        assert getattr(model, name) == pytest.approx(sign * (high - low) / (2e-4), rel=1e-6)
    high = opt.black_scholes(*(args + [1e-3, 0, 0, 0, 0]), kind, .01).delta
    low = opt.black_scholes(*(args - [1e-3, 0, 0, 0, 0]), kind, .01).delta
    assert model.gamma == pytest.approx((high - low) / .002, rel=1e-6)


def test_simulation_seed_and_batch(sample):
    w = pd.Series([.5, .5], index=sample.columns)
    first = simulate(sample, w, 100, 701, 5, batch=50)
    second = simulate(sample, w, 100, 701, 5, batch=100)
    np.testing.assert_allclose(first.terminal, second.terminal)
    assert len(first.terminal) == 701
    np.testing.assert_allclose(first.bands.iloc[0], 100)
    assert 0 <= first.loss_probability <= 1
    assert (np.diff(first.bands, axis=1) >= 0).all()


def test_backtest_has_execution_lag(sample):
    one = backtest(sample, 25, 21, cost_bps=0)
    changed = sample.copy()
    changed.iloc[25] += [.25, -.23]  # Time t-1: excluded from first training window.
    two = backtest(changed, 25, 21, cost_bps=0)
    for method in one:
        assert one[method].history.index[0] == sample.index[26]
        pd.testing.assert_frame_equal(one[method].history.iloc[:21], two[method].history.iloc[:21])


def test_stress_missing_and_hypothetical():
    weights = pd.Series({"SPY": .5, "TLT": .5})
    prices = pd.DataFrame({"SPY": [100, 80], "TLT": [100, np.nan]},
                          index=pd.to_datetime(["2020-02-19", "2020-03-23"]))
    table = stress.historical(prices, weights, "2020-02-19", "2020-03-23")
    assert table.iloc[0]["Portfolio loss contribution"] == pytest.approx(.1)
    assert np.isnan(stress.total_loss(table))
    assert stress.total_loss(stress.hypothetical(universe(), weights)) == pytest.approx(.18)


def test_parse_and_regress(sample):
    blob = io.BytesIO()
    with ZipFile(blob, "w") as archive:
        archive.writestr("factors.csv", "Daily data\n20240101,1.00,2.00,3.00,0.01\n20240102,0.00,-99.99,0,0\n")
    parsed = factors.parse_french(blob.getvalue())
    assert parsed.iloc[0]["RF"] == .0001
    assert np.isnan(parsed.iloc[1]["SMB"])
    frame = factors.synthetic_factors(sample.A)
    response = frame.RF + 2 * frame["Mkt-RF"] + .5 * frame.SMB - .25 * frame.HML + .001
    coefficients, stats = factors.regress(response, frame, "Fama-French 3")
    np.testing.assert_allclose(coefficients.Coefficient, [.001, 2, .5, -.25])
    assert stats["R-squared"] == pytest.approx(1)
