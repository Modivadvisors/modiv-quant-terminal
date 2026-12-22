"""Follow-up quote sample for the engine's unmeasured symbols (notes/costs.md, section 5)."""
import sys; from pathlib import Path; H = Path(__file__).resolve().parent; sys.path[:0] = [str(H), str(H.parents[1])]
import numpy as np, pandas as pd, yaml, requests; from concurrent.futures import ThreadPoolExecutor; from quotes import ETF, summarise; from fetch import get, DATA
def walk(o): return [o] if isinstance(o, dict) and "symbol" in o else [x for v in (o.values() if isinstance(o, dict) else o if isinstance(o, list) else []) for x in walk(v)]
U = walk(yaml.safe_load(open(H.parents[3] / "engine/universe.yaml"))); G = {u["symbol"]: ("other ETFs" if u["asset_type"] == "etf" else "Canadian listings") for u in U if u["symbol"] not in ETF and u["group"] != "us_stock"}
px = pd.read_parquet(sorted((H.parents[3] / "engine/.cache").glob("daily_close__*"))[-1]); ix = px.SPY.dropna().index; ix = ix[(ix >= "2018-01-01") & (ix < "2024-01-01")]
short = ((ix.month == 7) & (ix.day == 3)) | ((ix.month == 12) & (ix.day == 24)) | ((ix.month == 11) & (ix.day_of_week == 4) & (ix.day >= 23) & (ix.day <= 29)); ix = ix[~short]; rng = np.random.default_rng(20261223); rows = []
for s in sorted(G):
    d = ix.intersection(px[s].dropna().index) if s in px else ix; rows += [(G[s], s, t) for t in sorted(rng.choice(d, min(16, len(d)), replace=False))]
def ticker(s, day):  # Barrick traded as ABX, then GOLD (2019), then B (2025); before that B was Barnes Group
    return s if s != "B" else "GOLD" if str(day)[:10] >= "2019-01-02" else "ABX"
def one(r):
    t = pd.Timestamp(f"{str(r[2])[:10]} 09:45", tz="America/New_York")
    try: q = get(f"{DATA}/v2/stocks/{ticker(r[1], r[2])}/quotes", dict(start=t.isoformat(), end=(t + pd.Timedelta(minutes=5)).isoformat(), feed="sip", limit=50, sort="asc", asof=str(r[2])[:10])).get("quotes") or []
    except requests.HTTPError as e: return (*r, np.nan, 0, 0)
    return (*r, *summarise(q))
with ThreadPoolExecutor(8) as ex: d = pd.DataFrame(list(ex.map(one, rows)), columns=["group", "symbol", "date", "half", "valid", "n"])
d.to_parquet(H / "quotes" / "followup.parquet"); print(len(d), "moments; no quotes", int((d.valid == 0).sum())); up = lambda x: np.ceil(x * 2) / 2
for g, x in d.groupby("group"):
    v = x.half.dropna(); p = up(v.mean() + 1.96 * v.std() / len(v) ** .5 + 1); m = x.groupby("symbol").half.agg(["mean", "count"]).round(1); print(g, "n", len(v), "mean", round(v.mean(), 2), "median", round(v.median(), 2), "->", p, "| own number:", {s: float(up(k + 1)) for s, k in m["mean"].items() if k > 2 * p}); print(m["mean"].sort_values().to_dict())
