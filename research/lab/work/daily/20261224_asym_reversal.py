"""Do price rises and price falls reverse at different speeds, by enough to pay costs?
Theory, predictions and pass marks: notes/asym_reversal.md (written before the first run)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

LAB = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(LAB), str(LAB / "work" / "network")]
import lab
import net

WHO, HYP = "daily", "Price rises are corrected slowly because shorting is hard; falls are corrected fast by bargain hunters"
FAST, SLOW = 3, 21           # half-lives in days, fixed in advance
LAW = np.sqrt(np.pi / 2) / 2  # breakeven cost a side = LAW x transitory share x residual volatility
NAMES = ["up_fast", "up_slow", "down_fast", "down_slow", "vol", "gap_fast", "gap_slow"]  # gap = falls minus rises


def age(x, hl):
    """Sum of past shocks, each decayed with half-life hl. Day t's own shock counts in full."""
    phi, out, s = 0.5 ** (1 / hl), np.zeros_like(x), np.zeros(x.shape[1])
    for t in range(len(x)):
        s = phi * s + x[t]
        out[t] = s
    return out


def states(eps):
    """Pending reversal of rises and falls (both >= 0), at two speeds, scaled by the decay rate so a slope IS a transitory share."""
    e, out = np.nan_to_num(eps), []
    for part in (np.maximum(e, 0), np.maximum(-e, 0)):
        out += [age(part, h) * (1 - 0.5 ** (1 / h)) for h in (FAST, SLOW)]
    return out


def known_vol(eps):
    return pd.DataFrame(eps).rolling(63, min_periods=40).std().to_numpy()


def target(d):
    """What an order placed after the close of t earns: next open to the open after it."""
    return ((1 + d.intra.shift(-1)) * (1 + d.gap.shift(-2)) - 1).to_numpy()


def newey(b, lags=21):
    b = b[np.isfinite(b)]
    e, n = b - b.mean(), len(b)
    v = e @ e + 2 * sum((1 - k / (lags + 1)) * (e[k:] @ e[:-k]) for k in range(1, lags + 1))
    return b.mean() / np.sqrt(max(v, 1e-30)) * n


def daily_slopes(y, X, ok):
    """One cross-sectional regression a day (Fama-MacBeth)."""
    out = np.full((len(y), len(X)), np.nan)
    for t in range(len(y)):
        i = ok[t] & np.isfinite(y[t])
        for x in X:
            i = i & np.isfinite(x[t])
        if i.sum() >= 100:
            A = np.column_stack([np.ones(i.sum()), *[x[t, i] for x in X]])
            out[t] = np.linalg.lstsq(A, np.clip(y[t, i], -0.5, 0.5), rcond=None)[0][1:]
    return out


def shares(name, eps, y, ok, sig, looks):
    B = daily_slopes(y, [*states(eps), sig], ok)
    B = np.column_stack([B, B[:, 2] - B[:, 0], B[:, 3] - B[:, 1]])
    f = np.isfinite(B[:, 0])
    half = np.flatnonzero(f)[f.sum() // 2]
    res = {}
    for j, k in enumerate(NAMES):
        b = B[:, j]
        res |= {k: np.nanmean(b), f"{k}_t": newey(b), f"{k}_h1": np.nanmean(b[:half]), f"{k}_h2": np.nanmean(b[half:])}
    n = lab.log_trial({"who": WHO, "name": name, "hypothesis": HYP, "execution": "none", "descriptive": True, "sharpe": float("nan"),
                       "looks": looks, "days": int(f.sum()), **{k: float(v) for k, v in res.items()}})
    print(f"[trial {n}] {name}, {int(f.sum())} days")
    for k in NAMES:
        print(f"   {k:10s} {res[k]:8.4f}  t {res[k + '_t']:5.1f}  halves {res[k + '_h1']:.4f} / {res[k + '_h2']:.4f}", flush=True)
    return res


def borrowed_signs(eps, seed=0):
    """Placebo: every stock keeps the size of its own moves, but takes the direction from another stock, fixed for the whole sample."""
    p = np.random.default_rng(seed).permutation(eps.shape[1])
    s = np.sign(eps[:, p])
    return np.abs(eps) * np.where(np.isfinite(s) & (s != 0), s, 1.0)


def main(d=None, looks=5):
    d = d or lab.load()
    ok, y = d.stocks.to_numpy(), target(d)
    eps = net.residuals(d.ret.to_numpy("float32"), ok, d.adv.to_numpy("float32"))[0][0].astype(float)
    ok = ok & np.isfinite(eps)
    sig, cost = known_vol(eps), d.cost_bps.to_numpy()
    m_sig, m_cost = np.nanmedian(sig[ok]), np.nanmean(cost[ok])
    need = m_cost / 1e4 / (LAW * m_sig)
    print(f"median residual volatility {m_sig:.4f}, mean cost {m_cost:.1f} bps a side: a leg needs a transitory share above {need:.3f}")
    r = shares("asym-reversal-shares", eps, y, ok, sig, looks)
    p = shares("asym-reversal-placebo-borrowed-signs", borrowed_signs(eps), y, ok, sig, looks)

    def leg(k, sign):
        return sign * r[k] > need and sign * r[k + "_t"] > 3 and min(sign * r[k + "_h1"], sign * r[k + "_h2"]) > 0

    a1 = r["up_slow_t"] < -3 and r["down_fast_t"] > 2 and -r["up_slow"] > r["down_slow"] and r["down_fast"] > -r["up_fast"]
    a2 = abs(p["gap_fast_t"]) < 2.5 and abs(p["gap_slow_t"]) < 2.5  # borrowed directions: rises and falls must look the same
    up, down = leg("up_slow", -1), leg("down_fast", 1)
    print("A1 asymmetry", "PASS" if a1 else "FAIL", "| A2 placebo", "PASS" if a2 else "FAIL",
          "| A3 rises pay", "PASS" if up else "FAIL", "| A3 falls pay", "PASS" if down else "FAIL")
    if not (a1 and a2 and (up or down)):
        print("No trading rule is run (notes/asym_reversal.md, section 4)")
        return r, p
    s = states(eps)
    score = pd.DataFrame(np.where(ok, s[2] * down - s[1] * up, np.nan), d.close.index, d.close.columns)
    w = lab.neutral(score, d.stocks, gross=0.6, q=0.1)  # 30% long, 30% short: the engine's short cap
    t = lab.test("asym-reversal-book", w, d, who=WHO, hypothesis=HYP)
    print("gates:", lab.gates(t) or "PASS")
    return r, p


if __name__ == "__main__":
    main()
