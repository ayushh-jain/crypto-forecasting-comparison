import numpy as np
import pandas as pd
import pytest
from src.download_data import validate_prices, START, END
from src.forecasting import features, supervised, origins_for, metrics, WINDOW
def series():
    return pd.Series(np.exp(np.linspace(2,4,1000)),index=pd.date_range("2022-01-01",periods=1000))
def test_validation():
    days=pd.date_range(START,END)
    f=pd.DataFrame({"date":days,"price_usd":1.})
    assert len(validate_prices(f))==1827
    with pytest.raises(ValueError): validate_prices(f.iloc[:-1])
    with pytest.raises(ValueError): validate_prices(pd.concat([f,f.iloc[:1]]))
    f.loc[0,"price_usd"]=-1
    with pytest.raises(ValueError): validate_prices(f)
def test_features_do_not_use_future():
    s=series()
    pd.testing.assert_frame_equal(features(np.log(s.iloc[:700])),features(np.log(s)).iloc[:700])
def test_targets_end_by_origin():
    history=series().iloc[:WINDOW]
    x,y,last=supervised(history,7)
    assert x.index[-1]+pd.Timedelta(days=7)==history.index[-1]
    assert last.index[-1]==history.index[-1]
    assert np.isclose(y.iloc[-1],np.log(history.iloc[-1]/history.iloc[-8]))
def test_metrics():
    rows=[]
    for model,preds in [("Naive",[90,90]),("SVR",[95,105])]:
        for pred in preds: rows.append(dict(asset="BTC",model=model,horizon_days=1,actual=100,forecast=pred,last_price=90))
    result=metrics(pd.DataFrame(rows)).set_index("model")
    assert result.loc["SVR","mape_pct"]==5
    assert result.loc["SVR","mae_skill_pct"]==50
    assert result.loc["Naive","mae_skill_pct"]==0
def test_eval_targets_are_in_2024():
    s=pd.Series(1.,index=pd.date_range(START,END))
    o=origins_for(s)
    assert len(o)==52
    assert (o[0]+pd.Timedelta(days=1)).year==2024
    assert o[-1]+pd.Timedelta(days=7)<=s.index[-1]
