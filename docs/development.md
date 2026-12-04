# Development and validation plan

1. Inspect the workspace and provision Python 3.12 in an isolated environment.
2. Build the configurable universe, price database, data refresh, deterministic demo and USD transformation. Exercise missing rows, upserts and FX fixtures.
3. Implement portfolio accounting, allocation, risk, simulation, derivatives, stress, factors and walk-forward tests. Verify hand-calculated and analytical examples.
4. Add workbook export and reconcile the saved daily rows and formula references against the Python portfolio.
5. Connect the eleven dashboard pages, exercise offline workflows and validate the local Streamlit health endpoint.
6. Document assumptions, known coverage limits and setup, then run the complete test suite.
