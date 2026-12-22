# network: statistical arbitrage and the structure between stocks

Status: theory section written BEFORE the first test (the panel did not exist yet). Results are appended below it.

## 1. What is known (papers)
| Paper | What it says | What it means here |
|---|---|---|
| Avellaneda & Lee 2010, [Stat arb in the US equities market](https://math.nyu.edu/~avellane/AvellanedaLeeStatArb071008.pdf) | PCA residual + OU s-score. Net Sharpe 1.44 in 1997-2007, about 0.9 after 2002 | Public since 2008; baseline must be re-measured |
| Guijarro-Ordonez, Pelger, Zanotti 2021, [arXiv 2106.04028](https://arxiv.org/abs/2106.04028) | OU+threshold is ~4x worse than a learned policy on the same residuals | The path shape and the rule matter, not only the residual |
| Epstein et al. 2025, [arXiv 2510.11616](https://arxiv.org/abs/2510.11616) | At 5 bps the PCA+OU rule has a NEGATIVE net Sharpe in 1998-2021 because of turnover | Prior for the baseline: gross positive, net negative |
| Da, Liu, Schaumburg 2014, [NY Fed sr513](https://www.newyorkfed.org/research/staff_reports/sr513.html) | Reversal lives inside industries, in the part not explained by cash-flow news | Fade residuals, not raw returns; exclude news |
| Medhat & Schmeling 2022, [summary](https://alphaarchitect.com/2022/06/short-term-momentum/) | Monthly: low turnover reverses, high turnover continues | High abnormal volume = information, do not fade |
| Campbell, Grossman, Wang 1993, [NBER w4193](https://www.nber.org/papers/w4193) | Daily, large names: high volume = more reversal | OPPOSITE sign to the row above. The data decides, and the sign is a real test |
| Dai, Medhat, Novy-Marx, Rizova 2024, [NBER w30917](https://www.nber.org/papers/w30917) | Volatility makes reversal faster, low turnover makes it last longer | Horizon is part of the signal |
| Nagel 2012, [NBER w17653](https://www.nber.org/papers/w17653) | Reversal profit = pay for liquidity, tracks VIX | Expect returns clustered in stress |
| Anton & Polk 2014, [Connected Stocks](https://personal.lse.ac.uk/polk/research/ConnectedStocks.pdf) | Stocks with common owners co-move without news, then revert | Flow-driven co-movement is visible in the correlation matrix |
| Bun, Bouchaud, Potters 2016, [arXiv 1610.08104](https://arxiv.org/abs/1610.08104); Allez & Bouchaud 2012, [1203.6228](https://arxiv.org/abs/1203.6228) | How much of eigenvector motion is noise | A null for "the matrix rotated" |
| Bennett, Cucuringu, Reinert 2022, [arXiv 2201.08283](https://arxiv.org/abs/2201.08283) | Lead-lag as a directed graph, clusters, signal | Known; Hodge is used on sectors in [2408.12839](https://arxiv.org/abs/2408.12839) |
| de Lataillade et al. 2012, [arXiv 1203.5957](https://arxiv.org/abs/1203.5957) | Linear costs: trade only outside a threshold; band ~ cost^(1/3) | Trading rule used below |

(Entries taken from abstracts/summaries except 2106.04028 and 2510.11616, whose text was searched.)

## 2. Common set-up
Out-of-sample residuals. With V_k the top-k eigenvectors of the trailing 252-day correlation matrix of the members
(estimated through t-1), z = r/sigma: `eps_t = sigma * (I - V V') z_t`.
Residual log price: `x = m + u`, m a martingale (information), `du = -kappa u dt + lambda dq` (liquidity demand q).
Then `E[eps_{t+1..t+h} | eps_t, z_t] = -(1 - e^{-kappa h}) * pi(z_t) * eps_t`, with pi = share of the move that is transitory.
Size: residual vol ~1.7%/day, kappa*pi ~1-2% => 2-4 bps/day per sigma. An outer-quintile book makes ~5-8 bps/day gross
at first and pays 10 bps a round trip. So a daily fade must lose after costs; only low turnover and high pi can live.

## 3. Hypotheses, signs, placebos
**H0 baseline (Avellaneda-Lee).** Gross Sharpe > 0, net <= 0. The other side: nobody new; crowded since 2008.

**H1 liquidity-only fade.** pi(z) differs across moves. Features known at the close: gap share of the move (news arrives when
the market is shut), abnormal volume, abnormal trade size.
- Predict: moves made intraday, on normal volume, revert; gap moves on heavy volume do not (or continue).
- Loser: the institution that must finish an order today and pays for immediacy.
- Placebo: shuffle z among stocks with similar eps the same day: the conditional edge must vanish. Index ETFs: absent.

**H2 who closes the gap (error correction on a graph).** W = row-normalised kNN graph of residual correlation. A spread between i
and its neighbours closes either because i was wrong (liquidity) or because the neighbours are late (information):
`E[eps_i,t+] = -a * pi_i * eps_i + b * sum_j W_ij (1 - pi_j) eps_j`.
Note: pure (mass-conserving) heat diffusion, `(e^{-sL} - I) eps`, IS reversal against neighbours; it cannot separate the two.
- Predict b > 0, stronger when the neighbours' move was an information move (gap, volume) and i itself traded little.
- Placebo: relabel the nodes of W at random (same degrees): b must be 0.

**H3 emergent modes (rotation).** A basket flow p with impact adds `s_f^2 (Lp)(Lp)'` to the covariance. So the top eigenvector g of
the short-window covariance measured against the long-window one (generalised eigenproblem) is the footprint of the flow, and
the recent return along g is price pressure, not news.
- Predict: positions `-sign(recent return along g) * g` earn money after the flow ends (weeks), possibly lose while it runs.
- Placebo: a stable mode (generalised eigenvalue near 1) with the same recent return must not revert.

**H4 Hodge split of lead-lag.** A = antisymmetric lead-lag matrix on a complete graph. Its gradient part is
`A_ij = phi_i - phi_j`, phi = row mean. The forecast for j is `sum_i r_i (phi_i - phi_j) = const - phi_j * N * mean(r)`.
**So the whole gradient part, cross-sectionally, is just "slow stocks have a delayed market beta".** Only the cyclic part can contain
new stock-to-stock prediction, and it is mostly noise at N^2 parameters / 252 days.
- Predict: gradient part small and equal to a delayed-beta trade; cyclic part zero at the daily scale.
- Placebo: time-reversed A flips the sign of the gradient part.

**Trading rule.** Band: hold `w_t = clip(w_{t-1}, target - b, target + b)`. Longer holding must raise net Sharpe up to
about the signal's half-life, then lower it.

## 4. Results (running log)
- H0 baseline: PCA15+OU gross Sharpe 0.43, net -0.90 (5 PCs: 0.52 / -0.68; top 300 names: gross -0.03; at the close: 0.32 / -1.06).
  Breakeven 2.8 bps a side. Only 2020 was positive. As predicted by the literature: the public version is dead after costs.
- H1/H2 one-day shocks (trials 280-293, daily regressions): own-move reversal has the right sign but |t| <= 1.5; the volume
  interaction flips sign between halves; neighbours' gap spills over at t 1.5 on day one and is gone afterwards; placebo graph ~0.
