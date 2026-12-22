import sys,time,pickle; sys.path[:0]=["../..","."]
import numpy as np, pandas as pd
from lab import load
import feats,books
t0=time.time(); d=load(); s=d.stocks; m=d.meta
print("close",d.close.shape,"stocks/day",s.sum(axis=1).iloc[[130,500,1000,1500,-1]].tolist())
unk=m[m["name"].isna()|(m["name"].astype(str)=="")]; print("no name:",len(unk),list(unk.index[:40]))
r=d.ret.where(s); a=r.abs().stack(); print("ret>40%:",(a>.4).sum()); print(a.nlargest(15))
D=feats.build(d); print("feats",len(D["f"]),time.time()-t0)
pickle.dump(D,open("D.pkl","wb"),protocol=4)
names=list(D["f"]); R=books.run(D,names); print("books",time.time()-t0)
pickle.dump(R,open("R.pkl","wb"),protocol=4)
