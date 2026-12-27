# Cryptocurrency Forecasting & Market Analytics
### A reproducible comparative benchmark inspired by MSc research

**Business question:** Does a more complex forecasting model improve on the last observed price when evaluated on genuinely unseen cryptocurrency prices?

This is a **2026 portfolio reimplementation and extension** of Ayush Jain's University of Southampton MSc dissertation (2022–2023), *Cryptocurrency Price Prediction: A Comparative Analysis of Different Time Series Forecasting Methods*. The original dissertation compared ARIMA/SARIMAX, Prophet and SVR for BTC, ETH and LTC using Yahoo Finance. This project independently implements the comparison with Coin Metrics reference-rate data, a naive benchmark and matched walk-forward predictions. It does **not** reproduce or replace the original dissertation's reported numerical results.

[Power BI report](ForecastComparison.pbit) · [SQL reporting views](report.sql) · [Results](reports/metrics.csv)

## Executive summary

| Metric | Scope |
|---|---|
| Data | 5,481 validated daily observations across BTC, ETH, LTC |
| Period | 2020–2024; first held-out targets in 2024 |
| Evaluation | 52 weekly forecast origins, 1- and 7-day horizons, four models |
| Predictions | 1,248 matched out-of-sample predictions |
| Key finding | Naive persistence had the lowest MAPE in 4 of 6 asset/horizon cases |
| Quality checks | Five analytical tests plus checks on SQL outputs and visual bindings |

**Recommendation for the analytical stakeholder:** use persistence as the mandatory benchmark when evaluating new forecasting methods. SARIMA and SVR produced marginal gains in isolated cases; added complexity was not consistently justified. This is an educational model evaluation, not investment or trading advice.

![Model MAPE comparison](reports/figures/model_comparison.png)

| Asset | Horizon | Lowest-MAPE model | MAPE | MAE skill vs naive |
|---|---:|---|---:|---:|
| BTC | 1 day | Naive | 2.83% | 0.00% |
| BTC | 7 days | Naive | 5.18% | 0.00% |
| ETH | 1 day | Naive | 3.36% | 0.00% |
| ETH | 7 days | SARIMA | 7.16% | +0.77% |
| LTC | 1 day | SVR | 3.53% | +0.36% |
| LTC | 7 days | Naive | 7.07% | 0.00% |

Read [full findings](reports/findings.md) and [all model metrics](reports/metrics.csv). No statistical significance or trading profitability is claimed.

## Market context

![Historical performance, volatility and drawdown](reports/figures/market_risk.png)

## Forecasting results

![Actual vs predicted on matched dates](reports/figures/forecast_comparison.png)

## Running the analysis

