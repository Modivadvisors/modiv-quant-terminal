"""M6 (with placebo), M5, M1 day-by-day profile, M3 conditional on event size."""
from m3base import *
cf = cal_frame(idx); cum = lambda g: np.log1p(R.fillna(0)).groupby(g).cumsum()
src = open("t2.py").read(); exec(src[src.index("def foot"):src.index("ytd = cum")])
ytd = cum(pd.Series(idx.year, idx).to_numpy()); a = cal_ahead(idx, 2); mon = pd.Series(CAL[CAL.searchsorted(idx, side="right") + 1].month, idx)
H5 = "Year-to-date losers dumped for tax in December rebound in the first sessions of January"
def tl(m, lo, hi, prev_year):
    y = ytd.where(idx.month == 12).ffill(limit=12) if prev_year else ytd
    on = (mon.eq(m) & cal_ahead(idx, 2)["tdom"].between(lo, hi)).to_numpy(); return neutral(-y / vol, st & on[:, None], q=0.2)
test("M5-january-rebound", tl(1, 1, 8, True), d, "flows", H5, "close")
test("M5-december-pressure", -tl(12, 5, 17, False), d, "flows", "Tax sellers push year-to-date losers down until mid/late December", "close")
# M1 profile: signal known at t, return of session t+2 whose position in the month is fixed; costless view of where the money is
from t1lib import drift_w, POL
rows = []
for lab, lo, hi in [(f"left{k}", k, k) for k in range(10, -1, -1)]:
    r = test(f"M1-profile-{lab}", drift_w(d, POL, lo, hi), d, "flows", "M1 profile: gross return by session before month end", "close", show=False)
    s = r["series"]; g = s["gross"][s["exposure"] > 0]; g = r["series"]["gross"][r["series"]["gross"] != 0]; rows.append((lab, g.mean() * 1e4, g.mean() / g.std() * np.sqrt(len(g)), len(g)))
for k in range(1, 9):
    r = test(f"M1-profile-after{k}", drift_w(d, POL, 0, 0, after=k), d, "flows", "M1 profile: give-back by session after month end (signal frozen at the last session)", "close", show=False)
    g = r["series"]["gross"][r["series"]["gross"] != 0]; rows.append((f"after{k}", g.mean() * 1e4, g.mean() / g.std() * np.sqrt(len(g)), len(g)))
print(pd.DataFrame(rows, columns=["session", "bp", "t", "n"]).round(2).to_string())
# M3 by event size
f = K * R[U]; z = (R[U] / vol[U]).abs()
for thr in (1.0, 1.5, 2.0, 2.5):
    w = blank(d); s = -np.sign(R[U]) * K.clip(upper=5); s = (s / vol[U]).where((z > thr) & d.member[U], 0.0)
    w[U] = (s / 400).clip(-0.25, 0.25).fillna(0); w["SPY"] = w.get("SPY", 0) - w[U].drop(columns="SPY").sum(axis=1) * 0  # unhedged on purpose
    test(f"M3-event-z{thr}", w, d, "flows", H3 + f"; only moves beyond {thr} sigma", "open")
    w2 = blank(d); s2 = (-np.sign(R[PL]) / vol[PL]).where((R[PL] / vol[PL]).abs().gt(thr) & d.member[PL], 0.0); w2[PL] = (s2 / 400).clip(-0.25, 0.25).fillna(0)
    test(f"M3-event-placebo-z{thr}", w2, d, "flows", "placebo: same rule in ETFs without leveraged funds", "open")
