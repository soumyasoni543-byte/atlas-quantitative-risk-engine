"""Streamlit interface for ATLAS."""
from dataclasses import asdict
import io
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.io as pio
import streamlit as st

from atlas import derivatives, diagnostics, factors, quality as quality_checks, risk, stress
from atlas.data import database, demo_prices, dollar_volume, observations, quote_observations, research_returns, stress_prices, universe, usd_prices
from atlas.portfolio import backtest, covariance, frontier, optimise, rebalance_dates, run_portfolio, validate_weights
from atlas.reporting import write_report
from atlas.simulation import simulate

st.set_page_config(page_title="ATLAS | Portfolio & Risk", layout="wide")
pio.templates["atlas"] = pio.templates["plotly_dark"].to_plotly_json()
pio.templates["atlas"].layout.update(paper_bgcolor="#0b1425", plot_bgcolor="#0b1425",
                                    font_color="#f1f5fa", margin=dict(l=48, r=24, t=44, b=44))
px.defaults.template = "atlas"
px.defaults.color_discrete_sequence = ["#5cc4b5", "#8ea9e8", "#e2ad77", "#ba9cda", "#83b7da", "#d28689"]
PAGES = ["Executive Overview", "Global Markets", "Portfolio Builder", "Optimisation",
         "Risk Analytics", "Monte Carlo", "Stress Testing", "Derivatives",
         "Factor Analysis", "Backtesting", "Data Quality"]
METHODS = ["Equal weight", "Minimum variance", "Maximum Sharpe", "Risk parity", "Markowitz"]


@st.cache_data(show_spinner="Loading price history")
def load(mode: str, version: int) -> pd.DataFrame:
    engine = database(mode)
    try:
        raw = observations(engine)
        if raw.empty and mode == "demo":
            demo_prices(engine, universe())
            raw = observations(engine)
        return raw
    finally:
        engine.dispose()


@st.cache_data(show_spinner="Generating synthetic demo")
def public_demo() -> pd.DataFrame:
    engine = database("demo", memory=True)
    try:
        demo_prices(engine, universe())
        return observations(engine)
    finally:
        engine.dispose()

@st.cache_data(ttl=86_400)
def french() -> pd.DataFrame:
    cached = Path(__file__).resolve().parents[1] / "data" / "french-daily.csv"
    if cached.exists():
        return pd.read_csv(cached, index_col="date", parse_dates=["date"])
    return factors.fetch_french()


@st.cache_data(ttl=300)
def market_quotes() -> pd.DataFrame:
    engine = database("market")
    try:
        return quote_observations(engine)
    finally:
        engine.dispose()


@st.cache_data(show_spinner="Simulating correlated returns", max_entries=4)
def cached_simulation(returns: pd.DataFrame, weights: pd.Series, capital: float,
                      paths: int, horizon: int, seed: int, model: str, degrees: float):
    return simulate(returns, weights, capital, paths, horizon, seed, model=model, degrees=degrees)


def plot(frame, **kwargs):
    figure = px.line(frame, **kwargs)
    figure.update_layout(hovermode="x unified", legend=dict(title_text="", orientation="h", y=1.1))
    st.plotly_chart(figure, use_container_width=True, theme=None)


def derivatives_page() -> None:
    left, right = st.columns(2)
    kind = left.selectbox("Option type", ["call", "put"])
    spot = left.number_input("Spot", 0.01, value=100.)
    strike = left.number_input("Strike", 0.01, value=100.)
    maturity = right.number_input("Years to expiry", .001, 30., 1.)
    rate = right.number_input("Continuously compounded rate (%)", -25., 100., 4.) / 100
    vol = right.number_input("Volatility (%)", .01, 500., 20.) / 100
    option = derivatives.black_scholes(spot, strike, maturity, rate, vol, kind)
    st.dataframe(pd.Series(asdict(option), name="Value"))
    market = st.number_input("Observed option premium", min_value=0., value=float(option.price), format="%.6f")
    try:
        st.metric("Implied volatility", f"{derivatives.implied_vol(market, spot, strike, maturity, rate, kind):.2%}")
    except ValueError as exc:
        st.warning(str(exc))
    plot(derivatives.payoff(strike, market, kind), x="Expiry spot", y=["Payoff", "Net payoff"])
    end = st.slider("Example expiry spot (% of initial spot)", 40, 160, 110)
    spots = pd.Series(np.linspace(spot, spot * end / 100, 13), name="Spot")
    hedge = derivatives.hedge_example(spots, strike, maturity, rate, vol, kind)
    plot(hedge, y="Hedged P&L")
    st.caption("European exercise, constant rate and volatility, zero dividend yield and frictionless trading. Greeks use unit changes. Hedge path is illustrative.")


