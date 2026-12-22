import sys,os,time; sys.path.insert(0,'/home/user/modiv-quant-terminal/engine')
from sim import *
import requests
from quant.data.yahoo import download_daily
p=O/'gspc_long.parquet'
if not p.exists():
    x=download_daily(['^GSPC','^RUT','^IXIC'],'1968-01-01','2024-01-01')['close'].loc[:END]; x.to_parquet(p)
g=pd.read_parquet(p); r=g/g.shift(1)-1
n,q=mclock(g.index)
reg={'T+5 1970-95/6':('1970-01-01','1995-06-06',5),'T+3 95/6-2017/9':('1995-06-07','2017-09-04',3),'T+2 2017/9-2023':('2017-09-05',END,2)}
print('mean bp by day; settle-pinned window is day -S..0')
for k,(lo,hi,S) in reg.items():
    for a in g:
        x=r[a].loc[lo:hi]; nn=n.loc[lo:hi]; qq=q.loc[lo:hi]
        f=lambda m:f"{x[m].mean()*1e4:5.0f}({x[m].mean()/x[m].std()*np.sqrt(m.sum()):4.1f})"
        print(f"{k:16s}{a:6s}",' '.join(f(nn==i) for i in range(-8,1)),'|',' '.join(f(qq==i) for i in range(1,5)),f' all {x.mean()*1e4:.1f}')
lab.log_trial({'who':'macro','name':'m1-settlement-natural-experiment','hypothesis':'rebound start day moves with settlement lag 5/3/2','sharpe':float('nan')})
# FRED release dates
key=[l.split('=',1)[1].strip().strip('"\'') for l in open('/home/user/modiv-quant-terminal/.env') if l.startswith('FRED_API_KEY=')][0]
ev={}
for nm,i in (('cpi',10),('nfp',50),('fomc',101)):
    q_=requests.get('https://api.stlouisfed.org/fred/release/dates',params=dict(release_id=i,api_key=key,file_type='json',limit=10000,include_release_dates_with_no_data='true'),timeout=30)
    if q_.status_code!=200: print(nm,q_.status_code); continue
    ds=[d['date'] for d in q_.json()['release_dates'] if d['date']<='2023-12-31']; ev[nm]=ds; print(nm,len(ds),ds[0] if ds else None, len([d for d in ds if '2015'<=d<'2016'])); time.sleep(.5)
json.dump(ev,open(O/'events.json','w'))
