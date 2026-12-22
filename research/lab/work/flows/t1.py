"""First pre-registered pass: M1 (policy drift), M2 (ghost flow), with placebos."""
from fl import *
d = load(); idx = d.close.index; R = d.ret
print(len(idx), idx[0], idx[-1], "calendar mismatch:", len(idx.symmetric_difference(CAL[(CAL >= idx[0]) & (CAL <= idx[-1])])))
POL = [s for s in "SPY IWM EFA EEM VNQ TLT IEF LQD HYG".split() if s in R]; NON = [s for s in "GLD SLV USO UNG UUP FXE".split() if s in R]
print(POL, NON)

def drift_w(names, lo, hi, anchor=0, sign=1.0):
    """At close t: position for the close t+1 -> close t+2 return, i.e. session t+2 has `left` in [lo,hi]."""
    r = R[names]; cf = cal_frame(idx); a2 = cal_ahead(idx, 2)
    start = (cf["tdom"] == 1 + anchor)  # reset of the portfolio at the previous month end (or the shifted date)
    g = start.cumsum(); cum = (np.log1p(r.fillna(0))).groupby(g).cumsum()
    f = -(cum.sub(cum.mean(axis=1), axis=0)); vol = r.rolling(63, min_periods=40).std()
    z = f / vol; z = z.sub(z.mean(axis=1), axis=0)          # impact is in units of sigma, eq. (1)
    pos = (z / vol); pos = pos.sub(pos.mean(axis=1), axis=0)
    pos = pos.div(pos.abs().sum(axis=1), axis=0).fillna(0) * sign
    on = a2["left"].between(lo, hi)
    w = blank(d); w[names] = pos.where(on, 0.0); return w

H1 = "Policy portfolios sell month-to-date winners and buy losers among their sleeves in the last 5 sessions"
test("M1-drift-monthend", drift_w(POL, 0, 4), d, "flows", H1, "close")
test("M1-placebo-midmonth", drift_w(POL, 8, 12), d, "flows", "placebo: same rule mid-month, no effect expected", "close")
test("M1-placebo-nonpolicy", drift_w(NON, 0, 4), d, "flows", "placebo: assets outside policy portfolios, none expected", "close")
SB = ["SPY", "IEF"]
test("M1-stockbond-monthend", drift_w(SB, 0, 4), d, "flows", H1 + " (SPY vs IEF only; Harvey et al. calendar signal)", "close")

def ghost(sym, Ls):
    r2 = R[sym] ** 2; g = 0
    for L in Ls:
        s2 = r2.rolling(L).mean()
        g = g + (r2.shift(L - 2) / s2 - 1) / (2 * L)        # the return leaving the window at t+2, eq. (2)
    return g / len(Ls)
def ghost_w(sym, Ls):
    g = ghost(sym, Ls); w = blank(d); w[sym] = (g * 10).clip(-1, 1).fillna(0); return w
H2 = "A big old return leaving a used volatility window forces vol-control funds to buy the next day"
for sym in ["SPY", "GLD"]:
    for tag, Ls in {"used20": [20, 21, 22], "used60": [60, 61, 62, 63], "placebo30": [28, 30, 32], "placebo50": [47, 50, 53],
                    "placebo75": [72, 75, 78]}.items():
        if sym == "GLD" and tag not in ("used20", "used60"): continue
        test(f"M2-ghost-{sym}-{tag}", ghost_w(sym, Ls), d, "flows", H2 if sym == "SPY" and "used" in tag else "placebo: " + H2, "close")
