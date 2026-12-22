# network: statistical arbitrage and the structure between stocks

Status: finished. Verdict: **no tradeable edge found, no finalist.** Sections 1-3 were written before the first test; results follow.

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
  the placebo agree with the story, but the size does not: the t of 3.3 was probably luck plus overlapping windows. **Not an edge.**
- H3 emergent modes (330-331): 3.9 modes a day sit above the random-matrix edge, so the correlation matrix does move more than a Gaussian null allows (fat tails and volatility clusters also lift eigenvalues, so this alone does not prove rotation), but fading them earns gross 0.32 and
  fading everything BUT them earns 0.40. The placebo is as good: rotation does not mark flows. **Rejected.**
- H4 Hodge (332-333): gradient gross 0.21, cyclic gross 0.63, breakeven 0.4 and 1.0 bps at 100%+ daily turnover. The theorem holds
  (gradient = delayed beta, no money in it); the cyclic part has a trace of signal, 5-12x too small for our costs. **Rejected.**

### H6 (written before testing): trade only what pays its own cost
All weak pieces have a sign and a size. Combine the 14 pre-declared features of trials 294-303 (no selection) with walk-forward
coefficients (daily cross-sectional regressions known h days ago, each shrunk by t^2/(1+t^2)), forecast in return units
`mu_i = sigma_i * b'x_i`, and open only when `|mu_i| > round-trip cost`, close when mu changes sign (optimal-stopping form for linear costs).
Predictions: turnover falls by 5x or more, gross per trade > 10 bps, profits sit in high residual-vol names and stressed markets.
If net Sharpe is still < 0.5, daily price/volume residuals in liquid US stocks have no tradeable edge for us.
- H6 (trials 347-352): k15/h20 net 0.20, gross 0.54, breakeven 11.3 bps, halves -0.21/0.59; k15/h5 net -0.04; market-only residuals
  net -0.33 and -0.40. The rule did what was predicted for turnover and edge per trade (breakeven 2.8 -> 11.3 bps), and that is still not enough.

### H7 (written before testing): be the liquidity provider only when it is scarce
Nagel 2012: the reward for providing liquidity rises with stress. Scale the 5-day residual reversal book by
`g_t = clip(disp_t / median_252(disp) - 1, 0, 1)`, disp = cross-sectional sd of residual returns, 10-day mean (known at the close).
Prediction: gross per unit of turnover at least twice the unconditional one, in both halves. Contrast: the same book run only in
calm times (`g = 1 if disp < median`) earns about zero gross. Also: long-only and index-hedged versions of the best H6 book.
- H7 (trials 353-355): the mechanism holds, the money does not. Always on: gross 0.72, net -1.18, breakeven 3.3 bps. Scarce liquidity: breakeven
  **18.1 bps**, gross 0.62, net 0.32. Calm: breakeven 0.2 bps, gross 0.05. But the hot book is 2020 (net 1.08); halves 0.48/-0.17, the other years
  are at or below zero, alpha t 0.7. It is the known reversal factor, timed.
- H6 long leg with SPY hedge (356): net -0.06, gross 0.12. Long-only (357): net 0.41 with alpha t -0.1 and -53% drawdown: that is market beta.

### H1 again, where there is power (written before testing)
In scarce-liquidity times only (g_t above), fade the 5-day intraday part and the 5-day gap part separately.
Prediction (H1): the intraday book has the higher breakeven; the gap book (news) has gross near zero.
- Split (trials 360-361): intraday part breakeven 16.4 bps, net 0.27, halves 0.36/0.15; gap part breakeven 6.1 bps, net -0.25. H1's ranking
  holds when liquidity is scarce (gross Sharpes are equal at 0.58; the gain is in edge per trade), but it is not tradeable alone.

