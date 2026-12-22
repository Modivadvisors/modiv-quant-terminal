"""Symmetric month-end rebalancing (M1 at three levels), flatness of M6, M3 on large events only."""
from t4 import *
from t1lib import drift_w, POL
H1 = "Funds trade back to target weights in the last 5 sessions: month-to-date losers beat winners"
wm1 = drift_w(d, POL, 0, 4); T("M1b-sleeves", wm1, H1)
SEC = "XLK XLF XLE XLV XLI XLP XLU XLY XLB".split(); T("M1b-sectors", drift_w(d, SEC, 0, 4), H1 + " (sector funds)")
g = (cf["tdom"] == 1).cumsum().to_numpy(); mtd = -res.groupby(g).cumsum() / vol
T("M1b-stocks-mtd", neutral(mtd, (st & (d.rank <= 500)) & a2["left"].between(0, 4).to_numpy()[:, None], q=0.2), H1 + " (single stocks)")
T("M1b-stocks-mtd-mid", neutral(mtd, (st & (d.rank <= 500)) & a2["left"].between(8, 12).to_numpy()[:, None], q=0.2), "placebo: same rule mid-month")
H = "M6 flatness"
T("M6c-q10", rule(-8, -4, -2, 0, q=0.1), H + ": 10% tails"); T("M6c-form4-6", rule(-6, -4, -2, 0), H + ": 3-session formation")
T("M6c-form4-10", rule(-9 if False else -9, -4, -2, 0), H + ": 6-session formation"); T("M6c-open", rule(-8, -4, -2, 0), H + ": trade at the open", "open")
m6 = rule(-8, -4, -2, 0); T("M1+M6", 0.5 * wm1 + 0.5 * m6, "Diagnostic: equal mix of the two month-end books")
import m3base as b
H3 = "Leveraged-ETF rebalancing at the close of t reverts from the next open; only large moves can pay the cost"
def ev(names, k, thr):
    z = R[names] / vol[names]; s = (-np.sign(z) * k / vol[names]).where((z.abs() > thr) & d.member[names], 0.0).fillna(0)
    s = (s / 400).clip(-0.25, 0.25); s = s.div(s.abs().sum(axis=1).clip(lower=1), axis=0); w = blank(d); w[names] = s; return w
Kc = b.K.clip(upper=5)
for thr in (1.5, 2.5):
    T(f"M3b-event-z{thr}", ev(b.U, Kc, thr), H3, "open"); T(f"M3b-placebo-z{thr}", ev(b.PL, 2.0, thr), "placebo: same rule, ETFs without large leveraged funds", "open")
