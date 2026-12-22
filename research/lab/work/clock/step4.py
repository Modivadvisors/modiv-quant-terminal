from wf import *
d = load(); U=[s for s in "SPY QQQ IWM DIA EFA EEM XLF XLE XLK XLV XLI XLU XLY XLP XLB SMH XBI KRE XHB XRT".split() if s in d.close.columns]
sg = d.ret[U].rolling(126,min_periods=80).std().shift(1)*np.sqrt(5)
zD = d.intra[U].rolling(5).sum()/(d.intra[U].rolling(252,min_periods=120).std().shift(1)*np.sqrt(5)); zN = d.gap[U].rolling(5).sum()/(d.gap[U].rolling(252,min_periods=120).std().shift(1)*np.sqrt(5))
def wt(c, k=5): return smooth((c.astype(float)/len(U)),k)
print(len(U),"share of days on",float((zD<-1).to_numpy().mean()))
T("I-day-selling-bounce", wt(zD<-1), d, "5-day fall made in the day session is forced flow and bounces; 20 equity ETFs, long only")
T("I-placebo-night-selling", wt(zN<-1), d, "placebo: 5-day fall made overnight is news and does not bounce")
mk = d.member[U] & d.rank[U].le(1000)
rel = zD.sub(zD.median(axis=1),axis=0)
T("I-etf-neutral-day-reversal", smooth(neutral(-rel, mk, q=.25),5), d, "relative version: ETFs with the weakest day sessions beat the strongest over 5 days")
