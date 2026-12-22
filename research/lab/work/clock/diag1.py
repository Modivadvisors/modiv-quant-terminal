from wf import *
d = load(); hyp="descriptive: slot kernels x abnormal volume x VWAP distance, stocks top 600"
m = d.stocks & d.rank.le(600) & d.open.notna() & d.close.notna()
N, D = xs(d.gap, m), xs(d.intra, m); sig = d.ret.rolling(63, min_periods=40).std().clip(lower=.005)
n, dd = (N/sig).clip(-5,5), (D/sig).clip(-5,5)
v = np.log(d.volume/d.volume.shift(1).rolling(21, min_periods=15).median()); v = v.where(np.isfinite(v)); va = v.sub(v.where(m).median(axis=1),axis=0).clip(-1.5,1.5)
vw = xs(np.log(d.close/d.vwap), m)/sig
sets = {"slots": {"N1":n, "N5":ew(n,3),"N21":ew(n,21),"D1":dd,"D5":ew(dd,3),"D21":ew(dd,21)},
 "volume": {"N1":n,"D1":dd,"N1xv":n*va,"D1xv":dd*va,"v":va},
 "volume5": {"N5":ew(n,3),"D5":ew(dd,3),"N5xv":ew(n*va,3),"D5xv":ew(dd*va,3),"v5":ew(va,3)},
 "vwap": {"D1":dd,"C-VW1":vw,"D5":ew(dd,3),"C-VW5":ew(vw,3)},
 "tug": {"N21":ew(n,21),"D21":ew(dd,21),"freq(N>0>D)":ew(((n>0)&(dd<0)).astype(float).where(m),21),"freq(N<0<D)":ew(((n<0)&(dd>0)).astype(float).where(m),21)}}
out={}
for H in (1,5,21):
    y = xs(fwd_open(d,H), m, .5)
    for k,f in sets.items():
        t = fm({a:z(b,m) for a,b in f.items()}, y, m, H+2); out[f"{k}|H{H}"]=t.to_dict("index"); print(H,k); print(t.to_string())
desc("diag-slot-volume-vwap", hyp, out)
desc("diag-slot-IC-first-session", "36 rank ICs of night/day slots at 6 lags printed in the first session (old panel), logged late", {})
