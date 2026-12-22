from sim import *
neg,pos=mclock(); idx=CL.index
T2=idx>=pd.Timestamp('2017-09-05')
# event study close-to-close
def ev(a,lo,hi,m):
    r=RET[a].loc[lo:hi]; out=[]
    for k in range(-8,1): x=r[(neg.loc[lo:hi]==k)]; out.append(f"{x.mean()*1e4:5.0f}")
    out.append('|')
    for k in range(1,6): x=r[(pos.loc[lo:hi]==k)]; out.append(f"{x.mean()*1e4:5.0f}")
    print(f"{a:4s} {lo[:4]}-{hi[:4]}",' '.join(out), f" mean {r.mean()*1e4:.1f} sd {r.std()*1e4:.0f}")
print('day      ',' '.join(f"{k:5d}" for k in range(-8,1)),'|',' '.join(f"{k:5d}" for k in range(1,6)))
for a in ['SPY','IWM','EFA','TLT','IEF','SHY','GLD','FXY','HYG']:
    for lo,hi in [('2003-01-01','2015-12-31'),('2016-01-01','2017-09-04'),('2017-09-05','2023-12-31')]: ev(a,lo,hi,0)
# pinned legs. weight row at t is traded at open t+1 => holds from open of day k+1
S=np.where(T2,2,3)
def win_eq(shift=0):
    n=(neg+shift).to_numpy() if shift else neg.to_numpy(); p=pos.to_numpy()
    # hold days -S..+3 : row days -(S+1)..+2 
    on=((n>=-(S+1))&(n<=0))|(p<=2)
    return pd.Series(on.astype(float),idx)
def win_dur():  # hold -3..0 long, +1..+4 short
    n=neg.to_numpy(); p=pos.to_numpy(); return pd.Series(np.where((n>=-4)&(n<0),1.,np.where((n==0)|(p<=3),-.5,0.)),idx)
# 30y auction rule: second Thursday
dow=idx.dayofweek; dom=idx.day
auc=pd.Series((dow==3)&(dom>=8)&(dom<=14),idx); pi=np.where(auc)[0]; a=pd.Series(0.,idx)
for i in pi: a.iloc[max(i-4,0):i]=-1; a.iloc[i:i+5]=1
H='M1 settlement clock, see notes'
def W(d): return pd.DataFrame(d).reindex(idx).fillna(0)
if __name__=='__main__':
    for lo,hi in [('2003-01-01','2015-12-31'),('2016-01-01',END)]:
        run('m1-eq-pinned',H,W({'SPY':win_eq()}),lo,hi)
        run('m1-eq-placebo-midmonth',H,W({'SPY':win_eq().shift(10).fillna(0)}),lo,hi)
        run('m1-dur-TLT',H,W({'TLT':win_dur()}),lo,hi)
        run('m1-dur-TLT-longonly',H,W({'TLT':win_dur().clip(lower=0)}),lo,hi)
        run('m1-dur-placebo-midmonth',H,W({'TLT':win_dur().shift(10).fillna(0)}),lo,hi)
        run('m1-dur-IEF',H,W({'IEF':win_dur()}),lo,hi)
        run('m1-dur-placebo-GLD',H,W({'GLD':win_dur()}),lo,hi)
        run('m1-auction-TLT',H,W({'TLT':a}),lo,hi)
    run('m1-auction-placebo-no30y',H,W({'TLT':a}),'2002-08-01','2006-01-31')
    run('m1-auction-TLT-2006-2010',H,W({'TLT':a}),'2006-02-01','2010-12-31')
