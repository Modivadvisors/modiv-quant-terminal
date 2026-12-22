"""One pass: signal books P[t] (K x active), daily statistics of the K*S aged books, impulse responses."""
import numpy as np, scipy.special as sp, pickle
F=np.float32; HL=(0,5,21,63)
def unit_books(D,t,names):
    act=np.flatnonzero(D["mask"][t]&np.isfinite(D["sig"][t])); m=max((s for s in D["Ls"] if s<=t),default=None)
    if m is None or len(act)<200: return None
    n=len(act); Z=np.zeros((len(names),n))
    for i,k in enumerate(names):
        a=D["f"][k][t,act]; ok=np.isfinite(a)
        if ok.sum()<.5*n: continue
        r=a[ok].argsort(kind="stable").argsort(kind="stable"); Z[i,ok]=sp.ndtri((r+.5)/ok.sum())
    sg=np.clip(D["sig"][t,act],.008,.08); W=1/sg; L=D["Ls"][m][act]; L=L/(np.sqrt((L**2).mean(0))+1e-9)
    X=np.c_[np.ones(n),L]; XW=X*W[:,None]; B=np.linalg.solve(X.T@XW+1e-9*np.eye(X.shape[1])*W.sum(),XW.T@Z.T)
    P=(Z-(X@B).T)*W; g=np.abs(P).sum(1,keepdims=True); P=np.where(g>1e-9,P/np.maximum(g,1e-9),0)
    return act,P.astype(F)
def run(D,names,hl=HL,irf=64,stats=True):
    T,N=D["mask"].shape; K=len(names); S=len(hl); lam=np.array([1 if h==0 else 1-.5**(1/h) for h in hl],F)
    B=np.zeros((S,K,N),F); Pl=[None]*T; f=np.zeros((T,S*K),F); Q=np.zeros((T,S*K,S*K),F) if stats else None; I=np.full((T,K,irf),np.nan,F); lin=np.zeros((T,S*K),F)
    for t in range(T):
        u=unit_books(D,t,names)
        if u is None: continue
        act,P=u; Pl[t]=u
        new=B*(1-lam)[:,None,None]; new[:,:,act]+=lam[:,None,None]*P[None]
        dB=(new-B).reshape(S*K,N); B=new
        f[t]=B.reshape(S*K,N)@D["fut"][t]
        cst=D["cost"][t]; live=np.flatnonzero(np.abs(dB).sum(0)>0); Y=dB[:,live]*cst[live]
        lin[t]=np.abs(Y).sum(1)
        if stats: Q[t]=(Y@Y.T)*len(act)
        if irf:
            FU=D["fut"][t:t+irf][:,act]; I[t,:,:len(FU)]=P@FU.T
    return dict(P=Pl,f=f,Q=Q,lin=lin,I=I,names=names,hl=hl)
def combine(D,Pl,theta,hl=HL):
    """theta[t]: (S*K,) in force on day t -> weights T x N"""
    T,N=D["mask"].shape; S=len(hl); K=theta.shape[1]//S; lam=np.array([1 if h==0 else 1-.5**(1/h) for h in hl],F)
    B=np.zeros((S*K,N),F); W=np.zeros((T,N),F); l=np.repeat(lam,K)[:,None]
    for t in range(T):
        if Pl[t] is None: continue
        act,P=Pl[t]; B*=(1-l); B[:,act]+=l*np.tile(P,(S,1)); 
        if theta[t].any(): W[t]=theta[t].astype(F)@B
    return W
