# ATLAS — Global Multi-Asset Portfolio & Quantitative Risk Engine

ATLAS is a Python research project for constructing USD portfolios, comparing allocation methods, measuring tail risk and validating investment workflows. Its 11-page Streamlit interface supports both sourced historical research and deterministic offline demonstrations.

[Release and deployment](docs/release.md) · [Quantitative audit](docs/phase-2-audit.md) · [Architecture](docs/architecture.md) · [Methodology](docs/methodology.md)

## Verified project statistics

| Check | Result |
|---|---|
| Public demo | 11 pages and a ten-sheet Excel export. The app generates 156,480 synthetic observations in memory without credentials, market downloads or an existing database. |
| Universe | 58 instruments across six asset classes plus two conversion FX series. |
| Private market audit | 268,850 instrument observations and 9,816 conversion FX observations from Yahoo Finance. Coverage spans 2008-01-01 to 2026-12-03 across series. Market data stays in the local research cache. |
| Historical stress | Seven named windows with exact-endpoint coverage and instrument-level exclusions. |
| Walk-forward evaluation | Four strategies and two gross benchmarks across 4,507 out-of-sample NYSE sessions in the audited market run. |
| Monte Carlo audit | 50,000 paths per model across 252 sessions, with sampling intervals and covariance diagnostics. |
| Tests and reconciliation | 51 tests passed in a clean Python 3.12 environment. See the [release validation](docs/release.md#validation) and [native Excel reconciliation](docs/phase-2-audit.md#workbook-reconciliation). |

## Architecture

```mermaid
flowchart LR
    Generator[Seeded synthetic generator] --> Memory[(In-memory demo)]
    Market[Market sources] --> Store[(Private SQLite)]
    Store --> FX[USD valuation and session audit]
    Memory --> Models[Portfolio and risk models]
    FX --> Models
    Models --> Public[Public Streamlit demo]
    Models --> Local[Local research dashboard]
    Models --> Excel[Excel reports]
```

The public entry point reads only synthetic observations. The [detailed architecture](docs/architecture.md) describes the source and valuation paths for local research.

## Run locally

From the repository root with Python 3.12 on Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . -c constraints.txt
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py --server.address 127.0.0.1
```

On macOS or Linux, use `python3.12 -m venv .venv` and replace `.\.venv\Scripts\python.exe` with `.venv/bin/python`. [requirements.txt](requirements.txt) pins direct dependencies. [constraints.txt](constraints.txt) records the audited environment and is also used in CI.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/atlas_cli.py report --output reports/atlas-demo.xlsx
```

## Market data

Run `python -m streamlit run dashboard/app.py` with the project environment to use the local research dashboard and its market data selector.

```powershell
.\.venv\Scripts\python.exe scripts/atlas_cli.py refresh
.\.venv\Scripts\python.exe scripts/atlas_cli.py refresh --start 2008-01-01 --force
.\.venv\Scripts\python.exe scripts/atlas_cli.py refresh --start 2008-01-01 --symbols SPY AGG GLD VNQ
.\.venv\Scripts\python.exe scripts/atlas_cli.py reference --stooq SPY AGG GLD VNQ
.\.venv\Scripts\python.exe scripts/atlas_cli.py factors
.\.venv\Scripts\python.exe scripts/atlas_cli.py report --mode market --output reports/atlas-market.xlsx
.\.venv\Scripts\python.exe scripts/audit_phase2.py
```

The default refresh targets ten years and excludes the current UTC date. Use the 2008 start for historical stress coverage. Incremental refresh checks adjusted-price overlap for provider restatements. An upstream error preserves prior observations and makes the command exit with a failure status. Historical stress uses exact observed endpoints and displays exclusions.

Switch the dashboard data selector to **MARKET** after loading prices. The demo and market databases are physically separate. FRED spot FX can substitute for a wholly unavailable corresponding Yahoo FX series. Stooq reference closes and the FRED S&P 500 price index remain reference-only. The factor command caches the official daily dataset locally.

## Research workflow

- **Portfolio optimisation** uses shrinkage covariance, long-only constraints, optional asset-class caps, and SLSQP. The models include equal weight, minimum variance, maximum Sharpe, risk parity and a Markowitz efficient frontier.
- **Risk management** covers realised and downside risk, empirical and parametric VaR, expected shortfall, rolling exception coverage and independence tests, Euler contributions, concentration, downside correlation, correlation shocks and market-volume liquidity proxies.
- **Monte Carlo** compares IID correlated Gaussian and Student-t log returns with an aligned daily bootstrap. The engine reports terminal quantiles, loss frequencies, sampling intervals and covariance diagnostics.
- **Backtesting** fits rolling training windows and applies lagged weights to out-of-sample test blocks. The implementation accounts for fees on absolute trade value and drift between rebalances. SPY and a monthly 60/40 SPY/AGG portfolio provide gross comparisons.
- **Historical stress** applies observed USD endpoint shocks to fixed target exposures and uses documented exchange closures where supported. Missing positive-weight holdings suppress the combined result. The seven windows range from the global financial crisis to the 2023 banking turmoil.

The universe includes 58 instruments across six asset classes, plus two FX conversion series. Portfolio Builder applies custom or equal weights, asset-class caps, capital, trading fees and a rebalancing schedule. Optimisation estimates weights and the efficient frontier in sample. Backtesting fits four strategies on rolling training windows and holds each allocation out of sample. Risk Analytics includes drawdown, rolling risk, asset risk contributions, historical and Gaussian VaR, expected shortfall and rolling VaR coverage. Monte Carlo, stress, derivatives and factor pages expose model inputs and coverage.

The Excel export includes holdings, daily return and wealth history, metrics, in-sample allocations, scenario losses, attribution, assumptions, sources and reconciliation formulas. Excel recalculates the formula columns when opened. The remaining calculations are Python snapshot values and update on export.

- [Methodology](docs/methodology.md)
- [Data dictionary](docs/data-dictionary.md)
- [Limitations](docs/limitations.md)
- [Development and validation plan](docs/development.md)
- [Instrument universe](data/universe.csv)
- [Yahoo Finance history API used by the importer](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html)
- [Kenneth French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)

The MIT license covers project code. Market and factor data retain their providers’ terms.

Stooq pilot responses did not match the required CSV schema. The historical results retain survivorship and selection bias and use the latest retrieved data vintage. Inception metadata, snapshot start dates and official listing dates have different meanings. See [limitations](docs/limitations.md) and the [release audit](docs/release.md).

ATLAS is for education and research. It provides no investment advice or assurance of future results. Simulated outcomes depend on the model and historical inputs.

## Dashboard preview

Both screenshots use the synthetic demo.

![Executive overview showing portfolio metrics, wealth and allocation](docs/screenshots/executive-overview.png)

![Risk analytics showing the rolling VaR and expected shortfall monitor](docs/screenshots/risk-analytics.png)
