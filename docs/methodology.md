# Methodology

[Phase 2 changes to market calendars, providers, simulations and risk diagnostics](phase-2-methodology.md)

## Market observations and USD valuation

ATLAS requests adjusted daily closes from Yahoo Finance through yfinance. Adjusted history reflects vendor corporate-action treatment. A fixed weekday valuation grid carries a quote up to three missing weekdays. Holidays and provider gaps share a flag because the importer has no exchange calendar. Crypto and direct FX series are treated as funded spot exposures on the weekday valuation grid. Crypto weekend performance enters the next weekday mark. Benchmark and portfolio returns use the longest contiguous common return sample, with the latest block prevailing on a tie. USD instruments are used directly. Local quotes divided by local currency units per USD (`USDINR=X`, `USDJPY=X`) produce USD values. The currency used is the quote currency rather than the underlying issuer exposure. Adjusted ETFs denominated in dollars are converted only by their upstream pricing.

## Accounting and optimisation

Targets are fully invested and long-only. Limits apply to target weights by asset class. Holdings drift between trade dates. Rebalancing trades before the dated close-to-close return, and fees are proportional to the sum of absolute dollars bought and sold, including opening purchases. Portfolio wealth after fees and the asset return is self-financing. The benchmark compounds aligned daily returns gross of fees. Attribution shows daily arithmetic return contributions including a cost line.

The covariance estimator shrinks sample covariance 15% toward its diagonal and adds a scale-relative ridge. Annual arithmetic mean and variance scale by 252. Linear programming checks bounds, class caps and the optional target return before SLSQP. Minimum variance minimizes variance. Markowitz minimizes variance for a specified expected return. The efficient frontier runs from minimum variance to feasible maximum return. Maximum Sharpe and constrained risk parity use multiple starts. Risk parity minimizes squared deviations of component risk shares from 1/N. Caps can prevent exact parity. Solver output includes termination status and allocation validations. Panel estimates are in sample. Walk-forward estimates use data through t−2 and execute at the t−1 close for return t.

## Performance and tail risk

The annualised return is geometric using 252 observations. Volatility and tracking error use daily sample standard deviation times √252. The annual effective risk-free input converts to a daily effective equivalent. Sharpe uses annual arithmetic mean excess return over volatility. Sortino uses root mean squared downside excess returns including zero contributions on upside days. Treynor divides annual arithmetic excess return by beta. Alpha is 252 times the daily excess-return intercept. Beta is covariance with benchmark divided by benchmark variance. Information ratio divides annual arithmetic active return by tracking error. Calmar divides geometric annual return by maximum drawdown magnitude. Drawdown measures wealth loss from its running peak, including opening capital.

Loss equals negative return. Historical VaR uses the inverse empirical CDF. Parametric VaR assumes Gaussian daily losses, and Monte Carlo VaR samples that fitted distribution. Expected shortfall is the mean of the worst tail mass, weighting its fractional boundary observation. The default confidence levels are 95% and 99%. Coverage uses prior observations only with a 252-observation rolling window and the higher sample quantile. A strict breach counts as an exception. Kupiec's likelihood-ratio p-value is shown when the expected number of exceptions is at least five. Marginal volatility is Σw divided by portfolio volatility. Component volatility multiplies each marginal result by its weight and sums to portfolio volatility.

## Scenarios

Monte Carlo estimates drift and shrunk covariance from daily log returns. A Cholesky factor introduces correlation. Each path uses constant target weights rebalanced daily with no fees. The dashboard defaults to 50,000 paths and displays empirical 1%, 5%, median, 95% and 99% bands. Batches limit asset-level allocation and retain the portfolio wealth grid for exact quantiles. Terminal loss compares final to initial capital.

Historical stress compares exact USD endpoints and holds initial exposures static. An unavailable endpoint for any positive-weight instrument makes the portfolio loss unavailable. The three scenario windows are 12 September 2008 to 9 March 2009, 19 February to 23 March 2020 and 3 January to 30 December 2022. Hypothetical equities and REITs receive the equity shock. Fixed income receives the first-order duration shock `−duration × shift`. Commodity funds receive the commodity shock. Foreign quotes and the currency trading sleeve receive the FX shock. Combined local and FX shocks compound. Unassigned exposures are held flat.

## Derivatives and factors

Black–Scholes–Merton uses European exercise, continuous discounting and optional continuous dividends. Vega and rho are per unit input change, theta is per year of calendar time and gamma is per squared spot unit. Implied volatility uses a bracketed root inside European no-arbitrage bounds. The short-option hedge uses discrete rebalancing, financed cash and terminal settlement.

CAPM and Fama–French regress daily portfolio excess returns against aligned daily factors. The French library quotes percentage points, converted to decimals before regression. OLS uses five-lag HAC standard errors. Demo CAPM uses the selected synthetic benchmark as market proxy, and demo size and value factors are seeded random series. [French daily factor specifications](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library/f-f_factors.html)
