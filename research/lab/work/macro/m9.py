from sim import *
from m3 import slope
import m6; from m1 import win_eq
idx=CL.index; n,p=mclock(); n=n.to_numpy(); p=p.to_numpy()
u=lambda a,tv=.10:(tv/(RET[a].ewm(halflife=21,min_periods=42).std()*np.sqrt(252))).clip(upper=1.)
G=(slope>0).astype(float)
legs={'vol':m6.volbook(G,True,ratio=.5),'eq':pd.DataFrame({'SPY':(((n>=-4)&(n<=0))|(p<=2))*u('SPY')}),
 'dur':pd.DataFrame({'TLT':np.where((n>=-4)&(n<0),1.,np.where((n==0)|(p<=3),-.5,0.))*u('TLT')})}
def total(lg=legs):
    t=0
    for w in lg.values(): t=w.reindex(columns=['SVXY','VIXM','SPY','TLT']).fillna(0)+t
    return t
if __name__=='__main__':
    for lo,hi in (('2011-12-01','2015-12-31'),('2016-01-01',END)): run('m9-combined','M9 combined sleeve',total(),lo,hi)
    X=pd.DataFrame({k:sim(w).net for k,w in legs.items()}).loc['2011-12':]; print(X.corr().round(2))
