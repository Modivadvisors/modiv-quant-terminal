"""Quoted half-spreads for the sample fixed in notes/costs.md.  python quotes.py sample | fetch | report"""
import sys, os; from pathlib import Path; H = Path(__file__).resolve().parent; sys.path.insert(0, str(H.parents[1]))
import numpy as np, pandas as pd; from concurrent.futures import ThreadPoolExecutor
O = H / "quotes"; O.mkdir(exist_ok=True); TIMES = ("09:30:30", "09:35:00", "09:45:00", "12:00:00", "15:55:00")
ETF = "SPY IWM EFA EEM VNQ TLT IEF LQD HYG EWC GLD".split(); B = {"1-300": (0, 300, 5.), "301-600": (300, 600, 8.), "601-1000": (600, 1000, 12.), "1001-2000": (1000, 2000, 20.)}
def sample():
    from lab import Data; rng = np.random.default_rng(20261222); dev, nxt = Data("dev"), Data("dev_next"); rows = []
    ix = dev.close.index; ix = ix[(dev.stocks & dev.rank.notna()).any(axis=1).shift(1, fill_value=False)]  # ranks exist from July 2016
    short = ((ix.month == 7) & (ix.day == 3)) | ((ix.month == 12) & (ix.day == 24)) | ((ix.month == 11) & (ix.day_of_week == 4) & (ix.day >= 23) & (ix.day <= 29)); ix = ix[~short]
    for y in range(2016, 2024):
        days = ix[ix.year == y]
        for b, (lo, hi, _) in B.items():
            d = nxt if lo >= 1000 else dev; m = d.stocks & (d.rank > lo) & (d.rank <= hi) & d.close.notna(); m = m.shift(1, fill_value=False)  # yesterday's ranks
            rows += [(b, t, rng.choice(m.columns[m.loc[t]])) for t in sorted(rng.choice(days, 40, replace=False))]
        rows += [("ETFs", t, rng.choice(ETF)) for t in sorted(rng.choice(days, 30, replace=False))]
    s = pd.DataFrame(rows, columns=["bucket", "date", "symbol"]); s = s.merge(pd.DataFrame({"time": TIMES}), how="cross"); s.to_csv(H / "quotes_sample.csv", index=False); print(len(s), s.groupby("bucket").symbol.nunique().to_dict())
def summarise(q):
    """q: list of raw quotes -> (median half-spread in bps, valid quotes, all quotes)"""
    a = np.array([(x.get("bp") or 0, x.get("ap") or 0) for x in q], float).reshape(-1, 2); bp, ap = a.T; ok = (bp > 0) & (ap >= bp); mid = (ap + bp) / 2
    ok &= (ap - bp) <= .10 * np.where(mid > 0, mid, 1); return (float(np.median((ap - bp)[ok] / 2 / mid[ok] * 1e4)) if ok.any() else np.nan), int(ok.sum()), len(q)
def fetch():
    from fetch import get, DATA; import requests; s = pd.read_csv(H / "quotes_sample.csv", dtype=str); parts = [s.iloc[i:i + 100] for i in range(0, len(s), 100)]
    def one(r):
        t = pd.Timestamp(f"{r.date[:10]} {r.time}", tz="America/New_York"); p = dict(start=t.isoformat(), end=(t + pd.Timedelta(minutes=5)).isoformat(), feed="sip", limit=50, sort="asc", asof=r.date[:10])
        try: q = get(f"{DATA}/v2/stocks/{r.symbol}/quotes", p).get("quotes") or []
        except requests.HTTPError as e: return (r.Index, np.nan, 0, 0, str(e.response.status_code))
        return (r.Index, *summarise(q), q[0]["t"] if q else "")
    with ThreadPoolExecutor(8) as ex:
        for k, p in enumerate(parts):
            f = O / f"{k:03d}.parquet"
            if f.exists(): continue
            pd.DataFrame(list(ex.map(one, p.itertuples())), columns=["i", "half_bps", "valid", "n", "first"]).to_parquet(f)
            if k % 10 == 0: print(k, "/", len(parts), pd.Timestamp.now(tz="UTC").strftime("%H:%M"), flush=True)
    print("done", len(parts))
def report():
    s = pd.read_csv(H / "quotes_sample.csv", parse_dates=["date"]); r = pd.concat(pd.read_parquet(f) for f in sorted(O.glob("*.parquet"))).set_index("i"); s = s.join(r)
    print("moments", len(s), "| fetched", int(s.n.notna().sum()), "| no quotes", int((s.n == 0).sum()), "| none valid", int(((s.n > 0) & (s.valid == 0)).sum()), "| quotes dropped", f"{1 - s.valid.sum() / s.n.sum():.1%}", "| errors", s["first"][s["first"].astype(str).str.fullmatch(r"\d{3}")].value_counts().to_dict())
    print(s.groupby(["bucket", "time"]).half_bps.agg(["count", "median", "mean", lambda x: x.quantile(.9)]).round(2).unstack("time").to_string())
    x = s[s.time == "09:45:00"].copy(); x["era"] = np.where(x.date.dt.year < 2020, "2016-19", "2020-23"); print(x.pivot_table(index="bucket", columns="era", values="half_bps", aggfunc="mean").round(2).to_string())
    for b in [*B, "ETFs"]:
        v = x[x.bucket == b].half_bps.dropna(); up = v.mean() + 1.96 * v.std() / len(v) ** .5; print(f"{b:10s} n {len(v)} mean {v.mean():.2f} upper {up:.2f} -> proposed {np.ceil((up + 1) * 2) / 2} bps, assumed {B.get(b, (0, 0, 5.))[2]}")
if __name__ == "__main__": {"sample": sample, "fetch": fetch, "report": report}[sys.argv[1]]()
