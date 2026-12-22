import common, lab
from common import *
def T(name,w,d,h,ex="open",**k):  # reproduce only: same weights, current tester, nothing new is looked at
    r=lab.summarize(lab.simulate(w,d,ex),d); print(name, round(r["sharpe"],3), round(r["sharpe_2x_cost"],3), round(r["alpha_t"],2))
s=open('rerun.py').read(); a=open('step4.py').read().split('T("I-day')[0].replace("from wf import *","from wf import xs,z,ew,smooth,walk,fwd_open")
exec(s.replace("exec(open('step4.py').read().split('T(\"I-day')[0])","exec(a)").replace("src[src.index","src[src.index"))
