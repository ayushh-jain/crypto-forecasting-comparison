# Data source and provenance

Source: [Coin Metrics Community Data archives](https://github.com/coinmetrics/data).
The provider publishes these archives under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Attribute Coin Metrics when using the data or derived outputs and comply with its data terms. Do not reuse generated data commercially without appropriate permission. Code licensing is separate and is not established by the data licence.

This educational research portfolio uses the USD daily reference-rate field **PriceUSD** (not exchange OHLC close) for BTC, ETH and LTC. The original MSc dissertation used Yahoo Finance OHLC data and is separate.

Period: 1 January 2020 through 31 December 2024 inclusive, 1,827 observations per asset. All expected dates are present; no forward/backward filling or interpolating. Data can be refreshed by running `python -m src.download_data`. No API credentials are required.

The original provider CSVs are not redistributed. The downloader records original and filtered SHA256 hashes, source URLs, first/last dates, row counts and retrieval timestamps in `data/raw/manifest.json`. The delivered `source_manifest.json` preserves this run's provenance. Provider revisions may change future hashes or results; the supplied generated report CSVs contain derived values and reference prices so the dashboard can be reviewed offline. They are subject to applicable data terms.

| Field | Definition |
| --- | --- |
| date | Reference-rate observation date (UTC) |
| asset | BTC, ETH, LTC |
| price_usd | Positive USD reference rate |
| daily_return | One-day simple percentage change as fraction |
| index_100 | Price divided by 2020-01-01 price × 100 |
| volatility_30d_annualised_pct | 30-day sample standard deviation of daily returns × sqrt(365) × 100 |
| drawdown_pct | Percentage below running historical peak |
| origin | Last day used for forecast model inputs and fit |
| target_date | Origin plus forecast horizon |
| horizon_days | 1 or 7, calendar days |
| actual | Observed USD reference-rate price on target date |
| forecast | Price predicted as of origin |
| last_price | Actual price available at origin |
