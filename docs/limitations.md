# Research limitations

- The present-day instrument list introduces survivorship and selection bias. It does not reconstruct investable historical constituents. Inception, provider revisions and outright gaps affect the sample available for each analysis.
- Market research uses the latest retrieved history. It does not reconstruct historical data vintages, vendor-adjustment revisions or factor releases as they appeared to an investor on each trade date.
- Closing marks are asynchronous across regions. A three-weekday carry can suppress measured volatility and defer return recognition. The common return block can shrink substantially when an instrument has sparse observations. Data Quality shows the underlying coverage.
- Fees approximate trading friction. The engine omits bid–ask spreads, changes in liquidity, nonlinear market impact, taxes and implementation constraints beyond target class caps. The historical benchmark is gross of transaction costs.
- Duration inputs are illustrative constants. Stress assumptions omit convexity, credit spread shifts and FX look-through within USD-quoted funds. Historical windows require exact observed USD endpoints.
- Gaussian VaR and simulations can understate jumps, fat tails and crisis dependence. Parameter estimates are backward-looking. Risk parity and maximum Sharpe can yield local optima, and expected returns are particularly sensitive to sampling error.
- Factor regressions in market mode use US factors, including on global portfolios. HAC errors address finite-lag dependence without establishing causality. The simple option model omits volatility smiles and jumps.
- Demo returns and factors are synthetic. The sample dates are labels for reproducibility and do not provide historical scenario evidence.
