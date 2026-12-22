from hurdle import *
E=np.load("E.npy"); Y=np.load("Y.npy"); c=D["cost"]; R10=Y*sig*1e4; q=np.abs(E)/(2*c); yr=IDX.year.to_numpy()
S=np.s_[T0:T-H-1]; pay=(np.sign(E)*R10); rows=[]
def st(M):
    """day-equal mean payoff, bps, with t from 10-day-lag Newey-West on the daily means"""
    a=np.where(M,pay,np.nan)[S]; n=M[S].sum(1); m=np.nansum(np.where(np.isfinite(a),a,0),1)      # sum per day -> pooled mean w/ clustered se
    mu=m.sum()/max(n.sum(),1); u=m-mu*n; v=(u@u)+2*sum((1-k/11)*(u[k:]@u[:-k]) for k in range(1,11)); return round(mu,1),round(mu/(np.sqrt(v)/n.sum()),2),int(n.sum())
ok=mask&np.isfinite(E)&np.isfinite(sig)
for lo,hi in((0,.5),(.5,1),(1,2),(2,4),(4,99)):
    M=ok&(q>lo)&(q<=hi); rows.append((f"{lo}-{hi}x",)+st(M)+(round(float(np.mean(np.abs(E[S])[M[S]])*1e4),1),round(float(np.mean(2*c[S][M[S]])*1e4),1),st(M&(E>0))[0],st(M&(E<0))[0]))
T1=pd.DataFrame(rows,columns=["pred/cost","paid_bp","t","n","predicted","roundtrip","long","short"]); print(T1.to_string())
B=ok&(q>1); print({int(y):st(B&(yr==y)[:,None])[:2] for y in range(2018,2024)})
rk=D["rank"]; print("rank<=300",st(B&(rk<=300)),"300-600",st(B&(rk>300)&(rk<=600)),"600+",st(B&(rk>600)))
hv=np.nan_to_num(D["f"]["volshock"])>.5; print("news volume",st(B&hv),"quiet",st(B&~hv))
log_trial({"who":"learning","name":"diagnostic-hurdle-payoff-buckets","hypothesis":"does the learned payoff exist per event, net of factors, above the round trip?","execution":"open","looks":18,"sharpe":0.0,"table":T1.to_dict()})
