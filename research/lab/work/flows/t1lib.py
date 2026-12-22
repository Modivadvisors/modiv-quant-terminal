from fl import *
POL = "SPY IWM EFA EEM VNQ TLT IEF LQD HYG".split(); NON = "GLD SLV USO UNG UUP FXE".split()
def drift_sig(d, names, anchor=0):
    """Demand pressure per sleeve at close t: month-to-date shortfall versus the policy portfolio, in sigma, dollar neutral."""
    r = d.ret[names]; idx = r.index; cf = cal_frame(idx); g = (cf["tdom"] == 1 + anchor).cumsum()
    c = np.log1p(r.fillna(0)).groupby(g).cumsum(); f = -c.sub(c.mean(axis=1), axis=0); vol = r.rolling(63, min_periods=40).std()
    z = f / vol; z = z.sub(z.mean(axis=1), axis=0); return z, vol
def drift_w(d, names, lo, hi, after=0, scale=True):
    z, vol = drift_sig(d, names); idx = z.index
    pos = z / vol; pos = pos.sub(pos.mean(axis=1), axis=0)
    pos = pos.div(pos.abs().sum(axis=1), axis=0).fillna(0) if scale else pos
    a = cal_ahead(idx, 2)
    if after:   # signal of the last session of the previous month, held for the return of session number `after`
        last = pos.where(cal_frame(idx)["left"] == 0).ffill(limit=12)
        pos = -last if after >= 2 else -pos          # after=1 can only use the signal one day early
        on = a["tdom"] == after
    else: on = a["left"].between(lo, hi)
    w = blank(d); w[names] = pos.where(on, 0.0).fillna(0); return w
