# Data dictionary

| Store / field | Type | Definition |
|---|---|---|
| Universe `symbol` | text | Unique vendor instrument symbol |
| Universe `name` | text | Human-readable instrument exposure |
| Universe `asset_class` | text | Allocation, stress and reporting category |
| Universe `currency` | ISO text | Trading quote currency |
| Universe `duration` | number | Approximate modified duration in years for rate shocks |
| Prices `symbol, date` | text pair | Primary key, with ISO market-local session date |
| Prices `price` | nullable REAL | Adjusted close in quote currency, or local currency units per USD for conversion series |
| Prices `currency` | text | Quote currency or local currency leg of the FX rate |
| Prices `source` | text | Provider label or synthetic provenance |
| Prices `retrieved_at` | text | UTC ISO timestamp of write |
| Prices `missing` | integer | 1 for invalid or missing observation and 0 otherwise |
| Prices `FRED:` or `STOOQ:` symbol prefix | text | Reference data namespace. FRED FX series may be used as whole-series fallbacks. |
| Market quotes `symbol, date` | text pair | Foreign or local instrument and vendor session date |
| Market quotes `close, volume` | nullable REAL | Vendor non-dividend-adjusted close and reported traded units |
| Market quotes `dividend, split` | nullable REAL | Vendor cash distribution in quote currency and new-to-old share ratio |
| Market quotes `source` | text | Provenance of the quote and corporate-action fields |
| Portfolio `Return` | decimal | Net daily return |
| Portfolio `Wealth` | USD | Ending net portfolio value |
| Portfolio `Cost` | USD | Trade fees on that date |
| Portfolio `Turnover` | decimal | Absolute traded dollars divided by opening wealth |
| Factors `Mkt-RF, SMB, HML, RF` | decimal | Daily market excess, size, value and risk-free returns |
| Factor cache `source, retrieved_at` | text | Dataset URL and UTC cache retrieval timestamp |

Tables are created on first open. Prices are upserted by symbol and date. Missing rows cannot replace an existing valid observation. Observations are preserved as sourced, while stale carries and currency conversion are valuation-layer transformations.
