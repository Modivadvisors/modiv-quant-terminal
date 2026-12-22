import sys,time,io,os,warnings; warnings.filterwarnings('ignore'); sys.path.insert(0,'/home/user/modiv-quant-terminal/engine')
from pathlib import Path
import pandas as pd, requests
from quant.data.yahoo import download_daily
O=Path('/home/user/modiv-quant-terminal/engine/.cache/research/macro'); END='2024-01-01'
r=download_daily(["^VIX","^VIX9D","^VIX3M","^VIX6M","^SKEW","^VVIX","^GVZ","^OVX"],'1990-01-01',END)
r['close'].loc[:'2023-12-31'].to_parquet(O/'volidx.parquet'); print(r['close'].apply(lambda s:(str(s.first_valid_index())[:10],s.count())))
key=None
for l in open('/home/user/modiv-quant-terminal/.env'):
    if l.startswith('FRED_API_KEY='): key=l.split('=',1)[1].strip().strip('"\'')
ids="VIXCLS VXVCLS DGS2 DGS3MO DGS5 DGS10 DGS20 DGS30 T10YIE T5YIE DFII10 BAMLH0A0HYM2 BAMLC0A0CM DFF VXTYN GVZCLS OVXCLS VXEEMCLS THREEFYTP10".split()
out={}
for i in ids:
    try:
        q=requests.get('https://api.stlouisfed.org/fred/series/observations',params=dict(series_id=i,api_key=key,file_type='json',observation_start='1985-01-01',observation_end='2023-12-31'),timeout=30)
        if q.status_code!=200: print(i,q.status_code); continue
        o=q.json()['observations']; s=pd.Series({x['date']:x['value'] for x in o}); s=pd.to_numeric(s,errors='coerce').dropna(); s.index=pd.to_datetime(s.index); out[i]=s; print(i,len(s),str(s.index[0])[:10] if len(s) else '')
    except Exception as e: print('ERR',i,type(e).__name__)
    time.sleep(.4)
if out: pd.DataFrame(out).to_parquet(O/'fred.parquet')
