"""A volume-profile breakout rule Kai sent as a video, rebuilt from the settings visible on screen. Fixed before the first run:
15-minute bars, regular hours, 2018-2023 (video: 5-minute Nasdaq futures, one year). Profile = volume by price (100 rows) from the previous session's open to now, smoothed;
levels = its 5 deepest troughs (and 5 highest peaks in the 'original' version). Breakout: a bar larger than the average crosses a level and closes >= 1 ATR beyond it, then 2 more
closes stay beyond the 0.5-ATR zone. Rejection: a bar touches the zone and closes >= 1 ATR back on the side it came from. Entry at the next open, stop 3 ATR, target 6 ATR, 1% of
equity at risk, 5 bars of rest, one position. If a bar touches both stop and target the stop counts. Primary: troughs + breakouts on QQQ. SPY and IWM are the check.
Placebo: 200 runs with as many entries at random bars and random sides, same exits."""
import sys; from pathlib import Path; R = Path(__file__).resolve().parents[4]; sys.path.insert(0, str(R / "research/lab"))
import numpy as np, pandas as pd; from scipy.ndimage import gaussian_filter1d; from concurrent.futures import ProcessPoolExecutor
def load(sym):
    d = pd.read_parquet(R / "engine/.cache/bars15m__20261210.parquet"); d = d[(d.symbol == sym) & (d.ts < "2024-01-01")]; t = d.ts.dt.tz_convert("America/New_York"); m = t.dt.hour * 60 + t.dt.minute
    d = d[(m >= 570) & (m < 960)].assign(day=t.dt.normalize().dt.tz_localize(None)).sort_values("ts").reset_index(drop=True); pc = d.close.shift().fillna(d.open)
    tr = np.maximum(d.high, pc) - np.minimum(d.low, pc); d["atr"] = tr.rolling(14).mean(); d["rng"] = d.high - d.low; return d
def signals(d, peaks, reject):
    o, h, l, c, v, atr, rng = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "volume", "atr", "rng")); s = d.day.factorize()[0]; first = np.searchsorted(s, np.arange(s[-1] + 1)); sig = np.zeros(len(d), int); pend = []
    for t in range(60, len(d) - 1):
        a = first[max(s[t] - 1, 0)]; lo, hi = l[a:t].min(), h[a:t].max()
        if not hi > lo or not atr[t] > 0: continue
        e = np.linspace(lo, hi, 101); ov = np.clip(np.minimum(h[a:t, None], e[1:]) - np.maximum(l[a:t, None], e[:-1]), 0, None); w = ov.sum(1, keepdims=True); p = gaussian_filter1d((v[a:t, None] * ov / np.where(w > 0, w, 1)).sum(0), 3); mid = (e[1:] + e[:-1]) / 2
        i = np.arange(3, 97); L = list(mid[(k := i[(p[i] < p[i - 1]) & (p[i] <= p[i + 1])])[np.argsort(p[k])[:5]]])
        if peaks: L += list(mid[(k := i[(p[i] > p[i - 1]) & (p[i] >= p[i + 1])])[np.argsort(-p[k])[:5]]])
        z = .5 * atr[t]; new = []
        for lv, sd, n in pend:
            if sd * (c[t] - lv) > z:
                if n == 1: sig[t] = sd
                else: new.append((lv, sd, n - 1))
        pend = new
        for lv in L:
            for sd in (1, -1):
                if sd * (c[t - 1] - lv) <= 0 and sd * (c[t] - lv) >= atr[t] and rng[t] > atr[t]: pend.append((lv, sd, 2))
                if reject and sd * (c[t - 1] - lv) > z and sd * ((l if sd > 0 else h)[t] - lv) <= z and sd * (c[t] - lv) >= atr[t]: sig[t] = sd
    return sig
def trade(d, sig, bps):
    o, h, l, c, atr = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "atr")); T, t, n = [], 0, len(d)
    while t < n - 1:
        sd = sig[t]
        if not sd: t += 1; continue
        e = o[t + 1]; st, tg = e - sd * 3 * atr[t], e + sd * 6 * atr[t]; x = None
        for j in range(t + 1, n):
            if sd * (o[j] - st) <= 0 and j > t + 1: x = o[j]
            elif sd * ((l if sd > 0 else h)[j] - st) <= 0: x = st
            elif sd * (o[j] - tg) >= 0 and j > t + 1: x = o[j]
            elif sd * ((h if sd > 0 else l)[j] - tg) >= 0: x = tg
            if x is not None: break
        else: x = c[-1]
        g = sd * (x / e - 1); lev = .01 / (3 * atr[t] / e); T.append((t + 1, j, sd, g, lev, lev * (g - 2 * bps / 1e4))); t = j + 5
    return pd.DataFrame(T, columns=["i", "j", "side", "gross", "lev", "net"])
def stats(d, T):
    p = pd.Series(0., index=d.day.unique()); p = p.add(T.groupby(d.day.to_numpy()[T.j]).net.sum(), fill_value=0); eq = p.cumsum(); r = lambda x: round(float(x.mean() / x.std() * 252 ** .5), 2); h = len(p) // 2
    return dict(trades=len(T), win=round(float((T.gross > 0).mean()), 3), gross_bps=round(float(T.gross.mean() * 1e4), 2), t_net=round(float(T.net.mean() / T.net.std() * len(T) ** .5), 2), sharpe=r(p), halves=[r(p[:h]), r(p[h:])], ret_ann=round(float(p.mean() * 252), 3), max_dd=round(float((eq - eq.cummax()).min()), 3), lev=round(float(T.lev.mean()), 1), by_year={int(y): round(float(g.sum()), 3) for y, g in p.groupby(p.index.year)})
def job(a):
    sym, ver = a; d = load(sym); s = signals(d, ver == "original", ver == "original"); out = {f"{b}bps": stats(d, trade(d, s, b)) for b in (0, 1, 5)}; rng = np.random.default_rng(7); T = trade(d, s, 1); q = len(T) / (s != 0).sum(); pl = []
    for _ in range(200):
        z = np.zeros(len(d), int); k = rng.choice(np.arange(60, len(d) - 1), int((s != 0).sum() * 1.0), replace=False); z[k] = rng.choice([1, -1], len(k)); pl.append(stats(d, trade(d, z, 1))["sharpe"])
    out["placebo_1bp"] = [round(float(np.quantile(pl, x)), 2) for x in (.05, .5, .95)]; out["beats"] = round(float(np.mean(np.array(pl) < out["1bps"]["sharpe"])), 2); out["bars"] = len(d); return a, out
if __name__ == "__main__":
    import lab
    with ProcessPoolExecutor(4) as ex: R_ = dict(ex.map(job, [(s, v) for v in ("breakout", "original") for s in ("QQQ", "SPY", "IWM")]))
    for (s, v), o in R_.items(): print(s, v, "bars", o["bars"], "placebo 5/50/95%", o["placebo_1bp"], "beats", o["beats"]); [print("   ", k, o[k]) for k in ("0bps", "1bps", "5bps")]
    for v in ("breakout", "original"):
        o = R_["QQQ", v]; n = lab.log_trial({"who": "head", "name": f"video-volume-profile-{v}-QQQ-15min", "hypothesis": "prices keep going after breaking a thin-volume price level (Kai's video)", "execution": "next 15-min open", "panel": "QQQ 15min 2018-2023",
            "sharpe": o["1bps"]["sharpe"], "sharpe_gross": o["0bps"]["sharpe"], "sharpe_halves": o["1bps"]["halves"], "detail": {f"{s}": R_[s, v] for s in ("QQQ", "SPY", "IWM")}}); print("logged", n)
