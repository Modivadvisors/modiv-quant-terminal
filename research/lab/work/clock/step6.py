exec(open('step4.py').read().split('T("I-day')[0])
def zz(U):
    f=lambda x: x[U].rolling(5).sum()/(x[U].rolling(252,min_periods=120).std().shift(1)*np.sqrt(5)); return f(d.intra),f(d.gap)
A=[s for s in "FXI EWJ EWY EWT EWH EWA INDA MCHI KWEB ASHR EWS EPI DXJ VWO IEMG AAXJ".split() if s in d.close.columns]; a,b=zz(A); print(A)
cnt=len(A); T("I2-asia-country-ETFs", smooth(((a<-1)&(b>0)).astype(float)/cnt,10), d, "(a) US day session of Asian/EM baskets is pure US flow: same bounce, hold 10")
ls=lambda t: ((zD<-t)&(zN>0)).astype(float)-((zN<-t)&(zD>0)).astype(float)
T("I3-disagreement-LS", wt(ls(1),10), d, "(b) long day-sold/night-bought, short night-sold/day-bought, hold 10")
for t in (.75,1.25): T(f"I2-hold10-thr{t}", wt((zD<-t)&(zN>0),10), d, "(c) threshold flatness")
