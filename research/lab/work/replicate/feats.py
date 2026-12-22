"""Point-in-time daily features (all oriented so that the PRIOR says higher = better). Everything on row t uses data <= close of t."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, numba as nb
F=np.float32
def roll(x,n,mp=None,how="mean"):
    r=pd.DataFrame(x).rolling(n,min_periods=mp or max(2,int(n*.6)))
    return getattr(r,how)().to_numpy(F)
@nb.njit(cache=True)
def top_vol_day(ret,shock,n):
    T,N=ret.shape; out=np.full((T,N),np.nan,np.float32)
    for j in range(N):
        for t in range(n,T):
            b=-1e9; v=np.nan
            for s in range(t-n+1,t+1):
                if shock[s,j]>b and ret[s,j]==ret[s,j]: b=shock[s,j]; v=ret[s,j]
            out[t,j]=v
    return out
@nb.njit(cache=True)
def levy(dx,dv,n):
    """signed area 1/2 sum(v dx - x dv) over the last n steps, scaled by sd(dx) sd(dv) n; >0 = volume moved first, price up (or price first, down)"""
    T,N=dx.shape; out=np.full((T,N),np.nan,np.float32)
    for j in range(N):
        for t in range(n,T):
            x=0.;v=0.;a=0.;sx=0.;sv=0.;m=0
            for s in range(t-n+1,t+1):
                p=dx[s,j];q=dv[s,j]
                if p==p and q==q:
                    a+=.5*(v*p-x*q); x+=p; v+=q; sx+=p*p; sv+=q*q; m+=1
            if m>=.7*n and sx>0 and sv>0: out[t,j]=a/np.sqrt(sx*sv)
    return out
def loadings(R,mask,t,win=252,k=10):
    X=R[max(0,t-win+1):t+1]; ok=mask[t]&(np.isfinite(X).mean(0)>.8)
    L=np.zeros((R.shape[1],k),F)
    if len(X)<120 or ok.sum()<200: return L,ok&False
    Y=np.nan_to_num(X[:,ok]); sd=Y.std(0)+1e-6; Y=np.clip(Y/sd,-5,5); Y=Y-Y.mean(0)
    w,U=np.linalg.eigh(Y@Y.T); U=U[:,-k:][:,::-1]            # time factors
    L[ok]=(Y.T@U)/np.sqrt(len(Y))*sd[:,None]*np.sqrt(252)     # return-scale loadings
    return L,ok
def build(d,k=10,step=21,start=None):
    cols=d.stocks.columns[d.stocks.any()]; g=lambda n:getattr(d,n)[cols].to_numpy()
    mask=d.stocks[cols].to_numpy(); o,h,l,c,v,vw,tr=(g(x) for x in("open","high","low","close","volume","vwap","trades"))
    ret,gap,intra=(g(x).astype(F) for x in("ret","gap","intra")); T,N=ret.shape
    Ls={}; res=np.full((T,N),np.nan,F); common=res.copy(); L=None
    for t in range(T):                                        # residual of day t uses loadings from <= t-1
        if L is not None:
            ok=np.isfinite(ret[t])&okL
            if ok.sum()>100:
                X=np.c_[np.ones(ok.sum()),L[ok]]; y=np.clip(ret[t,ok],-.3,.3); W=1/(sdL[ok]**2)
                b=np.linalg.lstsq(X*np.sqrt(W)[:,None],y*np.sqrt(W),rcond=None)[0]; res[t,ok]=ret[t,ok]-X@b; common[t,ok]=X@b
        if t%step==0 and t>=126:                              # phase fixed from the first row, so truncating the end cannot move it
            L,okL=loadings(ret,mask|(np.isfinite(ret)&(pd.DataFrame(mask).iloc[max(0,t-21):t+1].any().to_numpy())),t,k=k)
            sdL=np.nan_to_num(np.nanstd(ret[max(0,t-125):t+1],0),nan=.05); sdL=np.clip(sdL,.005,.2); Ls[t]=L
    x=np.where(np.isfinite(res),res,ret-np.nanmean(np.where(mask,ret,np.nan),1,keepdims=True)).astype(F); x=np.clip(x,-.5,.5)
    lv=np.log(np.where(v>0,v,np.nan)).astype(F); shock=lv-np.roll(roll(lv,63),1,0); shock[0]=np.nan
    ts=np.log(np.where(tr>0,v*vw/tr,np.nan)).astype(F); tss=ts-np.roll(roll(ts,63),1,0); tss[0]=np.nan
    sig=roll(x,63,40,"std"); lc=np.log(d.px[cols].to_numpy())
    lag=lambda a,n:np.vstack([np.full((n,N),np.nan,F),a[:-n]])
    S=lambda a,n:roll(a,n,how="mean")
    f={}
    f["rev1"]=-x; f["rev5"]=-S(x,5); f["rev21"]=-S(x,21)
    f["mom12"]=lag(lc,21)-lag(lc,252); f["mom6"]=lag(lc,21)-lag(lc,126); f["rmom"]=lag(S(x,231),21)/sig
    f["hi52"]=lc-roll(lc,252,126,"max"); f["ivol"]=-sig; f["max21"]=-roll(x,21,how="max"); f["skew"]=-roll(x,63,40,"skew")
    f["volshock"]=S(shock,5); f["hvday"]=top_vol_day(x,np.nan_to_num(shock,nan=-9.),63)/sig
    dg=gap-np.nanmean(np.where(mask,gap,np.nan),1,keepdims=True); di=intra-np.nanmean(np.where(mask,intra,np.nan),1,keepdims=True)
    f["tug63"]=S(di-dg,63); f["tug5"]=S(di-dg,5); f["gap1"]=-dg; f["intra1"]=-di
    cv=(c/vw-1).astype(F); f["cvwap1"]=-cv; f["cvwap5"]=-S(cv,5)
    f["illiq"]=S(np.abs(ret)/np.where(v>0,v*vw,np.nan),63).astype(F)*1e9
    f["tslvl"]=S(tss,5); f["tssigned"]=S(np.clip(x/sig,-5,5)*np.clip(tss,-2,2),21)
    f["volsigned"]=S(np.clip(x/sig,-5,5)*np.clip(shock,-2,2),21)
    f["levy21"]=levy(x,np.clip(np.nan_to_num(shock),-3,3),21); f["levy63"]=levy(x,np.clip(np.nan_to_num(shock),-3,3),63)
    f["seas"]=lag(S(x,21),231); f["volvol"]=-roll(shock,63,40,"std")
    clv=((2*c-h-l)/np.where(h>l,h-l,np.nan)).astype(F); f["clv5"]=-S(clv,5)
    q=lambda a:pd.DataFrame(np.where(mask,a,np.nan)).rank(axis=1,pct=True).to_numpy(F)
    f["revlow"]=f["rev5"]/sig*(1-q(f["volshock"])); 
    pos=S((x>0).astype(F),231); f["fip"]=np.sign(f["mom12"])*(2*lag(pos,21)-1)*q(np.abs(f["mom12"]))
    f["ar1"]=S(x*lag(x,1),63)/sig**2*x/sig
    # 21 sessions same direction of the common part: kept as raw peers' move that the stock has not followed
    f["lag5"]=S(common,5)/sig
    f={k:np.where(mask,a,np.nan).astype(F) for k,a in f.items()}
    r=d.rank[cols].to_numpy(); cost=np.where(r<=300,5.,np.where(r<=600,8.,np.where(r<=1000,12.,20.))).astype(F)/1e4
    g1=np.nan_to_num(gap); it=np.nan_to_num(intra)
    # lab convention: weight decided at t earns intra[t+1] + gap[t+2]
    fut=np.zeros((T,N),F); fut[:-1]=it[1:]; fut[:-2]+=g1[2:]
    trad=np.isfinite(o)&np.isfinite(c)
    return dict(cols=cols,idx=d.close.index,mask=mask,f=f,Ls=Ls,sig=np.where(np.isfinite(sig),sig,np.nan),cost=cost,fut=fut,trad=trad,x=x,rank=r)
