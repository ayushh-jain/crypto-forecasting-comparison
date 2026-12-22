"""Download Coin Metrics Community archives; record data provenance."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen, Request
from hashlib import sha256
import io
import json
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ("btc", "eth", "ltc")
START, END = "2020-01-01", "2024-12-31"
BASE = "https://raw.githubusercontent.com/coinmetrics/data/master/csv"
SOURCE = "Coin Metrics Community Data (CC BY-NC 4.0)"

def validate_prices(frame):
    expected = pd.date_range(START, END, freq="D")
    f = frame.copy()
    f["date"] = pd.to_datetime(f["date"], errors="raise", utc=True).dt.tz_convert(None).dt.normalize()
    f["price_usd"] = pd.to_numeric(f["price_usd"], errors="raise")
    f = f.sort_values("date").loc[lambda x: x.date.between(START, END)]
    if f.date.duplicated().any() or not f.date.reset_index(drop=True).equals(pd.Series(expected)):
        raise ValueError("Duplicate or missing daily observations; no future-based imputation allowed")
    if f.price_usd.isna().any() or not f.price_usd.map(lambda x: 0 < x < float("inf")).all():
        raise ValueError("Price series contains invalid observations")
    return f.reset_index(drop=True)

def fetch(asset, root=ROOT):
    path = f"{BASE}/{asset}.csv"
    req = Request(path, headers={"User-Agent":"EducationalAnalyticsPortfolio/1.0"})
    with urlopen(req, timeout=90) as response:
        raw = response.read()
    data = pd.read_csv(io.BytesIO(raw), usecols=["time","PriceUSD"])
    clean = validate_prices(data.rename(columns={"time":"date","PriceUSD":"price_usd"}))
    clean["asset"] = asset.upper()
    target = root / "data/raw"
    target.mkdir(parents=True, exist_ok=True)
    file = target / f"{asset}.csv"
    clean[["date","asset","price_usd"]].to_csv(file, index=False, float_format="%.10g")
    return {"asset":asset.upper(),"source_url":path,"archive_sha256":sha256(raw).hexdigest(),
            "filtered_sha256":sha256(file.read_bytes()).hexdigest(),"rows":len(clean),
            "first_date":str(clean.date.iloc[0].date()),"last_date":str(clean.date.iloc[-1].date()),
            "retrieved_utc":datetime.now(timezone.utc).isoformat()}

def main():
    with ThreadPoolExecutor(max_workers=3) as pool:
        manifest = list(pool.map(fetch, ASSETS))
    (ROOT/"data/raw/manifest.json").write_text(json.dumps({"source":SOURCE,"assets":manifest},indent=2))
    print(json.dumps(manifest,indent=2))

if __name__ == "__main__":
    main()
