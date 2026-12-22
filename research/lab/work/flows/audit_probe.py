"""Does exam.check()'s date sample ever land on a day when a calendar strategy holds something? (no returns used)"""
from t4 import *
w = rule(-8, -4, -2, 0); act = w.abs().sum(axis=1).gt(0); pool = np.arange(600, len(idx) - 5)
print("share of active days", round(float(act.iloc[pool].mean()), 3))
print("seed 7 dates:", [(str(idx[i].date()), bool(act.iloc[i])) for i in np.random.default_rng(7).choice(pool, 4, replace=False)])
print("P(all 4 inactive):", round(np.mean([not act.iloc[np.random.default_rng(s).choice(pool, 4, replace=False)].any() for s in range(2000)]), 2))
