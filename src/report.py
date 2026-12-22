"""Make static charts, market features, SQL database, and text findings from saved results."""
from pathlib import Path
import json, sqlite3
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from src.forecasting import ROOT, ASSETS, MODELS, load_price, metrics

OUT=ROOT/"reports"
FIG=OUT/"figures"
PALETTE={"Naive":"#697386","SARIMA":"#2563EB","SVR":"#0D9488","Prophet":"#C47D21"}
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"axes.spines.top":False,"axes.spines.right":False,
                     "axes.titleweight":"bold","axes.labelcolor":"#334155","text.color":"#14253E","axes.edgecolor":"#CBD5E1",
                     "figure.facecolor":"white","axes.facecolor":"white","axes.grid":True,"grid.color":"#E9EDF3","axes.axisbelow":True})
def save(fig,name):
    fig.savefig(FIG/name,dpi=160,bbox_inches="tight",facecolor="white")
    plt.close(fig)

def main():
    FIG.mkdir(exist_ok=True,parents=True)
    m=pd.read_csv(OUT/"metrics.csv")
    p=pd.read_csv(OUT/"predictions.csv",parse_dates=["origin","target_date"])
    prices=pd.concat([load_price(a).rename(a.upper()) for a in ASSETS],axis=1)
    market=[]
    for asset in prices:
        s=prices[asset]
        r=s.pct_change(fill_method=None)
        market.append(pd.DataFrame({"date":s.index,"asset":asset,"price_usd":s.values,
                    "index_100":100*s.values/s.iloc[0],"daily_return":r.values,
                    "volatility_30d_annualised_pct":100*r.rolling(30).std().values*np.sqrt(365),
                    "drawdown_pct":100*(s/s.cummax()-1).values}))
    d=pd.concat(market,ignore_index=True)
    d.to_csv(OUT/"market_features.csv",index=False)
    fig,axs=plt.subplots(3,1,figsize=(11,9),sharex=True,layout="constrained")
    for a,c in zip(prices,["#2563EB","#0D9488","#C47D21"]):
        sub=d[d.asset==a]
        for ax,col in zip(axs,["index_100","volatility_30d_annualised_pct","drawdown_pct"]):
            ax.plot(sub.date,sub[col],label=a,color=c,lw=1.3)
    for ax,title,label in zip(axs,["Relative performance","Rolling 30-day volatility","Drawdown from running peak"],["Index (Jan 2020 = 100)","Annualised volatility (%)","Drawdown (%)"]):
        ax.set_title(title,loc="left");ax.set_ylabel(label)
        ax.axvspan(pd.Timestamp("2024-01-01"),pd.Timestamp("2024-12-31"),color="#CBD5E1",alpha=.22)
    axs[0].legend(frameon=False,ncol=3)
    fig.suptitle("Market performance and risk | 2020–2024",fontsize=17,fontweight="bold")
    fig.supxlabel("Source: Coin Metrics Community Data • Shaded: 2024 evaluation period",fontsize=9)
    save(fig,"market_risk.png")
    fig,axs=plt.subplots(1,2,figsize=(12,4.8),layout="constrained",sharey=True)
    for ax,h in zip(axs,[1,7]):
        part=m[m.horizon_days==h].pivot(index="asset",columns="model",values="mape_pct").reindex(["BTC","ETH","LTC"])
        x=np.arange(3); w=.19
        for j,model in enumerate(MODELS):
            ax.bar(x+(j-1.5)*w,part[model],w,label=model,color=PALETTE[model])
        ax.set_xticks(x,part.index);ax.set_title(f"{h}-day horizon",loc="left");ax.set_ylabel("MAPE (%) — lower is better")
    axs[1].legend(frameon=False,ncol=2)
    fig.suptitle("Out-of-sample forecast error | matched weekly origins",fontsize=16,fontweight="bold")
    fig.supxlabel("Actual model results • 2024 target dates • Coin Metrics Community Data",fontsize=9)
    save(fig,"model_comparison.png")
    fig,axs=plt.subplots(3,1,figsize=(11,9),layout="constrained")
    for a,ax in zip(["BTC","ETH","LTC"],axs):
        part=p[(p.asset==a)&(p.horizon_days==7)]
        actual=part[part.model=="Naive"]
        ax.plot(actual.target_date,actual.actual,color="#102A43",lw=2.4,label="Actual")
        for model in MODELS:
            sub=part[part.model==model]
            ax.plot(sub.target_date,sub.forecast,color=PALETTE[model],lw=1.2,alpha=.85,label=model)
        ax.set_title(a+" | 7-day forecast",loc="left");ax.set_ylabel("USD")
    axs[0].legend(frameon=False,ncol=5)
    fig.suptitle("Actual and predicted prices | 2024 held-out evaluation",fontsize=16,fontweight="bold")
    fig.supxlabel("Weekly forecast origins • Not investment advice • Coin Metrics Community Data",fontsize=9)
    save(fig,"forecast_comparison.png")
    # An analyst-friendly data mart; tables include explicit grain and key checks.
    with sqlite3.connect(OUT/"analytics.sqlite") as conn:
        for name, df in [("market_daily",d),("forecast_fact",p),("model_metrics",m)]:
            df.to_sql(name,conn,index=False,if_exists="replace")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS market_key ON market_daily(asset,date)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS forecast_key ON forecast_fact(asset,model,origin,horizon_days)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS metric_key ON model_metrics(asset,model,horizon_days)")
    best=m.loc[m.groupby(["asset","horizon_days"]).mape_pct.idxmin()].sort_values(["asset","horizon_days"])
    conv=pd.read_csv(OUT/"convergence.csv")
    lines=["# Findings — 2026 portfolio reimplementation","","All figures are newly calculated from Coin Metrics data, not the 2023 dissertation.",
           "",f"- Market rows: {len(d):,} ({len(prices):,} observations per asset).",
           f"- Forecast rows: {len(p):,}; {p.origin.nunique()} weekly origins; 2 horizons; 4 models; 3 assets.",
           f"- SARIMA converged on {conv.sarima_converged.sum()} of {len(conv)} fits. Non-converged fits (if any) are retained and flagged.",
           "", "## Best model by MAPE", "", "| Asset | Horizon | Model | MAPE | MAE skill vs naive |", "|---|---:|---|---:|---:|"]
    for r in best.itertuples():
        lines.append(f"| {r.asset} | {r.horizon_days}d | {r.model} | {r.mape_pct:.2f}% | {r.mae_skill_pct:+.2f}% |")
    beat=m[(m.model!="Naive") & (m.mae_skill_pct>0)]
    lines += ["",f"Complex models beat the naive MAE in {len(beat)} of {len(m[m.model!='Naive'])} asset/horizon/model comparisons.",
              "", "## Interpretation","",
              "A low price error is not evidence of a profitable trading strategy. Compare percentage errors across assets and USD errors within each asset. Directional accuracy is secondary; a flat naive prediction is counted as correct only if actual price does not change.",
              "Weekly origins are chosen in advance; adjacent 7-day target intervals do not overlap. Models use prior observed 2024 data as it becomes available. No significance claim is made from the ranking.",
              "This is a fixed-hyperparameter benchmark with one evaluation year, not a universal model ranking. Price-only inputs omit volume, sentiment and macro variables. PriceUSD is a reference rate, not executable exchange close; log forecasts are exponentiated without bias correction. Source data can be revised.",
              "","## Source","Coin Metrics Community Data, CC BY-NC 4.0; see data/README.md."]
    p_text=pd.read_csv(OUT/"predictions.csv")
    matched=p_text.merge(conv,on=["asset","origin"],validate="many_to_one")
    sensitivity=metrics(matched.loc[matched.sarima_converged].drop(columns="sarima_converged"))
    sensitivity.to_csv(OUT/"convergence_sensitivity.csv",index=False)
    sens_best=sensitivity.loc[sensitivity.groupby(["asset","horizon_days"]).mape_pct.idxmin()]
    compare=best[["asset","horizon_days","model"]].merge(sens_best[["asset","horizon_days","model"]],on=["asset","horizon_days"],suffixes=("_full","_sensitivity"))
    changes=int((compare.model_full!=compare.model_sensitivity).sum())
    lines.extend(["","## Convergence sensitivity","",f"Excluding every model at non-converged SARIMA origins changed the lowest-MAPE winner in {changes} of six comparisons. See convergence_sensitivity.csv."])
    (OUT/"findings.md").write_text("\n".join(lines)+"\n")
    print("\n".join(lines))
if __name__=="__main__": main()
