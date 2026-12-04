# Architecture

```mermaid
flowchart LR
    Yahoo["Yahoo Finance prices and corporate actions"] --> Market[("Market SQLite")]
    FRED["FRED FX and index references"] --> Market
    Stooq["Stooq reference closes"] --> Market
    French["Kenneth French daily factors"] --> Factors["Local factor cache"]
    Generator["Seeded price generator"] --> Demo[("Demo SQLite")]
    Market --> Valuation["USD conversion and market session clock"]
    Demo --> ValuationDemo["Synthetic weekday valuation"]
    Valuation --> Models["Portfolio, allocation, risk and scenarios"]
    ValuationDemo --> Models
    Factors --> Regression["Market factor regression"]
    Models --> Dashboard["Streamlit research pages"]
    Regression --> Dashboard
    Models --> Excel["Excel snapshots and checks"]
    Market --> Quality["Corporate-action and calendar diagnostics"]
    Quality --> Dashboard
```
