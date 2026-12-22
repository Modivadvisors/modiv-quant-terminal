from sim import *
from m3 import vix,v3,slope
idx=CL.index; rs=RET['SPY']
k=pd.Series(idx.dayofweek,idx)
def hold(w,chg): return w.where((k.diff()<0)|chg,np.nan).ffill().fillna(0)
def volbook(gate,mid=True,tv=.10,ratio=1.,hl=63):
    a,b=RET['SVXY'],RET['VIXM']; sd=a.ewm(halflife=21,min_periods=42).std()*np.sqrt(252); x=(tv/sd).clip(upper=.25)*gate
    w=pd.DataFrame({'SVXY':x})
    if mid: be=-(a.ewm(halflife=hl,min_periods=60).cov(b)/b.ewm(halflife=hl,min_periods=60).var()); w['VIXM']=(x*be*ratio).clip(0,.25)
    return hold(w.fillna(0),gate.diff().fillna(0)!=0)
if __name__=='__main__':
    G=(slope>0).astype(float); one=pd.Series(1.,idx); H='M6 insurance premium by horizon'
    for nm,g in (('gate',G),('always',one),('reverse-gate',1-G)):
        for m in (True,False):
            for lo,hi in (('2011-12-01','2015-12-31'),('2016-01-01',END)): run(f"m6-{nm}-{'mid' if m else 'nohedge'}",H,volbook(g,m),lo,hi)
    for rt in (.5,.75,1.25):
        for lo,hi in (('2011-12-01','2015-12-31'),('2016-01-01',END)): run(f'm6-gate-mid-ratio{rt}',H,volbook(G,True,ratio=rt),lo,hi)
    # flow composite
    n,p=mclock(); n=n.to_numpy(); p=p.to_numpy()
    vol=lambda a:(RET[a].ewm(halflife=21,min_periods=42).std()*np.sqrt(252))
    u=lambda a:(.10/vol(a)).clip(upper=1.)
    L1=pd.DataFrame({'SPY':(((n>=-4)&(n<=0))|(p<=2))*u('SPY')})
    L2=pd.DataFrame({'TLT':np.where((n>=-4)&(n<0),1.,np.where((n==0)|(p<=3),-.5,0.))*u('TLT')})
    ms=pd.Series(idx.to_period('M'),idx); mtd=lambda a:CL[a]/CL[a].shift(1).groupby(ms).transform('first')-1
    d=np.sign(mtd('SPY')-mtd('TLT')).where(n==-5).groupby(ms).ffill().fillna(0)*((n>=-5)&(n<0))
    L3=pd.DataFrame({'TLT':d*u('TLT')/2,'SPY':-d*u('SPY')/2})
    legs={'L1eq':L1,'L2dur':L2,'L3reb':L3}; tot=sum(x.reindex(columns=['SPY','TLT']).fillna(0) for x in legs.values())/1.5; legs['composite']=tot
    for nm,w in legs.items():
        for lo,hi in (('2003-01-01','2015-12-31'),('2016-01-01',END)): run(f'm7-{nm}','M7 flow composite',w.fillna(0),lo,hi)
