"""Sleeve 6 from cached forecasts: python learned.py dev | dev_next"""
import os, sys, pickle; nxt = sys.argv[1] == "dev_next"; os.environ["LAB_PANEL"] = sys.argv[1]
src = "../replicate" if nxt else "../learning"; sys.path[:0] = ["../..", src]
import numpy as np, pandas as pd, books
D = pickle.load(open(src + "/D.pkl", "rb")); IDX = D["idx"]; T, N = D["mask"].shape; T0 = int(np.searchsorted(IDX, pd.Timestamp("2018-07-01")))
E = np.mean([np.load(f"{src}/E_{s}.npy") for s in range(5)], 0) if nxt else np.load(src + "/E_lgb5.npy")
D["f"] = {"s": E}; Q = books.run(D, ["s"], hl=(21,), irf=0, stats=False); TH = np.zeros((T, 1)); TH[T0:] = 1
W0 = books.combine(D, Q["P"], TH, hl=(21,)); W0 /= np.maximum(np.abs(W0).sum(1, keepdims=True), 1e-9)
pd.DataFrame(W0, index=IDX, columns=D["cols"]).to_parquet(f"{sys.argv[1]}_learned.parquet"); print("learned", sys.argv[1], W0.shape)
