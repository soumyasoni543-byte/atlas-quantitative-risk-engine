# Phase 2 audit

Audit run on 4 December 2026 using the local Python 3.12 environment. Market data below reflects the retrieved snapshot. The project excludes the databases, factor cache and workbooks from version control.

## Sources and coverage

| Source | Series | Valid observations | Coverage |
|---|---:|---:|---|
| Yahoo Finance via yfinance | 58 instruments plus 2 conversion FX pairs | 278,666 | 2008-01-01 to 2026-12-03 across series |
| FRED INR, JPY and S&P 500 index references | 3 | 11,969 | FX from 2008-01-02 to 2026-11-23. Index from 2016-12-05 to 2026-12-02. |
| Kenneth French US daily factors | 1 four-column dataset | 26,338 daily rows | 1926-07-01 to 2026-09-30 |
| Stooq | 0 usable reference series | 0 | Four pilot requests returned a payload without the required CSV columns. |
| Synthetic demo | 58 instruments plus 2 FX pairs | 156,480 | 2016-01-04 to 2025-12-31 |

The universe contains 29 equity, 10 fixed income, six commodity, six currency, four real estate and three crypto instruments. The Yahoo count includes 268,850 instrument observations and 9,816 conversion FX observations. The quote sidecar has 278,788 raw records, including records without a valid adjusted close. The market cache also holds 10,146 missing-grid or reference rows excluded from the valid count. Individual inception dates vary.

