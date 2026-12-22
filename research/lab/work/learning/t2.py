from wf import *; from lab import load,test,gates,log_trial
d=load(); f=R["f"]; lin=R["lin"]; a,b=START,len(IDX)-2; yr=(b-a)/252
sr=f[a:b].mean(0)/f[a:b].std(0)*252**.5; net=(f-lin)[a:b]; ns=net.mean(0)/net.std(0)*252**.5; be=f[a:b].mean(0)/(lin[a:b].mean(0))
h1=f[a:T0].mean(0)/f[a:T0].std(0)*252**.5; h2=f[T0:b].mean(0)/f[T0:b].std(0)*252**.5
s=lambda x:x.reshape(4,K)
I=R["I"][a:b-64]; ir=np.stack([I[:,:,x:y].sum(2).mean(0)*1e4 for x,y in((0,1),(1,5),(5,21),(21,63))],1)
T=pd.DataFrame(np.c_[s(sr).T,s(ns).T,s(be)[0],s(be)[2],s(h1)[2],s(h2)[2],s(h1)[0],s(h2)[0],ir],index=R["names"],columns=["g0","g5","g21","g63","n0","n5","n21","n63","worth0","worth21","pre_g21","oos_g21","pre_g0","oos_g0","bp1","bp2_5","bp6_21","bp22_63"])
pd.set_option("display.width",250); print(T.sort_values("oos_g0").round(2).to_string())
for h in range(4): print("kernel",R["hl"][h],"Var(t) pre",np.var(s(h1)[h]*((T0-a)/252)**.5).round(2),"oos",np.var(s(h2)[h]*((b-T0)/252)**.5).round(2),"corr pre/oos SR",np.corrcoef(s(h1)[h],s(h2)[h])[0,1].round(2),"median gross",np.median(s(sr)[h]).round(2),"median net",np.median(s(ns)[h]).round(2))
log_trial({"who":"learning","name":"diagnostic-31-signals-x-4-kernels","hypothesis":"P1: single signals are mostly worthless net; is there persistence of gross edge?","execution":"open","looks":124,"sharpe":float(np.median(ns)),"table":T.round(3).to_dict()})
