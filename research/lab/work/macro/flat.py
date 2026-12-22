from sim import *; import m6; from m3 import vix,v3,slope
from lab import load
d=load()
w=m6.volbook((slope>0).astype(float),False)
print(pd.DataFrame({'ratio':vix/v3,'yo':OP['SVXY'],'yc':CL['SVXY'],'po':d.open['SVXY'],'pc':d.close['SVXY'],'w':w['SVXY']}).loc['2018-01-31':'2018-02-08'].round(3))
H='flatness of the VIX/VIX3M gate on SVXY (known idea, best sleeve so far)'
for th in (.90,.95,1.,1.05):
    g=((vix/v3)<th).astype(float)
    for lo,hi in (('2011-12-01','2015-12-31'),('2016-01-01',END)): run(f'flat-gate{th}',H,m6.volbook(g,False),lo,hi)
for lo,hi in (('2011-12-01','2015-12-31'),('2016-01-01',END)): run('flat-gate1.0-lag1',H,w.shift(1).fillna(0),lo,hi)
# matched-beta benchmark: SPY gated the same way, and SPY scaled to the same vol
g=(slope>0).astype(float); s=sim(w).net.loc['2011-12':]
for nm,x in {'SPY gated':g*RET['SPY'].shift(-1),'SPY':RET['SPY'].shift(-1)}.items():
    x=x.shift(1).loc['2011-12':]; print(nm,'SR',round(x.mean()/x.std()*15.87,2),'corr with sleeve',round(x.corr(s),2))
