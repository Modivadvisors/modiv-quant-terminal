"""The cost-cone learner."""
import numpy as np
from sklearn.covariance import ledoit_wolf_shrinkage
def moments(f,Q,lin,K,s0=.11,prior=True):
    """f: n x p daily book returns, Q: summed cost quadratic (p x p mean), lin: mean actual cost per book"""
    n,p=f.shape; sd=f.std(0)+1e-9; X=(f-f.mean(0))/sd; sh=max(ledoit_wolf_shrinkage(X,assume_centered=True),.05)
    C=(1-sh)*(X.T@X/n)+sh*np.eye(p); Sg=C*np.outer(sd,sd); fb=f.mean(0)
    t=fb/sd*np.sqrt(n); tau2=max(np.var(t)-1,.09)/(n/252)/252          # daily Sharpe^2 units
    m0=s0/np.sqrt(252)*sd if prior else np.zeros(p)
    Om=tau2*np.diag(sd**2); A=Om@np.linalg.inv(Om+Sg/n); m=m0+A@(fb-m0); V=Om-A@Om; V=(V+V.T)/2+1e-6*np.diag(np.diag(Om))
    k2=np.median(lin**2/np.maximum(np.diag(Q),1e-18)); Tq=k2*Q          # calibrated to the real L1 cost
    d=lin/np.sqrt(np.maximum(np.diag(Tq),1e-18)); Tq=Tq*np.outer(d,d)
    return m,V,Sg,Tq,np.sqrt(tau2*252)
def solve(m,V,Sg,T,delta=1.,cm=1.,it=400,nonneg=None):
    """max a(u)/risk; returns u with unit risk (0 = abstain), robust net Sharpe (yearly), worth ratio"""
    R=Sg+V; worth=float(np.sqrt(m@np.linalg.solve(T+1e-6*np.trace(T)/len(m)*np.eye(len(m)),m)))
    nr=lambda u,M:np.sqrt(max(u@M@u,1e-30)); a=lambda u:u@m-cm*nr(u,T)-delta*nr(u,V)
    best=(0,None); p=len(m)
    for g0 in (1.,10.,100.):                                            # start at different sizes of the cones, keep the best ray
        u=np.linalg.solve(R*g0+T*1e3+1e-9*np.eye(p)*np.trace(R),m)
        for _ in range(it):
            q=nr(u,R); u=u/q; aa=max(a(u),1e-7)
            M=aa*R+cm*T/nr(u,T)+delta*V/nr(u,V); v=np.linalg.solve(M+1e-10*np.trace(M)/p*np.eye(p),m); v/=nr(v,R)
            if np.abs(v-u).max()<1e-7*np.abs(v).max(): u=v;break
            u=v
        u=u/nr(u,R)
        if a(u)>best[0]: best=(a(u),u)
    return best[1],best[0]*np.sqrt(252),worth
