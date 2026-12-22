from hurdle import *
d=load(); c=D["cost"].astype(float); names,X=design(); Y=np.load("Y.npy"); HY="hurdle reversal 2b: lower confidence bound of learned payoff must clear the round trip; factor-neutral book"
def ridge_lcb(X,Y,delta=2.,lam=.01,refit=63):
    p=X.shape[2]; A=np.zeros((T,p,p)); B=np.zeros((T,p)); L=np.zeros((T,N),F)
    for t in range(START,T):
        a=mask[t]&np.isfinite(sig[t]); Z=X[t,a].astype(float); A[t]=Z.T@Z; B[t]=Z.T@Y[t,a]
    for s in range(T0,T,refit):
        e=s-H-1; G=A[START:e].sum(0)+1e-6*np.eye(p); G+=lam*np.diag(np.diag(G)); b=np.linalg.solve(G,B[START:e].sum(0))
        U=B[START:e]-A[START:e]@b; m=len(U)//H; U=U[-m*H:].reshape(m,H,p).sum(1)
        V=np.linalg.solve(G,np.linalg.solve(G,U.T@U*m/(m-1)).T)*2            # x2: overlapping 10-day targets spill into the next block
        for t in range(s,min(T,s+refit)):
            m_=X[t]@b; se=np.sqrt(np.einsum("ij,jk,ik->i",X[t],V,X[t])); L[t]=np.sign(m_)*np.maximum(np.abs(m_)-delta*se,0)*sig[t]
    return np.where(mask,L,np.nan)
def neutralize(W_):
    O=np.zeros_like(W_); ms=sorted(D["Ls"])
    for t in range(T0,T):
        if not W_[t].any(): continue
        L=D["Ls"][max(s for s in ms if s<=t)]; a=np.flatnonzero((mask[t]&np.isfinite(sig[t])&(np.abs(L).sum(1)>0))|(W_[t]!=0)); w=W_[t,a]
        l=L[a]/(np.sqrt((L[a]**2).mean(0))+1e-9); Z=np.c_[np.ones(len(a)),l]; v=1/np.nan_to_num(sig[t,a],nan=.03)**2; O[t,a]=w-v*(Z@np.linalg.solve(Z.T@(Z*v[:,None]),Z.T@w))
    return O
def go(tag,E,h=1.,log=True):
    W_,nt=policy(E.astype(float),np.nan_to_num(sig,nan=.1),c,mask,h,H,.02,.03,1.); on=np.abs(W_).sum(1)
    print(tag,"trades",nt,"days in market",(on[T0:]>0).mean().round(3),"mean gross",on[T0:].mean().round(3),{y:int(((W_!=0)&(np.vstack([np.zeros((1,N)),W_[:-1]])==0))[IDX.year==y].sum()) for y in range(2018,2024)})
    if nt<20 or not log: return
    r=test(tag,frame(neutralize(W_),hedge=False),d,who="learning",hypothesis=HY); print("   gates:",gates(r),r.get("betas")); return r
if __name__=="__main__":
    L=ridge_lcb(X,Y); np.save("L.npy",L); go("hurdle-lcb2-neutral",L)
    go("hurdle-point-h4-neutral",np.load("E.npy"),h=4.)
    for sd in (0,1,2):
        rng=np.random.default_rng(sd); Yp=Y.copy()
        for t in range(T): a=np.flatnonzero(mask[t]); Yp[t,a]=Y[t,rng.permutation(a)]
        go(f"hurdle-lcb2-PLACEBO{sd}",ridge_lcb(X,Yp),log=sd==0)
