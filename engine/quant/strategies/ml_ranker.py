"""LightGBM cross-sectional ranker (SPEC §8.1 #12): statistical ML, validated walk-forward.

Each week the model ranks the stocks in its universe by predicted next-week return and the strategy
holds the top ``top_n``. Design (adapted from ML4T 3rd ed. ch. 11-12 patterns, MIT, with
López de Prado's purging and embargo):

* Features: a fixed set of causal primitives, cross-sectionally ranked each day (so the model learns
  *relative* attractiveness and is robust to regime-wide level shifts).
* Label: the cross-sectional percentile of the forward ``horizon``-day return (from the next open,
  matching the fill convention). Labels look ``horizon`` days ahead, hence purging.
* Training: for each walk-forward test window (fixed calendar boundaries from ``oos_start``, 6 months),
  fit on the preceding ``train_years`` of rows whose label window ends before the test window starts
  (purge) and outside the post-window embargo. The model never sees its test window.
* Before the first window there is no model, so weights are zero there.

Because the window boundaries are fixed calendar dates and each model only uses rows whose labels
are complete before its window starts, the weights on day t depend only on data up to t (the
look-ahead truncation test covers this strategy too).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant.data.panel import MarketData
from quant.features import primitives as F
from quant.strategies.base import Strategy, hold_between_rebalances, rebalance_mask
from quant.validation.walkforward import make_windows, purged_train_mask

FEATURES = [
    ("ret_5", F.ret_n, {"n": 5}), ("ret_21", F.ret_n, {"n": 21}), ("mom_12_1", F.mom_skip, {"n": 252, "skip": 21}),
    ("ma_ratio_50", F.ma_ratio, {"n": 50}), ("rsi_14", F.rsi, {"n": 14}), ("boll_z", F.boll_z, {"n": 20}),
    ("rvol_20", F.realized_vol, {"n": 20}), ("rvol_63", F.realized_vol, {"n": 63}), ("ibs", F.ibs, {}),
    ("vol_surge", F.volume_surge, {"n": 20}), ("dist_high", F.dist_high, {"n": 252}), ("drawdown_63", F.drawdown_n, {"n": 63}),
    ("rel_strength", F.rel_strength, {"n": 63}),
]


def _feature_panel(md: MarketData, cols: list[str]) -> pd.DataFrame:
    """Long frame indexed by (date, symbol): cross-sectional percentile of each feature."""
    parts = {}
    for name, fn, kw in FEATURES:
        x = fn(md, **kw)[cols]
        parts[name] = x.rank(axis=1, pct=True).stack(future_stack=True)
    return pd.DataFrame(parts)


def _labels(md: MarketData, cols: list[str], horizon: int) -> tuple[pd.Series, pd.Series]:
    o = md.px("open")[cols]
    fwd = o.shift(-(horizon + 1)) / o.shift(-1) - 1  # buy next open, hold `horizon` days
    lab = fwd.rank(axis=1, pct=True).stack(future_stack=True)
    end_pos = np.minimum(np.arange(len(md.dates)) + horizon + 1, len(md.dates) - 1)
    label_end = pd.Series(md.dates[end_pos], index=md.dates)
    return lab, label_end


def ranker_weights(md: MarketData, cols: list[str], p: dict, cfg_val: dict) -> pd.DataFrame:
    import lightgbm as lgb

    horizon = p.get("horizon", 5)
    X = _feature_panel(md, cols)
    y, label_end = _labels(md, cols, horizon)
    d_idx = X.index.get_level_values(0)
    windows = make_windows(md.dates, cfg_val["train_years"], cfg_val["test_months"], cfg_val["oos_start"])
    score = pd.Series(np.nan, index=X.index)
    last_label_date = md.dates[max(len(md.dates) - horizon - 2, 0)]
    for w in windows:
        test_mask = (d_idx >= w.test_start) & (d_idx <= w.test_end)
        if not test_mask.any():
            continue
        tr_dates = md.dates[(md.dates >= w.train_start) & (md.dates < w.test_start)]
        keep = purged_train_mask(tr_dates, pd.DatetimeIndex(label_end.reindex(tr_dates)), w.test_start, w.test_end,
                                 cfg_val["embargo_days"])
        # a label is only known once its window has completed (also true at the live edge)
        tr_dates = tr_dates[keep & (pd.DatetimeIndex(label_end.reindex(tr_dates)) < w.test_start)
                            & (tr_dates <= last_label_date)]
        tr_mask = d_idx.isin(tr_dates)
        Xtr, ytr = X[tr_mask], y.reindex(X.index[tr_mask])
        ok = ytr.notna() & Xtr.notna().sum(axis=1).ge(len(FEATURES) // 2)
        if ok.sum() < 500:
            continue
        params = {"objective": "regression", "learning_rate": p.get("lr", 0.03), "num_leaves": p.get("num_leaves", 15),
                  "min_data_in_leaf": p.get("min_child", 100), "bagging_fraction": 0.8, "bagging_freq": 1,
                  "feature_fraction": 0.8, "lambda_l2": 1.0, "seed": p.get("seed", 7), "verbosity": -1,
                  "num_threads": 2, "deterministic": True}
        model = lgb.train(params, lgb.Dataset(Xtr[ok].to_numpy(float), ytr[ok].to_numpy(float)),
                          num_boost_round=p.get("n_estimators", 200))
        score[test_mask] = model.predict(X[test_mask].to_numpy(float))
    S = score.unstack()
    S = S.reindex(index=md.dates, columns=cols)
    rank = S.rank(axis=1, ascending=False)
    held = (rank <= p["top_n"]) & S.notna()
    w = held.astype(float) / p["top_n"]
    return hold_between_rebalances(w, rebalance_mask(md.dates, "weekly"))


def make_ml_ranker(p: dict, universe: list[str], cfg_val: dict) -> Strategy:
    def fn(md, st, s):
        cols = s.symbols(md)
        return ranker_weights(md, cols, p, cfg_val)
    return Strategy("ml_ranker", f"LightGBM ranker top {p['top_n']}", p, universe, fn,
                    hypothesis=(f"Each week, hold the {p['top_n']} stocks a gradient-boosted model ranks highest for next-week "
                                "return, using momentum, reversal, volatility and volume features ranked across stocks. "
                                "Rationale: the individual anomalies are weak and interact (e.g. reversal works better in "
                                "low-volatility names); a shallow tree ensemble can combine them. It is retrained every 6 "
                                "months on the prior 3 years with purging and an embargo, and it must beat the same bar as "
                                "every rule-based strategy."),
                    exit_rules={"rebalance": "weekly"}, expected_hold_days=5, single_stock_short_horizon=True)


ML_DEFAULTS = [({"top_n": 8, "horizon": 5}, ["us_stock"]), ({"top_n": 6, "horizon": 5}, ["ca_stock"])]
