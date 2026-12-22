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
- H1/H2 on moves accumulated over 5 and 21 days (trials 294-303): own 5-day reversal t -1.6..-2.0 (worth ~3 bps a week per sd: below
  costs). High-volume monthly moves continue (t 2.6, both halves; known: short-term momentum). Neighbours' push is not reliable.
  The one large number: **the overnight return of a stock's peer group over the last month reverses over the next month**
  (t -3.3, both halves), while the stock's own overnight return does not matter. It was found among ~70 coefficients, so a
  t of 3.3 is close to what luck gives (expected max |t| ~2.7). It becomes H5 and gets its own test with fresh predictions.

### H5 (written after trial 303, before its portfolio tests): theme demand at the open
Buyers who want a *theme* (retail, thematic ETF creations, overnight macro bets) trade at or before the open and pay up for all its
members at once. Within-industry stat arb is neutral to the theme, so nobody who watches single names corrects it. Correction
comes slowly from allocators. Signal: `s_i = -sum_j W_ij * (21-day residual gap return of j)`, W from the correlation graph.
Predictions: (a) portfolio gross Sharpe > 0 in both halves with low turnover; (b) random graph: zero; (c) the intraday part of
the peers' return is weaker; (d) it is not the one-month reversal or low-vol factor (alpha t).
- H5 book (trials 311-316): gross 0.35, net -0.02, halves 0.36/-0.27. Random graph -0.44 gross, intraday part 0.05 gross. The sign and
  the placebo agree with the story, but the size does not: the t of 3.3 was mostly luck plus overlapping windows. **Not an edge.**
- H3 emergent modes (330-331): 3.9 modes a day sit above the random-matrix edge, so rotation is real, but fading them earns gross 0.32 and
  fading everything BUT them earns 0.40. The placebo is as good: rotation does not mark flows. **Rejected.**
- H4 Hodge (332-333): gradient gross 0.21, cyclic gross 0.63, breakeven 0.4 and 1.0 bps at 100%+ daily turnover. The theorem holds
  (gradient = delayed beta, no money in it); the cyclic part has a trace of signal, 5-12x too small for our costs. **Rejected.**

### H6 (written before testing): trade only what pays its own cost
All weak pieces have a sign and a size. Combine the 14 pre-declared features of trials 294-303 (no selection) with walk-forward
coefficients (daily cross-sectional regressions known h days ago, each shrunk by t^2/(1+t^2)), forecast in return units
`mu_i = sigma_i * b'x_i`, and open only when `|mu_i| > round-trip cost`, close when mu changes sign (optimal-stopping form for linear costs).
Predictions: turnover falls by 5x or more, gross per trade > 10 bps, profits sit in high residual-vol names and stressed markets.
If net Sharpe is still < 0.5, daily price/volume residuals in liquid US stocks have no tradeable edge for us.
