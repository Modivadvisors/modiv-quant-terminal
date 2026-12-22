import sys,time,json,io; sys.path.insert(0,'/home/user/modiv-quant-terminal/engine')
from pathlib import Path
import pandas as pd, requests
from quant.data.yahoo import download_daily
O=Path('/home/user/modiv-quant-terminal/engine/.cache/research/macro'); END='2024-01-01'
G=[["SPY","QQQ","IWM","DIA","MDY","EFA","EEM","EWJ"],["TLT","IEF","SHY","IEI","TLH","AGG","LQD","HYG"],["JNK","TIP","MBB","MUB","EMB","BWX","BIL","EDV"],
["GLD","SLV","USO","DBC","UUP","FXE","FXY","VNQ"],["XLF","XLU","XLK","XLP","XLE","XLV","XLI","XLY"],["XLB","SPLV","USMV","VIXY","SVXY","VXX","VIXM","VXZ"],
["TMF","TBT","TMV","TBF","SSO","SDS","UPRO","SPXU"],["^GSPC","^VIX","^MOVE","^TNX","^TYX","^FVX","^SKEW","^VVIX"],["ZB=F","ZN=F","ES=F","GC=F","VUSTX","VFITX","VBMFX","VWEHX"]]
fr={}
for g in G:
    try:
        r=download_daily(g,'1985-01-01',END)
        for f,x in r.items(): fr.setdefault(f,[]).append(x)
        print(g,[str(r['close'][t].first_valid_index())[:10] for t in r['close']],flush=True)
    except Exception as e: print('ERR',g,repr(e)[:200])
    time.sleep(2)
for f,x in fr.items(): pd.concat(x,axis=1).loc[:'2023-12-31'].to_parquet(O/f'y_{f}.parquet')
for n in ["VIX","VIX9D","VIX3M","VIX6M","VIX1Y","SKEW","VVIX","VXTLT","TYVIX","GVZ","OVX","VXEEM","RVX","VXN"]:
    try:
        t=requests.get(f'https://cdn.cboe.com/api/global/us_indices/daily_prices/{n}_History.csv',timeout=30)
        d=pd.read_csv(io.StringIO(t.text)); d.columns=[c.strip().upper() for c in d.columns]; d['DATE']=pd.to_datetime(d['DATE']); d=d.set_index('DATE').loc[:'2023-12-31']
        d.to_parquet(O/f'cboe_{n}.parquet'); print(n,t.status_code,d.shape,d.index[0],list(d.columns))
    except Exception as e: print('ERR',n,repr(e)[:150])
