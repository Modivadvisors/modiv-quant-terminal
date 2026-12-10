"""Probability of Backtest Overfitting via CSCV (Bailey, Borwein, López de Prado & Zhu, 2017).

Combinatorially Symmetric Cross-Validation:

1. Take the T×N matrix of daily returns of all N trials (same dates).
2. Cut the rows into S equal blocks (S = 16).
3. For every way of choosing S/2 blocks as "in-sample" (C(16, 8) = 12,870 splits), the rest are
   "out-of-sample". Find the trial with the best IS Sharpe, then its *rank* among all trials OOS.
4. ω = rank / (N + 1); logit λ = ln(ω / (1 − ω)).
5. PBO = share of splits with λ ≤ 0, i.e. the IS winner landed in the bottom half OOS.

PBO near 0: the selection process generalizes. Near 0.5 or above: it is picking noise.
Implemented with block sums, so all 12,870 splits are exact and fast.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np
import pandas as pd


def pbo_cscv(returns: pd.DataFrame | np.ndarray, n_blocks: int = 16, max_splits: int | None = None,
             seed: int = 0) -> dict:
    M = np.asarray(returns, dtype=float)
    M = np.nan_to_num(M, nan=0.0)
    T, N = M.shape
    if N < 2 or T < n_blocks * 2:
        return {"pbo": float("nan"), "n_splits": 0, "logits": np.array([])}
    T_use = (T // n_blocks) * n_blocks
    M = M[-T_use:]  # drop the oldest few rows so blocks are equal
    blocks = M.reshape(n_blocks, T_use // n_blocks, N)
    bsum = blocks.sum(axis=1)  # S×N
    bsq = (blocks**2).sum(axis=1)
    n_per = T_use // n_blocks

    combos = list(combinations(range(n_blocks), n_blocks // 2))
    if max_splits and len(combos) > max_splits:
        rng = np.random.default_rng(seed)
        combos = [combos[i] for i in rng.choice(len(combos), max_splits, replace=False)]
    all_idx = np.arange(n_blocks)
    logits = np.empty(len(combos))
    for k, is_idx in enumerate(combos):
        is_mask = np.isin(all_idx, is_idx)
        sr_is = _sharpe_from_sums(bsum[is_mask].sum(0), bsq[is_mask].sum(0), n_per * is_mask.sum())
        sr_oos = _sharpe_from_sums(bsum[~is_mask].sum(0), bsq[~is_mask].sum(0), n_per * (~is_mask).sum())
        best = int(np.argmax(sr_is))
        rank = (sr_oos < sr_oos[best]).sum() + 1  # 1 = worst OOS, N = best OOS
        w = rank / (N + 1)
        logits[k] = np.log(w / (1 - w))
    return {"pbo": float((logits <= 0).mean()), "n_splits": len(combos), "logits": logits}


def _sharpe_from_sums(s: np.ndarray, sq: np.ndarray, n: int) -> np.ndarray:
    mean = s / n
    var = np.maximum(sq / n - mean**2, 1e-18)
    return mean / np.sqrt(var)