Python 3.12 (tested 3.12.16). Run from the repository root. macOS/Linux:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m src.download_data
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 python -m src.forecasting
python -m src.report
python -m pytest -q
python build_report.py --check
```

Windows: use `.venv\Scripts\activate` and set the thread environment variables separately (optional). Internet access is needed for dependencies and source data. The template opens independently of the Python environment. Source data may be revised, so re-run hashes and record any differences. The first run can take several minutes depending on hardware.

## Methodology

1. Validate daily dates, numeric targets, duplicates and missing observations. Do not impute missing prices or smooth the target.
2. At every weekly origin, use only the latest 730 observed days; all forecast target dates are in 2024. Refit as observed outcomes become available. No parameters were selected using held-out performance.
3. Compare at identical origin/target pairs using 1- and 7-day forecasts.
4. Record MAE and RMSE in USD, MAPE in percent, relative MAE skill = 100 × (1 − model MAE / naive MAE). Distinguish percentage errors from accuracy.
5. Check first-window ADF and SARIMA residual statistics. High ADF p-values fail to reject the unit-root null, low Ljung–Box p-values suggest residual autocorrelation, low Jarque–Bera p-values reject normality. Do not infer that failure to reject proves the null.
6. Report SARIMA convergence and a matched-origin sensitivity analysis excluding nonconverged cases from **every** model comparison.

| Model | Implementation |
|---|---|
| Naive | Last available reference price at origin |
| SARIMA | Log-price SARIMAX(1,1,0)(1,0,0,7), fixed orders, weekly seasonality |
| SVR | RBF kernel, fixed C=1, epsilon=0.1; separately fit direct horizon-specific log-return models with lagged returns, rolling volatility and moving-average gaps; scale within each origin's training set |
| Prophet | Log-price linear trend, weekly seasonal component, no yearly/daily terms, fixed changepoint prior 0.05; no prediction clipping |
 
All models are fit anew for each origin; log-price/log-return forecasts are transformed to USD without bias correction. Fixed hyperparameters are intentionally conservative rather than optimised retrospectively.

## Power BI report

Download [ForecastComparison.pbit](ForecastComparison.pbit) using **Download raw file** and open it in Power BI Desktop on Windows. Load the report, then save a local copy as a PBIX. The template includes the query definitions and a snapshot of the SQL results. No database credentials are needed.

1. **Model comparison** ranks methods by MAPE within each asset and horizon. The charts average the selected asset–horizon percentages with equal weights. Start with all six comparisons, then select ETH and seven days to inspect the small SARIMA advantage.
2. **Forecast paths** compares all four methods on 52 common target dates. Select one coin and one horizon. Clearing both slicers restores BTC at one day.
3. **Market risk** compares mean annualised 30-day volatility with the worst drawdown in each month. The running high starts in January 2020 and carries across month boundaries.

The model contains 24 evaluation rows, 312 matched targets with four forecasts per row and 180 asset-month observations. The three tables serve different pages and have separate filters.

[build_report.py](build_report.py) loads the analytical CSVs into SQLite, runs [report.sql](report.sql) and packages the results in Power Query. Desktop refresh reloads this snapshot. To update the report after changing the analysis, install [pbi-tools Core 1.2.0](https://pbi.tools/) and run `python build_report.py` with `pbi-tools.core` on PATH or specify its path with `--compiler`.

`python build_report.py --check` compares the template data with the SQL views and checks the page order, layout bounds and visual field references. These checks run without Power BI Desktop. Rendering and DAX results still need verification in Desktop.

## SQL analysis

The reporting pipeline generates a local SQLite database, `reports/analytics.sqlite`, with unique keys for three analytical tables. [SQL queries](sql/market_analysis.sql) demonstrate window ranking, CTEs, joining baseline comparisons and annual risk aggregation. Example using Python's sqlite3 or the SQLite command-line client:

```bash
sqlite3 reports/analytics.sqlite < sql/market_analysis.sql
```

## Repository structure

```
data/             Source documentation + provenance; downloaded raw data ignored
src/              Download, feature engineering, forecast, evaluation, reporting
report.sql        Power BI reporting views
build_report.py   Template compiler and validation
sql/              Business-oriented analytical SQL
reports/          Run outputs, charts, diagnostics and sensitivity analysis
tests/            Data validity, chronological leakage, metrics and origins
.github/          GitHub Actions test workflow
```

## Limitations and research integrity

- Only three assets, one evaluation year and a fixed model configuration; comparisons are descriptive rather than inferential.
- Five of 156 SARIMA optimisations did not converge. Their outputs are retained and flagged in `convergence.csv`; `convergence_sensitivity.csv` reranks matched origins excluding these cases. The BTC 7-day MAPE winner changes from naive to SVR; other winners are unchanged.
- The model is price-only; it does not establish that trading volume improves prediction. No transaction cost analysis, trading strategy or profitability evaluation is performed.
- The source, date range and validation design differ from the MSc dissertation. Results must be cited as the new portfolio implementation.
- Coin Metrics PriceUSD represents a reference rate rather than a specific exchange's closing trade. No live recommendations.
- The analysis and reports ran locally. GitHub Actions runs the automated tests. There is no public deployment.

## Attribution

Coin Metrics Community Data, [archive repository](https://github.com/coinmetrics/data), [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), accessed 22 December 2026. See [data documentation](data/README.md) and [recorded source manifest](data/source_manifest.json). Dataset terms apply to data-derived report outputs. The dissertation itself, private documents and original full market archives are not included. Public publication and code licensing are subject to owner's approval.
