# Findings — 2026 portfolio reimplementation

All figures are newly calculated from Coin Metrics data, not the 2023 dissertation.

- Market rows: 5,481 (1,827 observations per asset).
- Forecast rows: 1,248; 52 weekly origins; 2 horizons; 4 models; 3 assets.
- SARIMA converged on 151 of 156 fits. Non-converged fits (if any) are retained and flagged.

## Best model by MAPE

| Asset | Horizon | Model | MAPE | MAE skill vs naive |
|---|---:|---|---:|---:|
| BTC | 1d | Naive | 2.83% | +0.00% |
| BTC | 7d | Naive | 5.18% | +0.00% |
| ETH | 1d | Naive | 3.36% | +0.00% |
| ETH | 7d | SARIMA | 7.16% | +0.77% |
| LTC | 1d | SVR | 3.53% | +0.36% |
| LTC | 7d | Naive | 7.07% | +0.00% |

Complex models beat the naive MAE in 3 of 18 asset/horizon/model comparisons.

## Interpretation

A low price error is not evidence of a profitable trading strategy. Compare percentage errors across assets and USD errors within each asset. Directional accuracy is secondary; a flat naive prediction is counted as correct only if actual price does not change.
Weekly origins are chosen in advance; adjacent 7-day target intervals do not overlap. Models use prior observed 2024 data as it becomes available. No significance claim is made from the ranking.
This is a fixed-hyperparameter benchmark with one evaluation year, not a universal model ranking. Price-only inputs omit volume, sentiment and macro variables. PriceUSD is a reference rate, not executable exchange close; log forecasts are exponentiated without bias correction. Source data can be revised.

## Source
Coin Metrics Community Data, CC BY-NC 4.0; see data/README.md.

## Convergence sensitivity

Excluding every model at non-converged SARIMA origins changed the lowest-MAPE winner in 1 of six comparisons. See convergence_sensitivity.csv.
