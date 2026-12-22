"""The learned blend (learning/t7.ens) on ranks 1,001-2,000: same features, settings and seeds. python lgb_next.py prep | <seed>"""
import os, sys; assert os.environ["LAB_PANEL"] == "dev_next"; sys.path[:0] = ["../..", "."]
import pickle, time, numpy as np
t0 = time.time()
if sys.argv[1] == "prep":
    import feats; from lab import load
    pickle.dump(feats.build(load()), open("D.pkl", "wb"), protocol=4); import hurdle; np.save("Y.npy", hurdle.target()); np.save("L.npy", np.zeros((1, 1))); print("prep", round(time.time() - t0)); sys.exit()
src = open("../learning/base6.py").read()
from t5 import *; import lightgbm as lgb
exec(src[src.index("fn=list(f)"):])
s = int(sys.argv[1]); TR = lgb.train; lgb.train = lambda pr, ds, k: TR({**pr, "seed": s + 1}, ds, k)
np.save(f"E_{s}.npy", fc("lgbm")); print("seed", s, round(time.time() - t0))
