"""half-hour panels: arrays [day, slot 0..12, symbol]; pre = 04:00-09:30, post = 16:00-20:00 New York"""
from common import *
import glob
HH = str(lab.ROOT/"halfhour"); OUT="/home/user/modiv-quant-terminal/research/lab/work/clock/hh.npz"
def build(directory=HH, days=None):
    parts=[]
    for f in sorted(glob.glob(directory+"/*.parquet")):
        x=pd.read_parquet(f); t=x["ts"].dt.tz_convert("America/New_York"); mi=(t.dt.hour*60+t.dt.minute).to_numpy()
        x["date"]=t.dt.tz_localize(None).dt.normalize(); x["mi"]=mi; parts.append(x.drop(columns="ts")[x["date"].le("2023-12-31")])
    x=pd.concat(parts,ignore_index=True); del parts
    x=x.drop_duplicates(["symbol","date","mi"])
    days=pd.DatetimeIndex(days); syms=np.array(sorted(x["symbol"].unique()))
    x=x[x["date"].isin(days)]; di=days.get_indexer(x["date"]); si=np.searchsorted(syms,x["symbol"].to_numpy(str)); sl=((x["mi"]-570)//30).to_numpy()
    R={}; reg=(sl>=0)&(sl<13)
    for c in ("open","close","volume","vwap","trades"):
        a=np.full((len(days),13,len(syms)),np.nan,"float32"); a[di[reg],sl[reg],si[reg]]=x[c].to_numpy()[reg]; R[c]=a
    for nm,k in (("pre",(sl<0)&(x["mi"].to_numpy()>=240)),("post",(sl>=13)&(sl<21))):
        g=x[k].assign(di=di[k],si=si[k],dv=lambda q:q.volume*q.vwap).sort_values("mi").groupby(["di","si"])
        for c,s in (("last",g["close"].last()),("vol",g["volume"].sum()),("dv",g["dv"].sum())):
            a=np.full((len(days),len(syms)),np.nan,"float32"); i=s.index; a[i.get_level_values(0),i.get_level_values(1)]=s.to_numpy(); R[f"{nm}_{c}"]=a
    np.savez(OUT,days=days.to_numpy(),syms=syms.astype(str),**R); return R,days,syms
if __name__=="__main__":
    d=load(); R,days,syms=build(days=d.close.index)
    print(len(syms),"symbols; bars",np.isfinite(R["close"]).sum(),"memory MB",sum(a.nbytes for a in R.values())/1e6)
    c=np.isfinite(R["close"]); print("early closes:",[str(x)[:10] for x in days[(c[:,12].sum(1)<.3*np.maximum(1,c[:,3].sum(1)))]][:30])
    e=pd.DataFrame(R["close"][:,12],days,syms); D=d.close.reindex(columns=syms); r1=e.pct_change(fill_method=None); r2=D.pct_change(fill_method=None)
    print("last bar vs daily close, return diff >0.5%:",float(((r1-r2).abs()>.005).where(r1.notna()&r2.notna()).stack().dropna().mean()))
