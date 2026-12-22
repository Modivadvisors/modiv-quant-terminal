from wf import *
d = load(); m = d.stocks & d.rank.le(600) & d.open.notna() & d.close.notna()
N, D = xs(d.gap, m), xs(d.intra, m)
sig = d.ret.rolling(63, min_periods=40).std().clip(lower=.005)
n, dd = (N/sig).clip(-5,5), (D/sig).clip(-5,5)
H = 5; y = xs(fwd_open(d,H), m, .3)/sig; y = y.clip(-8,8)
feats = lambda a,b: {f"{k}{h}": z(ew(v,h),m) for k,v in (("N",a),("D",b)) for h in (1,5,21)}
hyp = "Relay A: per-slot (night/day) kernels, walk-forward ridge on EWMAs hl 1/5/21, 5d horizon"
def run(name, a, b, k=5, mask=m, **kw):
    s, co = walk(feats(a,b), y, mask, H); print(name, "coef", (co.mean()*1e3).round(1).to_dict(), "last", (co.iloc[-1]*1e3).round(1).to_dict())
    return s, T(name, smooth(neutral(s, mask, q=.1), k), d, hyp, **kw)
s, r = run("relay-A-top600", n, dd)
rng = np.random.default_rng(1); sw = pd.DataFrame(rng.random(n.shape) < .5, n.index, n.columns)
run("relay-A3-placebo-swap", n.where(~sw, dd), dd.where(~sw, n))
c = ((d.ret.where(m).sub(d.ret.where(m).median(axis=1),axis=0))/sig).clip(-5,5)
s0, co = walk({f"C{h}": z(ew(c,h),m) for h in (1,5,21)}, y, m, H); print((co.mean()*1e3).round(1).to_dict())
T("relay-A-benchmark-close-to-close", smooth(neutral(s0,m,q=.1),5), d, "benchmark: same kernels on close-to-close returns, no clock")