Windows DNS returned records for both Yahoo hosts. The prior sandboxed yfinance calls failed at DNS resolution. An approved network run downloaded all Yahoo series and a second run retrieved the corporate-action sidecar. This comparison points to execution-environment network restrictions for the observed failure. [Yahoo history parameters](https://ranaroussi.github.io/yfinance/reference/yfinance.price_history.html) · [Kenneth French data library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html)

The 50 US-listed series matched 234,845 expected NYSE sessions. The release audit classified Toyota’s 23 off-calendar rows as zero-volume repeated-close placeholders and found three missing sessions. The 2026 NSE audit identified two missing special sessions per symbol. [Calendar audit details](release.md#calendar-and-market-data-verification)

The action check found 3,943 comparable dividend events, zero residuals above five basis points and 24 comparable split events with zero extreme split gross-return flags. These are reconciliation and outlier checks using the vendor’s records.

## Historical stress coverage

The table uses all 58 configured instruments and exact observed USD endpoints. Missing FX at either date makes the corresponding local instrument unavailable. The total portfolio loss is blank if any positive-weight asset lacks coverage.

| Scenario | Window | Covered | Excluded |
|---|---|---:|---|
| Global financial crisis | 2008-09-12 to 2009-03-09 | 52/58 | INDA, BNDX, VNQI, BTC-USD, ETH-USD, SOL-USD |
| European sovereign debt crisis | 2011-07-22 to 2011-10-03 | 53/58 | INDA, BNDX, BTC-USD, ETH-USD, SOL-USD |
| China market sell-off | 2015-06-12 to 2015-08-25 | 56/58 | ETH-USD, SOL-USD |
| 2018 market correction | 2018-10-03 to 2018-12-24 | 56/58 | 7203.T, SOL-USD |
| COVID-19 crash | 2020-02-19 to 2020-03-23 | 57/58 | SOL-USD |
| 2022 rate shock | 2022-01-03 to 2022-12-30 | 57/58 | 7203.T |
| 2023 banking turmoil | 2023-03-08 to 2023-03-24 | 58/58 | None |

## Numerical validation

The complete suite finished with **50 passed and zero failed**. Streamlit AppTest exercised all 11 demo pages and the report, simulation and walk-forward actions. Separate real-data smoke tests covered Executive Overview, Data Quality, Risk Analytics, Stress Testing and Factor Analysis, including selecting the global financial crisis window. The local server health endpoint returned `ok`.

Independent fixtures cover arithmetic and geometric return, annualised sample volatility, Sharpe, Sortino, drawdown, CAPM intercept and slope, empirical VaR and fractional expected shortfall, normal VaR and Monte Carlo quantile error, shrinkage and Euler marginal risk. Closed-form diagonal-covariance solutions verify minimum variance, tangency, risk parity and the efficient frontier. The options tests check reference call and put values, parity, implied-volatility recovery and finite-difference Greeks. The FX fixture yields $103 from $100 when the foreign asset rises 10% in local terms and its currency falls by the offsetting amount against USD, while the 60%-weighted USD asset gains 5%.

The walk-forward tests perturb the observation immediately before execution and verify that first-window results stay unchanged. The accounting fixture independently checks opening cash fees, buy-and-hold drift and terminal holdings. Recent additions test Christoffersen transition counts and likelihood, the rolling VaR forecast rank, expected shortfall, concentration, correlation stress, model covariance and NYSE holiday compounding.

## Market walk-forward comparison

SPY, AGG, GLD and VNQ. The test period runs from 5 January 2009 to 3 December 2026 across 4,507 NYSE sessions. The engine uses 252 training observations, 21-session test blocks, a one-observation execution lag, 10 bps on absolute trade value and $100,000 starting capital. Gross benchmarks have zero charged fees. Turnover below is the sum of traded dollars divided by corresponding opening wealth, expressed as a multiple. These are historical simulations using a current instrument selection.

| Strategy | CAGR | Volatility | Sharpe | Max drawdown | Turnover | Fees USD |
|---|---:|---:|---:|---:|---:|---:|
| Equal weight | 9.35% | 11.33% | 0.671 | −21.63% | 6.38× | 1,419.19 |
| Minimum variance | 3.67% | 4.71% | 0.368 | −19.11% | 6.26× | 900.72 |
| Maximum Sharpe | 8.13% | 10.91% | 0.589 | −29.86% | 76.63× | 15,150.14 |
| Risk parity | 7.49% | 8.18% | 0.682 | −18.71% | 16.02× | 2,770.02 |
| SPY gross | 14.31% | 17.77% | 0.730 | −33.72% | — | — |
| 60/40 SPY/AGG gross, monthly | 9.69% | 10.76% | 0.730 | −21.63% | — | — |

## Monte Carlo convergence

Each model used 50,000 paths across 252 days, seed 42, equal weights in SPY, AGG, GLD and VNQ, and no trading fees. Covariance error is the first-step simulated log-return covariance’s relative Frobenius error against the model target.

| Model | Loss probability at 5k / 25k / 50k | 95% Wilson interval at 50k | Wealth fifth percentile at 50k | 95% percentile interval | Covariance error |
|---|---|---|---:|---|---:|
| Gaussian | 25.46% / 26.22% / 26.01% | 25.62%–26.39% | $88,201 | $88,000–$88,345 | 0.62% |
| Student-t, 5 df | 25.34% / 25.70% / 25.82% | 25.44%–26.21% | $88,268 | $88,055–$88,460 | 1.26% |
| Historical bootstrap | 27.88% / 27.01% / 26.55% | 26.16%–26.94% | $87,562 | $87,347–$87,774 | 1.14% |

These intervals measure random-path uncertainty within each fitted model. They do not measure uncertainty about future returns.

## Workbook reconciliation

The Python audit reopened both ten-sheet exports, checked sheet headers, wealth formula references and formats, then independently recomputed the wealth and attribution rows from saved values. The demo reconciled 2,607 rows within $1.72×10⁻⁹ for wealth and 4.25×10⁻¹⁶ for attribution. The market export reconciled 4,760 rows within $8.15×10⁻⁹ for wealth and 4.34×10⁻¹⁶ for attribution.

Installed Excel 16.0 then ran a full native recalculation on both workbooks in read-only mode. The same 2,607 demo and 4,760 market reconciliation rows passed the $0.000001 wealth and 10⁻¹⁰ attribution tolerances. The report exports retain their original formula definitions.

## Reproduction

Run `scripts/audit_phase2.py` after refreshing prices and exporting both workbooks. Use `scripts/check_excel.ps1` only where Windows Excel automation is available and local PowerShell policy permits it. Source separation, sample limitations, and model conventions are recorded in the methodology and data dictionary.
