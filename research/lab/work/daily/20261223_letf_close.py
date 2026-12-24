"""Leveraged-ETF pressure inside the day. Theory, predictions and pass marks: notes/letf_close.md (written before the first run)."""
import glob
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import lab

CUT = pd.Timestamp("2020-04-01")  # ten funds went from 3x to 2x after the close of 2020-03-31
REDUCED = {"NUGT", "DUST", "JNUG", "JDST", "ERX", "ERY", "GUSH", "DRIP", "BRZU"}
LETF = {"SPY": {"SPXL": 3, "UPRO": 3, "SSO": 2, "SPXS": -3, "SPXU": -3, "SDS": -2, "SH": -1},
        "QQQ": {"TQQQ": 3, "QLD": 2, "SQQQ": -3, "QID": -2, "PSQ": -1},
        "IWM": {"TNA": 3, "UWM": 2, "TZA": -3, "TWM": -2, "RWM": -1},
        "SMH": {"SOXL": 3, "SOXS": -3, "USD": 2}, "XBI": {"LABU": 3, "LABD": -3}, "XLF": {"FAS": 3, "FAZ": -3},
        "XLK": {"TECL": 3, "TECS": -3}, "EEM": {"EDC": 3, "EDZ": -3}, "FXI": {"YINN": 3, "YANG": -3},
        "TLT": {"TMF": 3, "TMV": -3, "TBT": -2, "UBT": 2}, "KRE": {"DPST": 3}, "XLE": {"ERX": 3, "ERY": -3},
        "XOP": {"GUSH": 3, "DRIP": -3}, "GDX": {"NUGT": 3, "DUST": -3}, "GDXJ": {"JNUG": 3, "JDST": -3}, "EWZ": {"BRZU": 3}}
TREATED = ["GDX", "GDXJ", "XLE", "XOP", "EWZ"]
PLACEBO = ["XLP", "XLI", "XLU", "XLV", "EWJ", "HYG", "LQD"]
WHO, HYP = "daily", "Leveraged funds must trade A(L^2-L)r near the close: it pushes the underlying until 16:00 and reverts overnight"


def bars(names, days):
    """{(field, minute of the day the bar starts): day x symbol}, regular hours, development years only."""
    parts = []
    for f in sorted(glob.glob(str(lab.ROOT / "halfhour" / "*.parquet"))):
        x = pd.read_parquet(f, columns=["symbol", "ts", "open", "close", "volume"])
        x = x[x["symbol"].isin(names)]
        t = x["ts"].dt.tz_convert("America/New_York")
        parts.append(x.assign(date=t.dt.tz_localize(None).dt.normalize(), mi=t.dt.hour * 60 + t.dt.minute).drop(columns="ts"))
    if not parts:
        sys.exit("no half-hour bars yet: run mode=extra first")
    x = pd.concat(parts, ignore_index=True)
    x = x[x["date"].lt("2024-01-01") & x["date"].isin(days)].drop_duplicates(["symbol", "date", "mi"])
    out = {}
    for f, m in (("open", 570), ("close", 660), ("open", 720), ("close", 720), ("close", 870), ("open", 930), ("close", 930), ("volume", 930)):
        out[f, m] = x[x["mi"] == m].pivot(index="date", columns="symbol", values=f).reindex(index=days, columns=names).astype(float)
    return out


def stack(d, cut=True):
    """K = sum (L^2-L) x fund dollar volume / dollar volume of the underlying; both medians known the evening before."""
    adv, out = d.adv.ffill(limit=5), {}
    late = pd.Series(adv.index >= CUT, adv.index)
    for u, fs in LETF.items():
        if u not in adv:
            continue
        k = pd.Series(0.0, adv.index)
        for f, lev in fs.items():
            if f not in adv:
                continue
            now = pd.Series(float(lev), adv.index)
            if cut and f in REDUCED:
                now = now.mask(late, np.sign(lev) * 2.0)
            k += (now ** 2 - now) * adv[f].fillna(0)
        out[u] = (k / adv[u]).where(k > 0)
    return pd.DataFrame(out)


def ols(y, X, groups):
    """Least squares with errors clustered by date. Returns coefficients and t values."""
    XtX = np.linalg.pinv(X.T @ X)
    b = XtX @ (X.T @ y)
    e = y - X @ b
    s = pd.DataFrame(X * e[:, None]).groupby(groups).sum().to_numpy()
    return b, b / np.sqrt(np.clip(np.diag(XtX @ (s.T @ s) @ XtX), 1e-30, None))


def long(**frames):
    j = pd.concat({k: v.stack() for k, v in frames.items()}, axis=1).dropna()
    j.index.names = ["date", "sym"]
    return j.reset_index()


def slope(y, r, K):
    """b on K x r, with a separate slope on r and an intercept for every ETF. K is in units of its own mean."""
    j = long(y=y, r=r, f=(K / K.mean()) * r)
    D = pd.get_dummies(j["sym"], dtype=float)
    b, t = ols(j["y"].to_numpy(), np.column_stack([j["f"], D.mul(j["r"], axis=0), D]), j["date"].to_numpy())
    return {"b": float(b[0]), "t": float(t[0]), "n": len(j), "days": int(j["date"].nunique())}


def experiment(y, r, names):
    """Change of the slope on r after the leverage cut, treated minus the others. March-June 2020 left out."""
    j = long(y=y[names], r=r[names])
    j = j[(j["date"] < "2020-03-01") | (j["date"] >= "2020-07-01")]
    post, tr = (j["date"] >= CUT).astype(float), j["sym"].isin(TREATED).astype(float)
    D = pd.get_dummies(j["sym"], dtype=float)
    X = np.column_stack([tr * post * j["r"], post * j["r"], post, tr * post, D.mul(j["r"], axis=0), D])
    b, t = ols(j["y"].to_numpy(), X, j["date"].to_numpy())
    return {"change": float(b[0]), "t": float(t[0]), "others_change": float(b[1]), "n": len(j)}


