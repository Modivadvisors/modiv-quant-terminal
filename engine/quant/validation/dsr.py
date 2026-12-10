"""Probabilistic and Deflated Sharpe Ratio (Bailey & López de Prado, 2014).

Adapted from the step-by-step implementation in ML4T 3rd ed., ``16_strategy_simulation/
12_dsr_validation.py`` (MIT License, (c) Stefan Jansen). Everything is computed in **native
(per-period) Sharpe units**; annualized inputs are converted with √periods_per_year.

    SR₀ = √V[SRₙ] · ((1 − γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e)))        γ = Euler–Mascheroni
    DSR = Φ( (SR̂ − SR₀)·√(T − 1) / √(1 − γ₃·SR̂ + ((γ₄ − 1)/4)·SR̂²) )

γ₃ = skewness and γ₄ = (non-excess) kurtosis of the strategy's returns. N = number of trials
(every variant ever tried, rejected ones included). V = variance of the trials' Sharpe ratios.
"""

from __future__ import annotations

import numpy as np
from scipy import stats

EULER_GAMMA = 0.5772156649015329


def expected_max_sharpe(var_trials_native: float, n_trials: int) -> float:
    """SR₀: the Sharpe you'd expect the best of N skill-less trials to show (native units)."""
    if n_trials <= 1 or var_trials_native <= 0:
        return 0.0
    z1 = stats.norm.ppf(1.0 - 1.0 / n_trials)
    z2 = stats.norm.ppf(1.0 - 1.0 / (n_trials * np.e))
    return float(np.sqrt(var_trials_native) * ((1 - EULER_GAMMA) * z1 + EULER_GAMMA * z2))


def probabilistic_sharpe(sr_native: float, sr_benchmark_native: float, n_obs: int,
                         skew: float = 0.0, kurt: float = 3.0) -> float:
    """PSR: probability that the true Sharpe exceeds the benchmark, given T observations."""
    if n_obs < 2:
        return 0.0
    denom = 1.0 - skew * sr_native + ((kurt - 1.0) / 4.0) * sr_native**2
    z = (sr_native - sr_benchmark_native) * np.sqrt(n_obs - 1) / np.sqrt(max(denom, 1e-12))
    return float(stats.norm.cdf(z))


def deflated_sharpe(
    sr_annual: float,
    n_obs: int,
    n_trials: int,
    var_trials_annual: float,
    skew: float = 0.0,
    kurt: float = 3.0,
    periods_per_year: int = 252,
) -> dict:
    """DSR from annualized inputs. Returns the probability and its components (for the BT panel)."""
    a = np.sqrt(periods_per_year)
    sr = sr_annual / a
    var_native = max(var_trials_annual, 0.0) / periods_per_year
    sr0 = expected_max_sharpe(var_native, n_trials)
    dsr = probabilistic_sharpe(sr, sr0, n_obs, skew, kurt)
    return {"dsr": dsr, "sr0_annual": sr0 * a, "sr_annual": sr_annual, "n_trials": int(n_trials),
            "n_obs": int(n_obs)}
