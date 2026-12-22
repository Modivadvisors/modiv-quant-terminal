"""The six frozen sleeves of notes/combination.md. ``base`` shifts the rank limits (0 = dev, 1000 = unseen stocks)."""
import os
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import sys, warnings; warnings.filterwarnings("ignore")
from pathlib import Path
W = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(W.parent), str(W / "flows"), str(W / "info"), str(W / "network")]
import numpy as np, pandas as pd
from lab import neutral, simulate, sharpe
from fl import cal_frame, cal_ahead
from feat import eta_frame, common_block, event_weights
from net import residuals, rank_fast
POL = "SPY IWM EFA EEM VNQ TLT IEF LQD HYG".split()

def month_end_stocks(d, base):
    """Trial 236's score and tails; holds sessions T-2..T, entered at the open of T-2 (weights at t trade in session t+1)."""
    R, st = d.ret, d.stocks; idx = R.index; vol = R.rolling(63, min_periods=40).std()
    res = R.sub(R.where(st).mean(axis=1), axis=0).fillna(0); left = cal_frame(idx)["left"]
    form = left.between(4, 8); g = (form & ~form.shift(1, fill_value=False)).cumsum()
    z = -(res.mul(form.astype(float), axis=0).groupby(g.to_numpy()).cumsum()) / vol
    m = st & (d.rank > base) & (d.rank <= base + 500)
    return neutral(z, m & cal_ahead(idx, 1)["left"].between(0, 2).to_numpy()[:, None], q=0.2)

def month_end_policy(R):
    """Trial 261: month-to-date shortfall of nine policy sleeves, held over the last five sessions."""
    r = R[POL]; idx = r.index; g = (cal_frame(idx)["tdom"] == 1).cumsum()
    c = np.log1p(r.fillna(0)).groupby(g).cumsum(); f = -c.sub(c.mean(axis=1), axis=0); vol = r.rolling(63, min_periods=40).std()
    z = f / vol; z = z.sub(z.mean(axis=1), axis=0); p = z / vol; p = p.sub(p.mean(axis=1), axis=0)
    p = p.div(p.abs().sum(axis=1), axis=0).fillna(0)
    return p.where(cal_ahead(idx, 1)["left"].between(0, 4), 0.0).fillna(0)

def eta(d, base):
    m = d.stocks; e = eta_frame(d)[0].where(m); s = e.ewm(halflife=10, min_periods=10, ignore_na=True).mean().where(m)
    return neutral(s, m & (d.rank > base) & (d.rank <= base + 300))

def block_day(d, base):
    m = d.stocks; r = d.ret.sub(d.ret.where(m).mean(axis=1), axis=0); z = r / d.ret.rolling(63, min_periods=40).std().shift(1)
    return event_weights(d, -z, common_block(d) > .25, 1, mask=m & (d.rank > base) & (d.rank <= base + 600), q=.1)

def scarce_reversal(d):
    stk = d.stocks.to_numpy()
    (e,), *_ = residuals(d.ret.to_numpy("float32"), stk, d.adv.to_numpy("float32"), k=15, step=5, parts=[])
    sg = pd.DataFrame(e).clip(-.25, .25).rolling(63, min_periods=40).std().shift(1).to_numpy("float32")
    s5 = -pd.DataFrame(np.clip(e / sg, -5, 5)).rolling(5, min_periods=4).sum().to_numpy("float32"); ok = np.isfinite(s5)
    x = pd.DataFrame(rank_fast(s5, ok)).ewm(span=3).mean().where(ok).to_numpy()
    w = neutral(pd.DataFrame(x, d.close.index, d.close.columns).fillna(0.0).where(ok), d.stocks & ok, q=0.1)
    disp = pd.Series(np.nanstd(np.clip(e, -.25, .25), 1), d.close.index).rolling(10).mean()
    return w.mul((disp / disp.rolling(252, min_periods=126).median() - 1).clip(0, 1).fillna(0), axis=0)

def blend(w, d, total=0.02, n=6):
    """Equal risk from each sleeve's own past (252 sessions, at least 126), summed, gross capped at 1."""
    out = 0.0
    for k, x in w.items():
        x = x.reindex(index=d.close.index, columns=d.close.columns).fillna(0.0)
        s = simulate(x, d); g = s["gross"].where(s["exposure"].gt(0).cummax())
        sd = g.rolling(252, min_periods=126).std() * np.sqrt(252)
        out = out + x.mul((total / np.sqrt(n) / sd).replace(np.inf, np.nan).fillna(0), axis=0)
    return out.mul(1 / out.abs().sum(axis=1).clip(lower=1), axis=0)
