"""M6 cash-raising footprint: rerun on the rebuilt panel and try to break it."""
from fl import *
d = load(); idx = d.close.index; R = d.ret; st = d.stocks; vol = R.rolling(63, min_periods=40).std()
cf = cal_frame(idx); a2 = cal_ahead(idx, 2); res = R.sub(R.where(st).mean(axis=1), axis=0).fillna(0)
MKT = d.ret["SPY"]
# signed clock: 0 = last session of the month, -k = k sessions before it, +k = k-th session of the next month
def clock(c, pivot=10): return (-c["left"]).where(c["left"] < c["n"] - pivot, c["tdom"])
k0, k2 = clock(cf), clock(a2)
def score(f_lo, f_hi, clk=None):
    """Residual return over the formation sessions [f_lo, f_hi] on the clock, in sigma; frozen afterwards."""
    c = k0 if clk is None else clk; form = c.between(f_lo, f_hi); g = (form & ~form.shift(1, fill_value=False)).cumsum()
    return -(res.mul(form.astype(float), axis=0).groupby(g.to_numpy()).cumsum()) / vol
def rule(f_lo, f_hi, h_lo, h_hi, ranks=(1, 500), q=0.2):
    m = st & (d.rank >= ranks[0]) & (d.rank <= ranks[1]); on = k2.between(h_lo, h_hi).to_numpy()
    return neutral(score(f_lo, f_hi), m & on[:, None], q=q)
def slide(s):
    """The base rule moved s sessions earlier, counted from the month end by `left` alone."""
    form = cf["left"].between(4 + s, 8 + s); g = (form & ~form.shift(1, fill_value=False)).cumsum()
    z = -(res.mul(form.astype(float), axis=0).groupby(g.to_numpy()).cumsum()) / vol
    return neutral(z, (st & (d.rank <= 500)) & a2["left"].between(s, 2 + s).to_numpy()[:, None], q=0.2)
def T(n, w, h, ex="close"):
    r = test(n, w, d, "flows", h, ex); return r
if __name__ == "__main__":
    H = "Stocks sold just before the settlement deadline to raise month-end cash rebound once the deadline has passed"
    T("M6b-base", rule(-8, -4, -2, 0), H)
    for s in (3, 6, 9, 12): T(f"M6b-slide-{s}", slide(s), f"placebo: the whole rule {s} sessions earlier in the month")
    old = idx < pd.Timestamp("2017-09-05"); m = st & (d.rank <= 500)
    sc = score(-8, -3).where(np.broadcast_to(old[:, None], R.shape)[:, :], score(-7, -2)) if False else None
    a, b = rule(-7, -3, -1, 0), rule(-6, -2, 0, 1)     # sell by T-S; tradable from the next close
    T("M6b-settlement", pd.DataFrame(np.where(old[:, None], a, b), idx, R.columns), H + " (deadline from the settlement rule)")
    T("M6b-hold-to-T+3", rule(-8, -4, -2, 3), H + "; held through the payment inflow")
    T("M6b-ranks1-200", rule(-8, -4, -2, 0, (1, 200)), H + "; liquidity bucket")
    T("M6b-ranks501-1000", rule(-8, -4, -2, 0, (501, 1000)), H + "; liquidity bucket")
    base = rule(-8, -4, -2, 0); u = m.div(m.sum(axis=1), axis=0).fillna(0); on = base.abs().sum(axis=1).gt(0).astype(float)
    T("M6b-losers-leg", base.clip(lower=0) - u.mul(0.5 * on, axis=0), H + "; long losers against the equal-weight universe")
    T("M6b-winners-leg", base.clip(upper=0) + u.mul(0.5 * on, axis=0), "short winners against the equal-weight universe: should be weak if selling is forced")
