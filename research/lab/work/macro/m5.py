from sim import *
import sim, sys as _s; _s.path.insert(0,'/home/user/modiv-quant-terminal/engine')
from m3 import vix,v3
p=O/'ewc.parquet'
if not p.exists():
    from quant.data.yahoo import download_daily
    x=download_daily(['EWC'],'1996-01-01','2024-01-01'); pd.concat({k:x[k]['EWC'] for k in ('open','close')},axis=1).loc[:END].to_parquet(p)
e=pd.read_parquet(p).reindex(CL.index); OP['EWC']=e['open']; CL['EWC']=e['close']; RET['EWC']=CL['EWC']/CL['EWC'].shift(1)-1; GAP['EWC']=OP['EWC']/CL['EWC'].shift(1)-1; INTRA['EWC']=CL['EWC']/OP['EWC']-1
A=['SPY','EFA','EWC','IEF','TLT','GLD']; R=RET[A].loc['2004-11-20':].fillna(0); idx=CL.index
me=pd.Series(idx.to_period('M'),idx); first=(me!=me.shift(1))
def monthly(w): return w.where(first,np.nan).ffill().fillna(0)
iv=1/RET[A].rolling(63).std(); iv=iv.where(CL['GLD'].notna().rolling(63).sum()>=63); ivp=monthly((iv.div(iv.sum(axis=1),axis=0)).clip(upper=.25))
def erc(S,n=200):
    w=1/np.sqrt(np.diag(S)); 
    for _ in range(n): w=np.sqrt(w/(S@w)*w.mean()/1.0)*1; w/=w.sum()
    return w
def filt(hlv=63,hlc=126,prior=63):
    X=R.to_numpy(); n=len(A); lv,lc=.5**(1/hlv),.5**(1/hlc); v=np.full(n,1e-4); C=np.eye(n)*prior; N=float(prior); out=pd.DataFrame(np.nan,R.index,A)
    f=first.reindex(R.index).to_numpy()
    for i,x in enumerate(X):
        z=x/np.sqrt(v); v=lv*v+(1-lv)*x*x; C=lc*C+(1-lc)*0+np.outer(z,z); C+= (1-lc)*prior*np.eye(n)
        if f[i] and i>126:
            d=np.sqrt(np.diag(C)); P=C/np.outer(d,d); s=np.sqrt(v); out.iloc[i]=erc(P*np.outer(s,s))
    return out.reindex(idx).ffill(limit=31).clip(upper=.25).fillna(0)
ercw=filt()
c=CL['SPY']; rv=RET['SPY'].rolling(20).std()*np.sqrt(252); cr=(CL['HYG']/CL['IEF'])
fear=(vix>25).astype(int)+(vix/v3>1).astype(int); real=(c<c.rolling(200).mean()).astype(int)+(CL['EWC']<CL['EWC'].rolling(200).mean()).astype(int)+(rv>.25).astype(int)+((cr<cr.rolling(50).mean())&cr.notna()).astype(int)
def lab6(v,off,on_ok): return pd.Series(np.where(v>=off,.4,np.where((v<=1)&on_ok,1.,.75)),idx)
B=lab6(fear+real,3,(c>=c.rolling(200).mean())&(vix<18)); Dd=lab6(real,2,c>=c.rolling(200).mean())
def vt(w):
    r=(w.shift(1)*RET[A].fillna(0)).sum(axis=1).where(w.shift(1).abs().sum(axis=1)>0); s=r.ewm(halflife=21,min_periods=42).std()*np.sqrt(252); return ((s.expanding(252).median()/s).clip(upper=1.)).where(s>0).fillna(1.)
def pre(s,st=.1):
    o=[];cur=np.nan
    for t in s: cur=t if (cur!=cur or abs(t-cur)>st) else cur; o.append(cur)
    return pd.Series(o,s.index)
sixty=monthly(pd.DataFrame({'SPY':.6,'IEF':.4},idx))
books={'ivp':ivp,'ivp-regimeB':ivp.mul(B,axis=0),'ivp-voltargetC':ivp.mul(pre(vt(ivp)),axis=0),'ivp-realvotesD':ivp.mul(Dd,axis=0),'erc-bayes':ercw,'erc-bayes-regimeB':ercw.mul(B,axis=0),'erc-bayes-voltarget':ercw.mul(pre(vt(ercw)),axis=0),'60-40':sixty}
if __name__=='__main__':
    H='M5 hedge selection and regime audit'; rf=pd.read_parquet(O/'fred.parquet')['DFF'].reindex(idx).ffill()/100/252; keep={}
    for k,w in books.items():
        for lo,hi in (('2006-01-01','2015-12-31'),('2016-01-01',END)):
            s,r=run('m5-'+k,H,w,lo,hi); x=s.net-rf*s.exposure; eq=(1+s.net).cumprod(); keep[k,lo[:4]]=s.net
            y=s.net[s.index.year==2022]; print(f"      excess-of-cash SR {x.mean()/x.std()*15.87:.2f}  2022 {((1+y).prod()-1) if len(y) else np.nan:.1%} avg exp {s.exposure.mean():.2f}")
    # paired block bootstrap of SR differences vs ivp
    rng=np.random.default_rng(0)
    for a in ('ivp-regimeB','ivp-voltargetC','ivp-realvotesD','erc-bayes'):
        X=pd.concat([pd.concat([keep[a,y],keep['ivp',y]],axis=1) for y in ('2006','2016')]).to_numpy(); n=len(X); d=[]
        for _ in range(1000):
            st=rng.integers(0,n-63,n//63); z=np.concatenate([X[i:i+63] for i in st]); m=z.mean(0)/z.std(0)*15.87; d.append(m[0]-m[1])
        print(a,'SR diff vs ivp 2006-23, 5/50/95%:',np.percentile(d,[5,50,95]).round(2))
