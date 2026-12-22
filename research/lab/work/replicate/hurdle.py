from wf import *; import numba as nb
from lab import load,test,gates,log_trial
H=10; F=np.float32; mask=D["mask"]; T,N=mask.shape; sig=np.clip(D["sig"],.008,.10); f=D["f"]; x=D["x"]
def design():
    mk=np.nanmean(np.where(mask,np.abs(x),np.nan),1); base=pd.Series(mk); disp=np.log(base/base.rolling(252,min_periods=100).median()).to_numpy()
    d=load(); spy=d.ret["SPY"]; v=np.log(spy.rolling(10).std()*252**.5/.15).to_numpy()
    c=lambda a,b=5:np.clip(a,-b,b)
    rv={"r1":c(f["rev1"]/sig),"r5":c(f["rev5"]*5**.5/sig),"r21":c(f["rev21"]*21**.5/sig),"i1":c(f["intra1"]/sig),"vw":c(f["cvwap1"]/sig*2),"clv":f["clv5"]}
    vs=c(f["volshock"],2); sh=pd.DataFrame(D["rank"]).to_numpy()/500-3; X={}
    for k,a in rv.items():
        X[k]=a; X[k+"_v"]=a*v[:,None]
        if k in("r1","r5"): X[k+"_abs"]=a*np.abs(a)/3; X[k+"_vs"]=a*vs; X[k+"_disp"]=a*disp[:,None]; X[k+"_liq"]=a*sh
    X["lag5"]=c(f["lag5"]); X["rmom"]=c(f["rmom"]*15); X["volshock"]=vs
    names=list(X); return names,np.stack([np.nan_to_num(np.where(mask,X[k],0)).astype(F) for k in names],2)
def target():
    """H-day forward factor-residual open-to-open return, in daily sigmas"""
    Y=np.zeros((T,N),F); fu=D["fut"]; Rf=np.zeros((T,N),F)
    ms=sorted(D["Ls"]); 
    for t in range(252,T-1):
        m=max(s for s in ms if s<=t); L=D["Ls"][m]; a=np.flatnonzero((np.abs(L).sum(1)>0)&np.isfinite(sig[t]))
        Xx=np.c_[np.ones(len(a)),L[a]]; w=1/sig[t,a]; b=np.linalg.lstsq(Xx*w[:,None],np.clip(fu[t,a],-.3,.3)*w,rcond=None)[0]; Rf[t,a]=fu[t,a]-Xx@b
    cs=np.vstack([np.zeros((1,N)),np.cumsum(Rf,0,dtype=np.float64)]); Y[:T-H]=cs[H:T]-cs[:T-H]
    return np.clip(np.nan_to_num(Y/sig),-15,15).astype(F)
def ridge(X,Y,lam=.01,refit=63,t0=T0):
    p=X.shape[2]; A=np.zeros((T,p,p)); B=np.zeros((T,p)); n=np.zeros(T); E=np.full((T,N),np.nan,F); co=[]
    for t in range(START,T):
        a=mask[t]&np.isfinite(sig[t]); Z=X[t,a].astype(float); A[t]=Z.T@Z; B[t]=Z.T@Y[t,a]; n[t]=a.sum()
    for s in range(t0,T,refit):
        tr=slice(START,s-H-1); G=A[tr].sum(0); b=np.linalg.solve(G+lam*np.diag(np.diag(G))+1e-6*np.eye(p),B[tr].sum(0)); co.append(b)
        for t in range(s,min(T,s+refit)): E[t]=(X[t]@b.astype(F))*sig[t]
    return np.where(mask,E,np.nan),np.array(co)
@nb.njit
def policy(E,sg,cost,mask,h,hold,unit,cap,gmax):
    T,N=E.shape; W=np.zeros((T,N)); pos=np.zeros(N); age=np.zeros(N,np.int64); nt=0
    for t in range(T):
        for i in range(N):
            if pos[i]!=0:
                age[i]+=1; e=E[t,i]
                if e==e and np.abs(e)>h*2*cost[t,i] and e*pos[i]>0: age[i]=0
                if not(e==e) or e*pos[i]<0 or age[i]>=hold: pos[i]=0
        g=np.abs(pos).sum(); s=np.where(np.isnan(E[t]),0.,np.abs(E[t])/cost[t]); o=np.argsort(-s)
        for i in o:
            if s[i]<=2*h or g>=gmax: break
            if pos[i]==0:
                w=min(cap,unit*.02/sg[t,i]); pos[i]=w*np.sign(E[t,i]); g+=w; age[i]=0; nt+=1
        W[t]=pos
    return W,nt
def frame(W,hedge=True):
    w=pd.DataFrame(W,index=IDX,columns=D["cols"])
    if hedge:
        n=-W.sum(1); s=np.zeros(T); 
        for t in range(1,T): s[t]=n[t] if abs(n[t]-s[t-1])>.05 or n[t]==0 else s[t-1]
        w["SPY"]=s
    return w
