import sys,io,contextlib
with contextlib.redirect_stdout(io.StringIO()):
    from sim import *; import m9, m6; from m3 import slope
from lab import load,test,gates
d=load(); t=[c for c in ('SVXY','VIXM','SPY','TLT') if c in d.close]; print('in panel:',t)
G=(slope>0).astype(float)
for nm,w in {'vol-gate-half-mid':m9.legs['vol'],'vol-gate-nohedge':m6.volbook(G,False),'month-end-eq':m9.legs['eq'],'month-end-dur':m9.legs['dur'],'combined':m9.total()}.items():
    r=test('official-'+nm,w[[c for c in w if c in t]].loc['2016':],d,'macro','official re-test on the panel of '+nm); print('   fails:',gates(r))