def describe(name, res, looks=1):
    n = lab.log_trial({"who": WHO, "name": name, "hypothesis": HYP, "execution": "none", "descriptive": True, "sharpe": float("nan"), "looks": looks, **res})
    print(f"[trial {n}] {name}: " + ", ".join(f"{k} {v:.4g}" for k, v in res.items()), flush=True)


def trade(name, side, ret, d):
    """side = +1/-1/0 for one leg held once a day; ret = that leg's return. Two sides of cost each time."""
    side = side.where(ret.notna(), 0).fillna(0)
    w = side.clip(lower=0) * 0.25 + side.clip(upper=0) * 0.05
    w = w.div(w.abs().sum(axis=1).clip(lower=1), axis=0)
    gross = (w * ret.fillna(0)).sum(axis=1)
    cost = (2 * w.abs() * d.cost_bps[w.columns].fillna(20) / 1e4).sum(axis=1)
    s = pd.DataFrame({"gross": gross, "cost": cost, "net": gross - cost, "turnover": 2 * w.abs().sum(axis=1), "exposure": w.abs().sum(axis=1)})
    if not s["exposure"].gt(0).any():
        print(name, "no events")
        return None
    r = lab.summarize(s, d)
    ev = int(side.ne(0).sum().sum())
    n = lab.log_trial({"who": WHO, "name": name, "hypothesis": HYP, "execution": "half-hour", "panel": d.split, "events": ev, **r})
    print(f"[trial {n}] {name}: net {r['sharpe']:.2f} gross {r['sharpe_gross']:.2f} 2x {r['sharpe_2x_cost']:.2f} alpha t {r.get('alpha_t', np.nan):.1f} "
          f"breakeven {r['breakeven_bps']:.1f} bps, events {ev}, halves {r['sharpe_halves']}, gates {lab.gates(r) or 'PASS'}", flush=True)
    return r


def main(d=None):
    d = d or lab.load()
    days = d.close.index
    K = stack(d)
    names, plc = list(K.columns), [s for s in PLACEBO if s in d.close]
    B = bars(names + plc, days)
    v = B["volume", 930].get("SPY")
    full = (v > 0.3 * v.rolling(20, min_periods=5).median().shift(1)).to_numpy()  # shortened sessions have next to no 15:30 volume
    sig = d.ret[names + plc].rolling(63, min_periods=40).std().shift(1)
    first = 1 + d.gap[names + plc]

    def keep(x):
        return x[full]

    r15 = keep(first * B["close", 870] / B["open", 570] - 1)      # previous close to 15:00
    r11 = keep(first * B["close", 660] / B["open", 570] - 1)      # previous close to 11:30
    y1 = keep(B["close", 930] / B["open", 930] - 1)               # 15:30 to 16:00
    y0 = keep(B["close", 720] / B["open", 720] - 1)               # 12:00 to 12:30
    y2 = d.gap[names + plc].shift(-1)[full]                       # close to the next open: an outcome, never a signal
    K, sig = K[full], sig[full]
    print(f"{len(names)} underlyings, {int(full.sum())} full sessions; events with a stack, by ETF:")
    print((K.notna() & y1[names].notna()).sum().to_dict())
    print("mean stack before / after the cut:", {u: (round(float(K[u][:"2020-02"].mean()), 3), round(float(K[u]["2020-07":].mean()), 3)) for u in names})

    def z(x):
        return (x / sig)[names]

    late, noon, night = slope(z(y1), z(r15), K), slope(z(y0), z(r11), K), slope(z(y2), z(r15), K)
    describe("letf-close-D1-late-slope", late)
    describe("letf-close-P1-midday-placebo", noon)
    describe("letf-close-D2-overnight-slope", night)
    did = experiment(z(y1), z(r15), names)
    describe("letf-close-D3-leverage-cut", did)
    d1 = late["b"] > 0 and late["t"] > 2.5 and late["b"] > noon["b"]
    d2 = night["b"] < 0 and night["t"] < -2
    print("D1", "PASS" if d1 else "FAIL", "| D2", "PASS" if d2 else "FAIL", "| D3", "PASS" if did["t"] < -1.65 else "FAIL")
    if not d1:
        print("D1 failed: stop here, no trading rule (notes/letf_close.md, section 4)")
        return {"d1": d1, "d2": d2, "did": did, "late": late, "noon": noon, "night": night}
    big = K > K.expanding(126).median().shift(1)
    for k in (1.5, 1.0, 2.0):  # 1.5 is the rule; the others only show whether it is flat
        ev = np.sign(r15[names]).where((r15 / sig)[names].abs().gt(k) & big, 0)
        trade(f"letf-close-A-with-the-flow-{k}s", ev, y1[names], d)
        if d2:
            trade(f"letf-close-B-fade-overnight-{k}s", -ev, y2[names], d)
    ev = np.sign(r15[plc]).where((r15 / sig)[plc].abs().gt(1.5), 0)
    trade("letf-close-P2-no-leveraged-fund-A", ev, y1[plc], d)
    if d2:
        trade("letf-close-P2-no-leveraged-fund-B", -ev, y2[plc], d)
    return {"d1": d1, "d2": d2, "did": did, "late": late, "noon": noon, "night": night}


if __name__ == "__main__":
    main()
