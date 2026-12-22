from pathlib import Path
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"reports"
st.set_page_config(page_title="Crypto Forecast Lab",layout="wide")
st.title("Cryptocurrency forecast lab")
st.caption("Market performance and held-out model benchmarking • MSc dissertation-inspired portfolio reimplementation")
@st.cache_data
def read(name):
    return pd.read_csv(OUT/name)
try:
    metrics=read("metrics.csv")
    forecasts=read("predictions.csv")
    market=read("market_features.csv")
except FileNotFoundError:
    st.error("Run python -m src.download_data, python -m src.forecasting and python -m src.report first.")
    st.stop()
left,right=st.columns(2)
asset=left.selectbox("Asset",["BTC","ETH","LTC"])
horizon=right.radio("Forecast horizon (days)",[1,7],horizontal=True)
m=metrics[(metrics.asset==asset)&(metrics.horizon_days==horizon)].sort_values("mape_pct")
p=forecasts[(forecasts.asset==asset)&(forecasts.horizon_days==horizon)]
d=market[market.asset==asset]
best=m.iloc[0]
cols=st.columns(4)
cols[0].metric("Year-end 2024 reference price",f"${d.price_usd.iloc[-1]:,.2f}")
cols[1].metric("Lowest MAPE",f"{best.mape_pct:.2f}%",best.model,delta_color="off")
cols[2].metric("MAE skill vs naive",f"{best.mae_skill_pct:+.2f}%")
cols[3].metric("Matched forecasts / model",int(best.n))
c=st.columns(2)
actual=p[p.model=="Naive"]
fig=go.Figure()
fig.add_scatter(x=actual.target_date,y=actual.actual,name="Actual",line=dict(color="#182C49",width=3))
for model in p.model.unique():
    sub=p[p.model==model]
    fig.add_scatter(x=sub.target_date,y=sub.forecast,name=model,mode="lines")
fig.update_layout(title="2024: actual vs forecast (USD)",yaxis_title="USD",legend_title="",hovermode="x unified")
c[0].plotly_chart(fig,width='stretch')
c[1].plotly_chart(px.bar(m,x="model",y="mape_pct",color="model",title="Mean absolute percentage error (lower is better)",labels={"mape_pct":"MAPE (%)","model":"Model"}),width='stretch')
st.subheader("Risk and historical market context")
c=st.columns(2)
c[0].plotly_chart(px.line(d,x="date",y="volatility_30d_annualised_pct",title="Rolling 30-day annualised volatility",labels={"volatility_30d_annualised_pct":"Volatility (%)","date":"Date"}),width='stretch')
c[1].plotly_chart(px.area(d,x="date",y="drawdown_pct",title="Drawdown from running peak",labels={"drawdown_pct":"Drawdown (%)","date":"Date"}),width='stretch')
st.subheader("Model evaluation")
st.dataframe(m[["model","n","mae_usd","rmse_usd","mape_pct","mae_skill_pct","direction_accuracy_pct"]].round(3),hide_index=True,width='stretch')
st.download_button("Download selected metrics",m.to_csv(index=False),file_name=f"{asset}_{horizon}d_metrics.csv",mime="text/csv")
st.info("Educational retrospective analysis; not a trading system. A single held-out year cannot establish universal model superiority.")
st.caption("Source: Coin Metrics Community Data • CC BY-NC 4.0 • 2020–2024 reference prices. See README for methodology, limitations and provenance.")
