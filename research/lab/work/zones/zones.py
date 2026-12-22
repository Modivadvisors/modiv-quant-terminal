"""High/low-of-day 'reversal zones' from slides Kai sent (GARCH/ATR envelope; Kyle's lambda + Hawkes 'exhaustion'). Rules fixed before the first run.
The slides' option-surface parts (Dupire, SABR, vanna/charm) are not testable here: no option history before 2024. What is testable is the trading claim: price reverses at a
band of +-k sigma around the open, sigma from a volatility model.
Data: 15-minute bars, regular hours, 2018-2023. Sigma = GARCH(1,1) forecast of the day's open-to-close volatility, fitted each January on all earlier days since 2010.
Zones = open * (1 +- k*sigma). First touch of either zone in a day: enter against the move at the next bar's open, stop 0.5 sigma from entry, else out at the day's close; no entry in the last
two bars, at most one trade a day, 1x equity. Versions: 'k2' = 2 sigma (as drawn on slide 3, PRIMARY), 'k1' = 1 sigma (about where the example chart's zones sit), 'k1x' = k1 only when the touching
bar's volume is over 1.5x its 20-day norm for that time of day AND price impact (|bar return| / relative volume) is the day's highest so far ('exhaustion'). QQQ is primary; SPY and IWM are the check.
Story to be false if: gross profit per trade is not clearly above zero, or the day's high/low stays at the zone no more often than when the rest of the day is a coin flip.
Null for 'the extreme is at the zone': after the touch, each remaining bar is mirrored up/down at random (500 times), which keeps volatility and removes direction."""
import sys; from pathlib import Path; R = Path(__file__).resolve().parents[4]; sys.path.insert(0, str(R / "research/lab"))
import glob, numpy as np, pandas as pd; from scipy.optimize import minimize; from concurrent.futures import ProcessPoolExecutor
def bars(sym):
    d = pd.read_parquet(R / "engine/.cache/bars15m__20261210.parquet"); d = d[(d.symbol == sym) & (d.ts < "2024-01-01")]; t = d.ts.dt.tz_convert("America/New_York"); m = t.dt.hour * 60 + t.dt.minute
    return d[(m >= 570) & (m < 960)].assign(day=t.dt.normalize().dt.tz_localize(None), slot=(m - 570) // 15).sort_values("ts").reset_index(drop=True)
def sigma(sym):
    f = lambda k: pd.read_parquet(sorted(glob.glob(str(R / f"engine/.cache/daily_{k}__*")))[-1])[sym].dropna(); r = (f("close") / f("open") - 1).dropna()[:"2023-12-31"] * 100; x = r.to_numpy(); out = pd.Series(np.nan, index=r.index)
    def path(p, y):
        w, a, b = p; s = np.empty(len(y) + 1); s[0] = y[:250].var()
        for i in range(len(y)): s[i + 1] = w + a * y[i] ** 2 + b * s[i]
        return s
    for yr in range(2018, 2024):
        n = int((r.index < f"{yr}-01-01").sum()); y = x[:n]
        nll = lambda p: 1e9 if min(p) <= 0 or p[1] + p[2] >= .9999 else float((np.log(s := path(p, y)[:-1]) + y ** 2 / s).sum())
        p = minimize(nll, [.05 * y.var(), .1, .85], method="Nelder-Mead", options={"maxiter": 250}).x; m = r.index.year == yr; out[m] = np.sqrt(path(p, x)[:-1][m]) / 100
    return out
def run(d, sg, k, ex, bps, rng=None, plan=None):
    T = []
    for day, g in d.groupby("day"):
        if day not in sg.index or len(g) < 20: continue
        s = sg[day]; o, h, l, c = (g[z].to_numpy() for z in ("open", "high", "low", "close")); O, n = o[0], len(g); up, dn = O * (1 + k * s), O * (1 - k * s)
        rv = g.rv.to_numpy(); imp = np.abs(c / o - 1) / rv; hit = next(((i, -1 if h[i] >= up else 1) for i in range(n - 3) if h[i] >= up or l[i] <= dn), None)
        if hit is None: continue
        i, sd = hit
        if ex and not (rv[i] > 1.5 and imp[i] >= np.nanmax(imp[:i + 1])): continue
        e = o[i + 1]; st = e - sd * .5 * s * O; x = c[-1]
        for j in range(i + 1, n):
            if sd * ((l if sd > 0 else h)[j] - st) <= 0: x = min(o[j], st) if sd > 0 else max(o[j], st); break
        lv, W = (up if sd < 0 else dn), .25 * s * O; ext = h.max() if sd < 0 else l.min(); inz = abs(ext - lv) <= W and -sd * (ext - lv) >= 0; p0 = np.nan; pre = (h[:i + 1].max() if sd < 0 else l[:i + 1].min())
        if rng is not None:
            a = np.log(np.c_[o, h, l, c][i + 1:] / np.r_[c[i], c[i + 1:-1]][:, None]); f = rng.choice([1, -1], (500, n - i - 1)); cc = np.cumsum(f * a[:, 3], 1); prev = np.c_[np.zeros(500), cc[:, :-1]]
            hi = prev + np.where(f > 0, a[:, 1], -a[:, 2]); lo = prev + np.where(f > 0, a[:, 2], -a[:, 1]); E = np.maximum(pre, c[i] * np.exp(hi.max(1))) if sd < 0 else np.minimum(pre, c[i] * np.exp(lo.min(1)))
            p0 = float((np.abs(E - lv) <= W).mean())
        T.append((day, sd, i, sd * (x / e - 1) * 1e4, inz, p0))
    T = pd.DataFrame(T, columns=["day", "side", "slot", "gross", "inzone", "coin"]); T["net"] = T.gross - 2 * bps; p = pd.Series(0., index=sg["2018":"2023"].index); p[T.day] = T.net.to_numpy() / 1e4; q = len(p) // 2; sh = lambda z: round(float(z.mean() / z.std() * 252 ** .5), 2) if z.std() > 0 else None
    return dict(trades=len(T), win=round(float((T.gross > 0).mean()), 3), gross_bps=round(float(T.gross.mean()), 1), t_gross=round(float(T.gross.mean() / T.gross.std() * len(T) ** .5), 2), net_bps=round(float(T.net.mean()), 1), sharpe=sh(p), halves=[sh(p[:q]), sh(p[q:])],
        fade_highs=round(float(T.gross[T.side < 0].mean()), 1), fade_lows=round(float(T.gross[T.side > 0].mean()), 1), extreme_at_zone=round(float(T.inzone.mean()), 3), coin_flip=round(float(T.coin.mean()), 3), by_year={int(y): round(float(v), 1) for y, v in T.groupby(T.day.dt.year).gross.mean().items()})
def job(sym):
    d = bars(sym); d["rv"] = d.volume / d.groupby("slot").volume.transform(lambda v: v.rolling(20, min_periods=5).mean().shift()); sg = sigma(sym); return sym, {v: {b: run(d, sg, k, x, b, np.random.default_rng(1) if b == 1 else None) for b in (0, 1, 5)} for v, k, x in (("k2", 2, 0), ("k1", 1, 0), ("k1x", 1, 1))}
if __name__ == "__main__":
    import lab
    with ProcessPoolExecutor(3) as E: O = dict(E.map(job, ["QQQ", "SPY", "IWM"]))
    for v in ("k2", "k1", "k1x"):
        for s in O: print(v, s, O[s][v][1], "| 5bps sharpe", O[s][v][5]["sharpe"])
        q = O["QQQ"][v]; print("logged", lab.log_trial({"who": "head", "name": f"slides-hod-lod-zone-fade-{v}-QQQ-15min", "hypothesis": "price reverses at volatility-forecast high/low-of-day zones (slides Kai sent)", "execution": "next 15-min open", "panel": "QQQ 15min 2018-2023", "sharpe": q[1]["sharpe"],
            "sharpe_gross": q[0]["sharpe"], "sharpe_halves": q[1]["halves"], "detail": {s: {f"{b}bps": O[s][v][b] for b in (0, 1, 5)} for s in O}}))
