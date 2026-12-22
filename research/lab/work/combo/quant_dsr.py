import sys, json, glob, numpy as np; sys.path.insert(0, "/home/user/modiv-quant-terminal/engine")
from quant.validation.dsr import deflated_sharpe; from quant.validation.metrics import skew_kurt
def dsr(r):
    t = [json.loads(l) for f in glob.glob("../../trials/*.jsonl") for l in open(f)]; full = [x["sharpe"] for x in t if x.get("sharpe") and x.get("days", 0) > 250]
    n = r["series"]["net"]; n = n[r["series"]["exposure"].gt(0).cummax()]; k = sum(int(x.get("looks") or 1) for x in t)
    return round(deflated_sharpe(r["sharpe"], len(n), k, float(np.nanvar(full)), *skew_kurt(n))["dsr"], 3), "trials", k
