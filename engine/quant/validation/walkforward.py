"""Walk-forward evaluation (SPEC §8.3).

Rolling windows: ``train_years`` of training, then ``test_months`` out-of-sample, stepping
forward by the test length from ``oos_start`` to today. Only the stitched OOS segments are reported.

For rule-based strategies the "training" is parameter selection: every parameter candidate is
backtested once over the full history (signals are causal, so a candidate's weights on day t don't
depend on anything after t). Then, in each window, the candidate with the best *train-window*
Sharpe is chosen and its *test-window* returns are kept. Re-running the backtest per window would
give identical numbers, only slower.

For label-based models (the LightGBM ranker), ``purged_train_mask`` removes training rows whose
forward-looking label overlaps the test window (purge) plus an embargo after it.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from quant.validation.metrics import sharpe


@dataclass(frozen=True)
class Window:
    train_start: pd.Timestamp
    train_end: pd.Timestamp
    test_start: pd.Timestamp
    test_end: pd.Timestamp


def make_windows(dates: pd.DatetimeIndex, train_years: int, test_months: int, oos_start: str) -> list[Window]:
    out = []
    t0 = pd.Timestamp(oos_start)
    last = dates.max()
    while t0 <= last:
        t1 = min(t0 + pd.DateOffset(months=test_months) - pd.Timedelta(days=1), last)
        out.append(Window(t0 - pd.DateOffset(years=train_years), t0 - pd.Timedelta(days=1), t0, t1))
        t0 = t0 + pd.DateOffset(months=test_months)
    return out


def tie_key(params: dict, default: dict, space: dict) -> tuple:
    """Sort key for parameter sets that training can't tell apart (D-062): fewest searched parameters changed from the
    textbook ``default`` first, then the lowest values, comparing parameters in alphabetical order. Lowest key wins."""
    names = sorted(space)
    return sum(params[k] != default.get(k) for k in names), tuple(params[k] for k in names)


def walk_forward_select(candidate_returns: dict[str, pd.Series], windows: list[Window],
                        min_train_days: int = 120) -> tuple[pd.Series, pd.DataFrame]:
    """Pick, per window, the candidate with the best train Sharpe; stitch its test returns.

    Returns (oos_returns, choices) where ``choices`` lists the chosen candidate per window, which
    the STRAT panel shows as the parameter path. On an exact tie the first candidate wins, so the caller's order
    is the tie rule. ``n_tied`` counts the sets with the best train Sharpe (1 = no tie); ``ties_differ`` says whether
    their test returns differ, i.e. whether that order decided the record.
    """
    oos_parts, rows = [], []
    for w in windows:
        scores = {}
        for key, r in candidate_returns.items():
            tr = r.loc[w.train_start:w.train_end].dropna()
            if len(tr) < min_train_days:
                continue
            s = sharpe(tr)
            if s > -np.inf:  # also skips NaN
                scores[key] = s
        if not scores:
            continue
        best_key = max(scores, key=scores.get)  # keeps the first of equals
        best_sr = scores[best_key]
        tied = [k for k, s in scores.items() if s == best_sr]
        te = candidate_returns[best_key].loc[w.test_start:w.test_end]
        oos_parts.append(te)
        rows.append({"test_start": w.test_start, "test_end": w.test_end, "chosen": best_key,
                     "train_sharpe": best_sr, "test_sharpe": sharpe(te), "n_tied": len(tied),
                     "ties_differ": any(not candidate_returns[k].loc[w.test_start:w.test_end].equals(te) for k in tied)})
    oos = pd.concat(oos_parts).sort_index() if oos_parts else pd.Series(dtype=float)
    oos = oos[~oos.index.duplicated(keep="first")]
    return oos, pd.DataFrame(rows)


def oos_segments(r: pd.Series, windows: list[Window]) -> pd.DataFrame:
    """Per-window OOS stats for a fixed-rule strategy (BT panel 'walk-forward OOS segments')."""
    rows = []
    for w in windows:
        seg = r.loc[w.test_start:w.test_end].dropna()
        if seg.empty:
            continue
        rows.append({"test_start": w.test_start, "test_end": w.test_end, "sharpe": sharpe(seg),
                     "return": float((1 + seg).prod() - 1), "days": len(seg)})
    return pd.DataFrame(rows)


def purged_train_mask(sample_dates: pd.DatetimeIndex, label_end: pd.DatetimeIndex,
                      test_start: pd.Timestamp, test_end: pd.Timestamp, embargo_days: int) -> np.ndarray:
    """Training rows allowed for a test window [test_start, test_end].

    A row is dropped if its label window [sample_date, label_end] overlaps the test window (purge),
    or if it starts within ``embargo_days`` after the test window ends (embargo).
    """
    sd = pd.DatetimeIndex(sample_dates)
    le = pd.DatetimeIndex(label_end)
    in_test = (sd >= test_start) & (sd <= test_end)
    overlaps = (sd <= test_end) & (le >= test_start)
    embargo = (sd > test_end) & (sd <= test_end + pd.Timedelta(days=embargo_days))
    return ~(in_test | overlaps | embargo)
