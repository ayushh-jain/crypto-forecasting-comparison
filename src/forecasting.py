"""Leakage-aware benchmark. Forecasts use information available through each origin."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import logging
import warnings
import numpy as np
import pandas as pd
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR
from statsmodels.tsa.statespace.sarimax import SARIMAX
from statsmodels.tsa.stattools import adfuller
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.stats.stattools import jarque_bera
from prophet import Prophet
from src.download_data import ROOT, ASSETS, validate_prices

HORIZONS = (1, 7)
WINDOW = 730
FIRST_TARGET_YEAR = 2024
MODELS = ("Naive", "SARIMA", "SVR", "Prophet")
LOG = logging.getLogger(__name__)
logging.getLogger("cmdstanpy").setLevel(logging.ERROR)

def features(logp):
    """All features use data through the feature row (end-of-day origin)."""
    r = logp.diff()
    f = {f"return_lag_{lag}": r.shift(lag) for lag in (0,1,2,3,6,13)}
    for n in (7, 14, 30):
        f[f"return_{n}d"] = logp.diff(n)
        f[f"vol_{n}d"] = r.rolling(n).std()
        f[f"relative_ma_{n}d"] = logp-logp.rolling(n).mean()
    return pd.DataFrame(f, index=logp.index)

def supervised(history, horizon):
    """Targets end no later than the last observation in history."""
    logp = np.log(history)
    x = features(logp)
    y = logp.shift(-horizon)-logp
    train = x.join(y.rename("target")).dropna()
    return train.drop(columns="target"), train["target"], x.iloc[[-1]]

def svr_predict(history, horizon):
    x,y,last = supervised(history,horizon)
    # Scale both feature matrix and log-return target within the origin window.
    # Fixed kernel/hyperparameters, not chosen using held-out data.
    scale = max(float(y.std()), 1e-8)
    model = make_pipeline(StandardScaler(), SVR(kernel="rbf", C=1.0, epsilon=0.1, gamma="scale"))
    model.fit(x,y/scale)
    return float(history.iloc[-1]*np.exp(model.predict(last)[0]*scale))

def sarima_predict(history):
    logp = np.log(history)
    model = SARIMAX(logp, order=(1,1,0), seasonal_order=(1,0,0,7),
                    enforce_stationarity=True, enforce_invertibility=True)
    fit = model.fit(disp=False, maxiter=100)
    pred = np.exp(np.asarray(fit.forecast(steps=max(HORIZONS))))
    return fit, pred

def prophet_predict(history):
    df = pd.DataFrame({"ds":history.index, "y":np.log(history.to_numpy())})
    model = Prophet(weekly_seasonality=True, yearly_seasonality=False,
                    daily_seasonality=False, changepoint_prior_scale=.05,
                    uncertainty_samples=0)
    model.fit(df)
    future = pd.DataFrame({"ds":pd.date_range(history.index[-1]+pd.Timedelta(days=1),
                                           periods=max(HORIZONS),freq="D")})
    return np.exp(model.predict(future)["yhat"].to_numpy())

def load_price(asset, root=ROOT):
    f = validate_prices(pd.read_csv(root/"data/raw"/f"{asset.lower()}.csv"))
    return f.set_index("date").price_usd.asfreq("D")

def origins_for(series, step=7):
    # First forecast origin is 31 Dec 2023, all targets in 2024.
    return list(pd.date_range("2023-12-31", series.index[-1]-pd.Timedelta(days=max(HORIZONS)), freq=f"{step}D"))

def diagnostic_row(asset,history,fit):
    residuals = np.asarray(fit.resid)[max(fit.loglikelihood_burn,14):]
    return {"asset":asset, "origin":history.index[-1],
            "adf_log_price_p":float(adfuller(np.log(history))[1]),
            "adf_log_return_p":float(adfuller(np.log(history).diff().dropna())[1]),
            "ljung_box_lag14_p":float(acorr_ljungbox(residuals,lags=[14],model_df=2,return_df=True).iloc[0]["lb_pvalue"]),
            "jarque_bera_p":float(jarque_bera(residuals)[1]),
            "sarima_aic":float(fit.aic)}

def evaluate_asset(asset, step=7):
    series=load_price(asset)
    rows, diagnostics, convergence=[],[],[]
    for origin in origins_for(series,step):
        history=series.loc[:origin].tail(WINDOW)
        if len(history)!=WINDOW: raise ValueError("Insufficient history")
        fit, arima = sarima_predict(history)
        prop = prophet_predict(history)
        convergence.append({"asset":asset.upper(),"origin":origin,"sarima_converged":bool(fit.mle_retvals.get("converged",False))})
        if not diagnostics: diagnostics.append(diagnostic_row(asset.upper(),history,fit))
        for h in HORIZONS:
            target=origin+pd.Timedelta(days=h)
            values={"Naive":float(history.iloc[-1]),"SARIMA":float(arima[h-1]),
                    "SVR":svr_predict(history,h),"Prophet":float(prop[h-1])}
            for name,pred in values.items():
                if not np.isfinite(pred) or pred<=0: raise ValueError(f"Invalid {name} prediction")
                rows.append({"asset":asset.upper(),"model":name,"origin":origin,"target_date":target,
                             "horizon_days":h,"actual":float(series.loc[target]),
                             "forecast":pred,"last_price":float(history.iloc[-1])})
    return rows,diagnostics,convergence

def metrics(predictions):
    p=predictions.copy()
    p["abs_error"]=(p.forecast-p.actual).abs()
    p["squared_error"]=(p.forecast-p.actual)**2
    p["ape_pct"]=100*p.abs_error/p.actual
    p["direction_match"]=(np.sign(p.forecast-p.last_price)==np.sign(p.actual-p.last_price)).astype(float)
    g=p.groupby(["asset","horizon_days","model"],sort=True)
    result=g.agg(n=("actual","size"),mae_usd=("abs_error","mean"),mse=("squared_error","mean"),
                 mape_pct=("ape_pct","mean"),direction_accuracy=("direction_match","mean")).reset_index()
    result["rmse_usd"]=np.sqrt(result.pop("mse"))
    result["direction_accuracy_pct"]=100*result.pop("direction_accuracy")
    baseline=result.loc[result.model=="Naive",["asset","horizon_days","mae_usd"]].rename(columns={"mae_usd":"baseline_mae"})
    result=result.merge(baseline,on=["asset","horizon_days"])
    result["mae_skill_pct"]=100*(1-result.mae_usd/result.baseline_mae)
    return result.drop(columns="baseline_mae")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--workers",type=int,default=3)
    ap.add_argument("--origin-step",type=int,default=7)
    args=ap.parse_args()
    if args.origin_step<1: raise ValueError("origin-step must be positive")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results=list(pool.map(evaluate_asset,ASSETS,[args.origin_step]*len(ASSETS)))
    pred=pd.DataFrame([r for result in results for r in result[0]])
    if pred.duplicated(["asset","model","origin","horizon_days"]).any(): raise ValueError("Duplicate forecasts")
    expected=pred.groupby(["asset","origin","horizon_days"]).model.nunique()
    if not expected.eq(len(MODELS)).all(): raise ValueError("Unmatched evaluation dates")
    out=ROOT/"reports"
    out.mkdir(exist_ok=True)
    pred.to_csv(out/"predictions.csv",index=False)
    result=metrics(pred)
    result.to_csv(out/"metrics.csv",index=False)
    pd.DataFrame([r for x in results for r in x[1]]).to_csv(out/"diagnostics.csv",index=False)
    pd.DataFrame([r for x in results for r in x[2]]).to_csv(out/"convergence.csv",index=False)
    print(result.round(3).to_string(index=False))

if __name__=="__main__":
    main()