def app(*, demo_only: bool = False) -> None:
    st.sidebar.title("ATLAS")
    page = st.sidebar.radio("Research desk", PAGES)
    mode = "demo" if demo_only else st.sidebar.selectbox("Data source", ["demo", "market"], format_func=str.upper)
    st.title(page)
    if mode == "demo":
        st.info("SYNTHETIC DEMO · Deterministic simulated prices and factors")
    else:
        st.success("MARKET DATA  |  Yahoo Finance adjusted closes; reference feeds are identified separately.")
    if page == "Derivatives":
        derivatives_page()
        return
    meta = universe()
    if demo_only:
        raw = public_demo()
    else:
        db = Path(__file__).resolve().parents[1] / "data" / f"{mode}.sqlite"
        raw = load(mode, db.stat().st_mtime_ns if db.exists() else 0)
    if raw.empty:
        st.warning("Market cache is empty. Run the refresh command in the README.")
        return
    good = raw.loc[raw.missing.eq(0)]
    if demo_only:
        st.caption("Synthetic weekday observations · 2016–2025 · Generated in memory from a fixed seed")
    elif not good.empty:
        st.caption(f"Latest observation {good.date.max():%Y-%m-%d} · Retrieved through {good.retrieved_at.max()}")
    all_prices = usd_prices(raw, meta)
    available = [symbol for symbol in meta.index if all_prices[symbol].notna().sum() >= 2]
    if page == "Data Quality":
        quality = raw.groupby("symbol").agg(first_grid=("date", "min"), last_grid=("date", "max"),
                                             rows=("date", "size"), missing=("missing", "sum"),
                                             source=("source", "last"), stored_currency=("currency", "last"),
                                             retrieved=("retrieved_at", "max"))
        quality = quality.join(good.groupby("symbol").date.agg(first_valid="min", last_valid="max"))
        st.dataframe(meta.join(quality, how="outer"), use_container_width=True)
        if mode == "market":
            st.subheader("Exchange calendar coverage")
            quotes = market_quotes()
            st.dataframe(quality_checks.trading_sessions(raw, meta, quotes))
            st.caption("NYSE, Tokyo and documented 2026 NSE sessions are audited. Crypto and FX use separate valuation conventions.")
            if not quotes.empty:
                events = quotes.assign(dividend_events=quotes.dividend.gt(0),
                                       split_events=quotes.split.gt(0),
                                       volume_days=quotes.volume.gt(0))
                st.subheader("Corporate actions and volume")
                st.dataframe(events.groupby("symbol")[["dividend_events", "split_events", "volume_days"]].sum())
        st.caption("Missing rows include weekday holidays and provider gaps. USD valuations carry prices and FX up to three weekdays.")
        return
    if not available:
        st.warning("No instruments have enough observations.")
        return
    if page == "Global Markets":
        selected = st.multiselect("Market series", available, available[:4])
        levels = all_prices[selected].dropna(how="all")
        if selected and not levels.empty:
            first = levels.apply(lambda series: series.dropna().iloc[0])
            plot(levels.div(first).mul(100), labels={"value": "USD index", "date": "Date"})
            st.dataframe(meta.loc[selected])
        return

    default = [symbol for symbol in ["SPY", "AGG", "GLD", "VNQ"] if symbol in available]
    symbols = st.sidebar.multiselect("Portfolio instruments", available, default or available[:1])
    benchmark = st.sidebar.selectbox("Benchmark", available, index=available.index("SPY") if "SPY" in available else 0)
    capital = st.sidebar.number_input("Initial capital (USD)", 1., value=100_000., step=1000.)
    cost = st.sidebar.number_input("Transaction cost (bps)", 0., 4999., 10.)
    rf = st.sidebar.number_input("Annual risk-free rate (%)", -99., 100., 2.) / 100
    freq = st.sidebar.selectbox("Rebalancing", ["None", "M", "Q", "Y"], index=1,
                                format_func={"None": "Buy and hold", "M": "Monthly", "Q": "Quarterly", "Y": "Annual"}.get)
    if not symbols:
        st.warning("Select at least one instrument.")
        return
    classes = meta.loc[symbols, "asset_class"]
    with st.sidebar.expander("Allocation constraints"):
        mode_weights = st.radio("Weight input", ["Equal weight", "Custom"])
        limits = {name: st.number_input(f"{name} maximum (%)", 0., 100., 100.) / 100
                  for name in sorted(classes.unique())}
        if mode_weights == "Custom":
            weights = pd.Series({symbol: st.number_input(f"{symbol} weight (%)", 0., 100.,
                                                        100. / len(symbols)) / 100 for symbol in symbols})
        else:
            weights = pd.Series(1 / len(symbols), index=symbols)
    analysis_symbols = list(dict.fromkeys([*symbols, benchmark]))
    base = research_returns(all_prices[analysis_symbols], mode)
    if len(base) < 2:
        st.warning("Selected series have insufficient overlapping returns.")
        return
    window = st.sidebar.date_input("Research window", (base.index.min().date(), base.index.max().date()),
                                       min_value=base.index.min().date(), max_value=base.index.max().date())
    if len(window) != 2:
        st.info("Select an end date to complete the research window.")
        return
    start, end = window
    base = base.loc[str(start):str(end)]
    returns = base[symbols]
    bench = base[benchmark]
    if len(returns) < 2:
        st.warning("Choose a longer research window.")
        return
    st.caption(f"Analysis · {len(returns):,} aligned returns · {returns.index[0]:%Y-%m-%d} to {returns.index[-1]:%Y-%m-%d}")
    if page == "Optimisation":
        st.caption("In-sample estimates · 15% covariance shrinkage to the sample diagonal")
        method = st.selectbox("Objective", METHODS)
        target = st.number_input("Annual arithmetic target (%)", value=8.) / 100 if method == "Markowitz" else None
        fit = optimise(returns, method, rf, classes, limits, target)
        st.success(f"Solver status · {fit.status}")
        st.dataframe(fit.weights)
        st.metric("Estimated annual volatility", f"{fit.annual_volatility:.2%}")
        plot(frontier(returns, risk_free=rf, classes=classes, limits=limits), x="Volatility", y="Return")
        return
    validate_weights(weights, classes, limits)
    portfolio = run_portfolio(returns, dict.fromkeys(rebalance_dates(returns.index, freq), weights), capital, cost)
    realised = portfolio.history.Return
    metrics = risk.performance(realised, bench, rf)

    if page == "Executive Overview":
        panels = st.columns(4)
        panels[0].metric("Ending wealth", f"${portfolio.history.Wealth.iloc[-1]:,.0f}")
        panels[1].metric("Annualised return", f"{metrics['Annualised return']:.2%}")
        panels[2].metric("Annualised volatility", f"{metrics['Annualised volatility']:.2%}")
        panels[3].metric("Maximum drawdown", f"{metrics['Maximum drawdown']:.2%}")
        performance_panel, allocation_panel = st.columns([3, 2])
        with performance_panel:
            plot(pd.DataFrame({"Portfolio": portfolio.history.Wealth, benchmark: capital * (1 + bench).cumprod()}),
                 labels={"value": "Portfolio value (USD)", "date": "Date"})
        with allocation_panel:
            allocation = px.pie(values=weights.values, names=weights.index, hole=.65, title="Target allocation",
                                color_discrete_sequence=px.defaults.color_discrete_sequence)
            allocation.update_layout(legend=dict(orientation="h"), height=420)
            st.plotly_chart(allocation, theme=None)
        if st.button("Prepare Excel report"):
            buffer = io.BytesIO()
            report_prices = stress_prices(raw, meta.loc[symbols]) if mode == "market" else all_prices[symbols]
            write_report(buffer, mode, portfolio, returns, report_prices, weights, meta, raw,
                         capital, cost, freq, rf, bench, limits)
            st.download_button("Download prepared workbook", buffer.getvalue(), f"atlas-{mode}.xlsx")
    elif page == "Portfolio Builder":
        st.dataframe(pd.DataFrame({"Target": weights, "Ending weight": portfolio.end_weights}))
        st.dataframe(portfolio.history.tail(20))
        st.plotly_chart(px.bar(portfolio.contributions.sum().rename("Contribution").to_frame(),
                              y="Contribution"))
        st.caption("Contribution bars sum daily return contributions before compounding.")
    elif page == "Risk Analytics":
        left, middle, right = st.columns(3)
        left.metric("Annualised volatility", f"{metrics['Annualised volatility']:.2%}")
        middle.metric("Maximum drawdown", f"{metrics['Maximum drawdown']:.2%}")
        right.metric("95% historical VaR", f"{risk.tail_risk(realised, .95)['Historical VaR']:.2%}")
        confidence = st.selectbox("VaR monitoring confidence", [.95, .99], format_func=lambda cl: f"{cl:.0%}")
        monitor = risk.var_monitor(realised, confidence)
        if not monitor.empty:
            plot(monitor[["Loss", "VaR", "Expected shortfall"]])
            with st.expander("Recent VaR exceptions"):
                st.dataframe(monitor.loc[monitor.Exception].tail(20))
        st.caption("Losses are signed negative returns. Rolling VaR and ES use prior observations. Sparse transition tables suppress the independence p-value.")
        with st.expander("Performance, tail risk and coverage statistics"):
            st.dataframe(metrics)
            st.dataframe(pd.DataFrame({f"{cl:.0%}": risk.tail_risk(realised, cl) for cl in [.95, .99]}))
            st.dataframe(pd.DataFrame({f"{cl:.0%}": risk.coverage(realised, cl) for cl in [.95, .99]}))
        plot(risk.drawdown(realised).rename("Drawdown").to_frame())
        st.plotly_chart(px.imshow(returns.corr(), zmin=-1, zmax=1, color_continuous_scale="RdBu_r",
                                   title="Asset correlation"))
        annual_cov = covariance(returns) * 252
        st.plotly_chart(px.bar(risk.contributions(weights, annual_cov), y="Component"))
        st.subheader("Concentration and dependence")
        st.dataframe(diagnostics.concentration(weights, annual_cov).rename("Value"))
        severity = st.slider("Correlation convergence toward +1 (%)", 0, 100, 75) / 100
        st.dataframe(diagnostics.correlation_stress(weights, annual_cov, severity).rename("Value"))
        downside, count = diagnostics.downside_correlation(returns, bench)
        if count >= 3:
            st.plotly_chart(px.imshow(downside, zmin=-1, zmax=1, color_continuous_scale="RdBu_r",
                                       title=f"Correlation on {count:,} negative benchmark days"), key="downside")
        if mode == "market":
            st.subheader("Trading liquidity proxy")
            participation = st.slider("Share of daily volume (%)", 1, 50, 10) / 100
            quotes = dollar_volume(market_quotes(), raw, meta)
            quotes = quotes.loc[quotes.date.le(returns.index[-1])]
            st.dataframe(diagnostics.liquidity_proxy(quotes, weights, capital, participation))
            st.caption("Uses up to 20 quoted observations and requires at least five positive volume prints. Volume proxies omit spreads, market impact and off-exchange depth.")
        window = st.slider("Rolling observations", 2, 252, 63)
        plot(risk.rolling(realised, bench, window, rf))
        comparison = st.selectbox("Rolling correlation peer", list(returns.columns))
        plot(returns[comparison].rolling(window).corr(bench).rename("Correlation with benchmark").to_frame())
    elif page == "Monte Carlo":
        paths = st.number_input("Paths", 100, 100_000, 50_000, step=100)
        horizon = st.number_input("Trading days", 1, 504, 252)
        seed = st.number_input("Seed", 0, 2**32 - 1, 42)
        model = st.selectbox("Return model", ["Gaussian", "Student-t", "Bootstrap"])
        degrees = st.number_input("Student-t degrees of freedom", 2.1, 100., 5.) if model == "Student-t" else 5.
        st.caption("IID daily scenarios with constant target weights and no trading fees. Bootstrap resamples entire historical return rows. Path intervals reflect sampling error only.")
        if st.button("Run simulation"):
            result = cached_simulation(returns, weights, capital, paths, horizon, seed, model, degrees)
            st.metric("Probability of terminal loss", f"{result.loss_probability:.2%}")
            st.caption(f"First-step log covariance relative error {result.log_covariance_relative_error:.2%}")
            st.dataframe(result.convergence)
            plot(result.bands)
            st.plotly_chart(px.histogram(x=result.terminal, nbins=60, labels={"x": "Terminal wealth (USD)"}))
    elif page == "Stress Testing":
        scenario = st.selectbox("Scenario", ["Hypothetical", *stress.WINDOWS] if mode == "market" else ["Hypothetical"])
        if scenario == "Hypothetical":
            equity = st.slider("Equities and REITs (%)", -90, 90, -20) / 100
            fx = st.slider("Non-USD quotes and currency sleeve (%)", -90, 90, -10) / 100
            rates = st.slider("Parallel rate shift (bps)", -400, 400, 100)
            commodity = st.slider("Commodity sleeve (%)", -90, 90, -15) / 100
            table = stress.hypothetical(meta, weights, equity, fx, rates, commodity)
        else:
            observed = stress_prices(raw, meta.loc[symbols])
            first, last = stress.WINDOWS[scenario]
            table = stress.historical(observed, weights, first, last)
            excluded = ", ".join(table.index[~table.Covered]) or "None"
            st.caption(f"{first} to {last} | {table.Covered.sum()}/{len(table)} covered | Excluded: {excluded}")
        loss = stress.total_loss(table)
        st.metric("Portfolio loss", f"{loss:.2%} · USD {loss * capital:,.0f}" if np.isfinite(loss) else "Incomplete coverage")
        st.dataframe(table.assign(**{"USD loss contribution": table["Portfolio loss contribution"] * capital}))
        st.plotly_chart(px.bar(table, y="Portfolio loss contribution"))
    elif page == "Factor Analysis":
        model = st.selectbox("Regression", ["CAPM", "Fama-French 3"])
        if mode == "demo":
            dataset = factors.synthetic_factors(bench)
            st.caption("Synthetic factor illustration using the selected demo benchmark.")
        else:
            st.caption("Source: Kenneth French Data Library · US daily factors")
            dataset = french()
            if "retrieved_at" in dataset:
                st.caption(f"Factor snapshot retrieved {dataset.retrieved_at.iloc[-1]}")
        coefficients, summary = factors.regress(realised, dataset, model)
        st.dataframe(coefficients)
        st.dataframe(pd.Series(summary, name="Value"))
    elif page == "Backtesting":
        training = st.number_input("Training observations", 2, 1500, 252)
        testing = st.number_input("Test / rebalance observations", 1, 252, 21)
        st.caption("Out-of-sample window · signals through t−2 · held between trade dates")
        if st.button("Run walk-forward"):
            results = backtest(returns, training, testing, capital, cost, rf)
            wealth = pd.DataFrame({method: value.history.Wealth for method, value in results.items()})
            wealth[benchmark] = capital * (1 + bench.reindex(wealth.index)).cumprod()
            summary = {method: risk.performance(value.history.Return, bench, rf).to_dict() |
                       {"Absolute traded value / opening wealth (sum)": value.history.Turnover.sum(),
                        "Transaction costs (USD)": value.history.Cost.sum()}
                       for method, value in results.items()}
            aligned = bench.reindex(wealth.index)
            summary[benchmark] = risk.performance(aligned, aligned, rf).to_dict()
            if {"SPY", "AGG"}.issubset(returns.columns):
                balanced_weights = pd.Series({"SPY": .6, "AGG": .4})
                balanced_returns = returns.loc[wealth.index, balanced_weights.index]
                balanced = run_portfolio(balanced_returns,
                    dict.fromkeys(rebalance_dates(wealth.index, "M"), balanced_weights), capital, 0)
                wealth["60/40 gross"] = balanced.history.Wealth
                summary["60/40 gross"] = risk.performance(balanced.history.Return, aligned, rf).to_dict()
            plot(wealth)
            st.dataframe(pd.DataFrame(summary))
            st.caption("Benchmark is a gross buy-and-hold comparison over the identical test dates. Strategy turnover includes both trade legs and opening purchases.")


def run(*, demo_only: bool = False) -> None:
    try:
        app(demo_only=demo_only)
    except (ValueError, KeyError, ArithmeticError, OSError) as error:
        st.error(str(error))


if __name__ == "__main__":
    run()