### H8 local liquidity scarcity on the graph (written before testing)
Capital that provides liquidity is specialised (sector desks, sector pairs books). If so the price of immediacy is LOCAL: it rises for i when
the *neighbours* of i are stressed, even if the market is calm. With `a_j` = 10-day mean |eps_j|, `rho_j = a_j / median_252(a_j)`,
`L_i = sum_j W_ij rho_j` (i itself excluded), size the intraday-part reversal by `clip(L_i - 1, 0, 1)`.
i's OWN stress is different: it usually means news about i, so sizing by `clip(rho_i - 1, 0, 1)` must work less well.
Predictions: (a) breakeven >= the global version and profit less concentrated in 2020; (b) random graph: worse than the true graph (it only sees
the global level); (c) own stress: worse than neighbours' stress; (d) still positive with global stress divided out.
- H8 (trials 362-365): **rejected.** Neighbour stress breakeven 9.1 bps, net 0.04; random graph 8.5 / -0.01 (the same); own stress 7.9 / -0.05;
  neighbour stress with the global level divided out 2.3 / -1.22. The price of immediacy is set market-wide, not neighbourhood by neighbourhood.

## 5. Summary table (36 logged trials: 26 books, 10 regression looks; none passes `gates()`)
See trials/network.jsonl for every number. Sharpe net / gross / at 2x cost.
| Idea | Best book | net | gross | 2x | alpha t | halves | Verdict |
|---|---|---|---|---|---|---|---|
| H0 PCA+OU (public) | 5 PCs | -0.68 | 0.52 | -1.88 | -2.8 | -0.24/-1.10 | dead after costs |
| H1/H7 liquidity-only fade in scarce liquidity | residual reversal, hot | 0.32 | 0.62 | 0.02 | 0.7 | 0.48/-0.17 | true mechanism, 2020 only, known factor |
| H1/H7 intraday part only, hot | | 0.27 | 0.58 | -0.04 | 0.4 | 0.36/0.15 | same |
| H2 graph error correction | regressions | | | | | | neighbour terms not reliable |
| H3 emergent modes | fade | -0.30 | 0.32 | -0.92 | -0.8 | -0.12/-0.53 | placebo as good |
| H4 Hodge | cyclic part | -4.72 | 0.63 | -9.93 | -13.2 | -5.96/-3.77 | 1 bp breakeven |
| H5 peers' overnight demand | fade | -0.02 | 0.35 | -0.39 | 0.4 | 0.36/-0.27 | t 3.3 in regressions was probably luck |
| H6 forecast that pays its own cost | k15, 20 days | 0.20 | 0.54 | -0.13 | 0.1 | -0.21/0.59 | rule works, signal too small |
| H6 long-only | | 0.41 | 0.51 | 0.32 | -0.1 | 1.14/-0.07 | market beta |
| H8 local scarcity | neighbours | 0.04 | 0.66 | -0.59 | -0.5 | 0.19/-0.61 | same as random graph |

## 6. What we learned
1. Residual reversal still exists gross (0.4-0.8) but earns about 3 bps a side against 5-12 bps of cost. In the top 300 names it is gone.
2. The premium is paid for scarce liquidity: breakeven 18 bps when residual dispersion is high, 0.2 bps when calm. One episode (2020)
   carries it, so eight years hold about one independent observation. Not a basis for capital.
3. Structure (graph, rotation, Hodge) adds nothing over its placebo at the daily scale. The Hodge result is general: on a complete graph
   the gradient part of any lead-lag matrix is a delayed-beta trade.
Caveats: the regression t-stats at 20 days use overlapping windows. H6-H8 were designed after seeing earlier dev results. Parameters were not
swept (nothing was close enough to justify it), so flatness is untested. Half-hour data was not used (still downloading).
`simulate` charges changes in target weights only. Trading back to target after price drift is free there: 2.2% of the book a day in the H6 book, ~0.4%/yr.

## 7. Next steps
1. The execution side: on half-hour bars, test whether a passive order in the direction of the fade (earning the spread instead of paying it)
   changes the sign. The gross edge is ~3 bps a side always and ~18 in stress, so cost, not signal, is the lever.
2. Use the dispersion gauge as an overlay for other books: when it is high, let them trade against residual moves (delay buys of today's
   residual winners, hurry buys of losers). It costs no extra turnover.
