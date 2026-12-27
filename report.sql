-- The forecast rows share a common target and origin across models.
CREATE VIEW Comparison AS
SELECT asset AS Asset, horizon_days AS Horizon, model AS Method,
       n AS Cases, mae_usd AS AbsError, rmse_usd AS RootError,
       mape_pct/100.0 AS RelativeError, mae_skill_pct/100.0 AS Improvement,
       DENSE_RANK() OVER(PARTITION BY asset,horizon_days ORDER BY mape_pct) AS Position
FROM model_metrics ORDER BY asset,horizon_days,Position;

CREATE VIEW Forecasts AS
SELECT asset AS Coin, horizon_days AS Days, target_date AS Target,
       MAX(actual) AS Observed,
       MAX(CASE WHEN model='Naive' THEN forecast END) AS LastPrice,
       MAX(CASE WHEN model='SVR' THEN forecast END) AS SvrPrice,
       MAX(CASE WHEN model='SARIMA' THEN forecast END) AS ArimaPrice,
       MAX(CASE WHEN model='Prophet' THEN forecast END) AS ProphetPrice
FROM forecast_fact GROUP BY asset,horizon_days,target_date
HAVING COUNT(*)=4 AND COUNT(DISTINCT model)=4 AND MIN(actual)=MAX(actual)
ORDER BY asset,horizon_days,target_date;

-- Rolling volatility is already annualised. The drawdown refers to the running high since 2020.
CREATE VIEW Risk AS
SELECT asset AS Currency, SUBSTR(date,1,7) AS Period,
       AVG(volatility_30d_annualised_pct)/100.0 AS Volatility,
       MIN(drawdown_pct)/100.0 AS Trough, COUNT(*) AS Observations
FROM market_daily GROUP BY asset,SUBSTR(date,1,7) ORDER BY asset,Period;
