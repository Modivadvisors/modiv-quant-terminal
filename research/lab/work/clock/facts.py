from common import *
d = load(); m = d.stocks & d.rank.le(600)
print(d.close.shape, d.close.index[[0,-1]], m.sum(axis=1).iloc[200::300].tolist())
# data sanity
print("|gap|>30%", (d.gap.where(m).abs()>.3).sum().sum(), "|intra|>30%", (d.intra.where(m).abs()>.3).sum().sum(),
      "vwap outside [l,h]", ((d.vwap>d.high*1.001)|(d.vwap<d.low*0.999)).where(m, False).to_numpy().mean(), "open outside", ((d.open>d.high*1.001)|(d.open<d.low*.999)).where(m,False).to_numpy().sum())
N, D = xs(d.gap, m), xs(d.intra, m)
print("var share night", float(N.var().mean()/(N.var().mean()+D.var().mean())))
# Fama-MacBeth style rank autocorrelations: signal slot -> future slot at lag (descriptive, logged as one row below)
def ic(a, b): return a.rank(axis=1).corrwith(b.rank(axis=1), axis=1)
rows=[]
for sn, s in (("N",N),("D",D)):
    for lag in (1,2,3,5,10,21):
        for tn, t in (("N",N),("D",D),("CC",xs(d.ret,m))):
            c = ic(s.shift(lag), t); rows.append((sn, lag, tn, c.mean()*100, c.mean()/c.std()*np.sqrt(c.count())))
t = pd.DataFrame(rows, columns=["sig","lag","target","ic%","t"]).set_index(["sig","lag","target"]).unstack().round(2); print(t)
h="Lou-Polk-Skouras replication: "
s = ew(N,21)
T("fact-LPS-night-by-night", neutral(s,m,q=.1), d, h+"past-month night winners win at night", "overnight")
T("fact-LPS-night-by-day", neutral(s,m,q=.1), d, h+"past-month night winners lose by day", "intraday")
T("fact-LPS-day-by-day", neutral(ew(D,21),m,q=.1), d, h+"past-month day winners win by day", "intraday")
T("fact-LPS-day-by-night", neutral(ew(D,21),m,q=.1), d, h+"past-month day winners lose at night", "overnight")
