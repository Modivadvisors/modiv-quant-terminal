# macro: cross-asset structure, volatility and timing

Status log. Sections 1-3 were written BEFORE the first test (see trial timestamps in `trials/macro.jsonl`).

## 1. Literature (what is known)
Access note: arxiv, SSRN, Fed and university hosts were blocked by the session's network settings, so these were read only as
search extracts/abstracts, NOT in full. Numbers quoted are second-hand.

| Source | Known | What I add |
|---|---|---|
| Etula, Rinne, Suominen, Vaittinen, *Dash for Cash*, RFS 33(1) 2020 (https://academic.oup.com/rfs/article/33/1/75/5494694) | Institutions sell before the last trade date that settles by month-end; stocks and bonds rebound after | Entry day is a *function of the settlement rule* (T+3 until 2017-09-04, T+2 after), so the date must move by itself. Not fitted |
| Hartley & Schwarz, *Predictable End-of-Month Treasury Returns*, 2019 (https://rodneywhitecenter.wharton.upenn.edu/wp-content/uploads/2019/12/17-19.Schwarz.pdf) | Coupon Treasury excess returns are concentrated in the last days of the month; weaker 2015-18 | Put on the same inventory clock as the equity cash flow and the auction supply |
| Lou, Yan, Zhang, RFS 26(8) 2013 (https://researchonline.lse.ac.uk/id/eprint/43120); Somogyi, Wallen, Xu 2025 | Yields rise before, fall after auctions; the inverse V is reported GONE after 2010 | Use the 2001-2006 suspension of the 30y bond as a placebo; expect weak or nothing after 2010 |
| Harvey, Mazzoleni, Melone, NBER w33554 (https://www.nber.org/papers/w33554) | Stock-overweight drift predicts about -17 bp next-day equity return | Only as the third flow on the clock |
| Cheng, *The VIX Premium*, RFS 32(1) 2019 (https://econpapers.repec.org/RePEc:oup:rfinst:v:32:y:2019:i:1:p:180-227.) | VIX futures premium falls when risk rises; premium predicts futures returns | Premium read from index forward variance; equity beta removed, so only insurance is left |
| Johnson, JFQA 2017 (https://www.cambridge.org/core/product/56572D1F060448571BD8F597C732D9C3) | VIX slope carries the price of variance risk | Benchmark for M3 |
| Moreira & Muir, NBER w22208 (https://www.nber.org/papers/w22208.pdf) | Vol-managed portfolios earn alpha | M2 predicts the *future flow* of vol-managed money, not its level |
| Capital-structure arbitrage (Yu, FAJ 2006), stock-bond correlation (Molenaar et al. 2023) | Single-name credit/equity gaps close weakly; correlation follows inflation | M4 at index level with an estimate of which side closes; M5 |

## 2. Theory
Common base: competitive intermediaries with CARA risk aversion g and capacity k hold inventory I_t of an asset with variance s^2.
Market clearing gives **E_t[r_{t+1}] = (g/k) s^2 I_t**. Known, price-insensitive customer flow q_t moves I_{t+1} = I_t - q_t. The
sign of expected return is the sign of the inventory customers have *already* pushed on dealers and will take back.

### M1. Settlement clock
Business day 0 = last trading day of the month; settlement lag S = 3 before 2017-09-05, 2 after.
- Cash: payers need cash the morning of day 0, so the last useful sale is day -(S+1). I_equity peaks there, and is worked off
  until payees have reinvested (day +3). Predict E[r_SPY] > 0 on days -S..+3; <= 0 on the four days before. Pinned, no fitted parameter.
- Duration: index funds must buy the month's extension at the day-0 close; dealers pre-position. Predict E[r_TLT] > 0 on days -3..0,
  size proportional to duration (SHY ~ 0, IEF < TLT), and partial reversal on +1..+4.
- Auctions: 10y/30y come in the second week (rule: second Thursday = 30y). Predict r_TLT < 0 in the 3 days to it, > 0 in the 5 after.
  Placebo: no 30y was sold 2001-11..2006-01.
- Placebos: same windows moved to mid-month (+/-10 days); GLD and FXY (no such flow) near zero; after 2017-09 day -3 must stop paying.
- Size guess: 5-15 bp/day in SPY for ~7 days, 5-10 bp/day in TLT for 4 days => stand-alone Sharpe 0.5-0.8 each.

### M2. Vol-control flow forecast
Risk-control products hold E_t = min(1.5, s*/shat_t), shat^2 = max of two EWMAs (lambda .94, .97: the published S&P convention).
Given forecast variance v (from VIX^2 times the past mean ratio of realised to implied variance),
E[shat^2_{t+h}] = l^h shat^2_t + (1-l^h) v, hence a *known in advance* flow F_t = E[E_{t+h}] - E_t. Sellers/buyers are forced and
price-insensitive. Predict r_SPY rises with F_t. Discriminating: F is high when trailing vol > implied, exactly where the variance risk
premium is LOW, so the VRP theory predicts the opposite sign. Placebo: the same construct on GLD should be zero.

### M3. Insurance price with the equity bet removed
Forward vol Fwd^2 = (93 VIX3M^2 - 30 VIX^2)/63. Premium p_t = ln Fwd_t - ln E_t[VIX_{t+21}], expectation from an expanding AR on ln VIX.
Expected return of long VIX futures = -p_t per month. Hold short vol (SVXY) when p>0, long (VIXY) when p<0, and offset the SPY beta.
Buyer of insurance is on the other side and accepts losing. Predict return monotone in p; Sharpe after beta removal lower but positive.
If beta removal kills it, the "vol premium" is only the equity premium.

### M4. Credit/equity/rates triangle
z_t = decayed sum of residuals of HYG on (SPY, IEI). ECM: dHYG = -a_c z, dSPY = +a_e z, d(IEI) = +a_r z. Trade by the estimated a's.
Placebo: LQD residual (rates-dominated) should show the smaller effect. Predict credit side closes (HYG is the less liquid claim).

### M5. Which hedge works
Posterior of rho(SPY,TLT) from a Beta-type discounted filter; expected hedge benefit = -rho s_e s_b - carry cost. Share of the
defensive sleeve moves from TLT to {GLD, UUP, SHY} as P(rho>0) rises. ONE regime change (2021-22) in the ETF era: a claim about
risk, not a testable alpha. Benchmark: plain inverse vol.

## 3. Rules of evidence set in advance
Pre-2016 ETF data (2002-2015) is the out-of-sample check, evaluated with the same frozen rules. Effective bets: M1 about 12/yr per leg;
M2 about 6-10/yr; M3 about 4-8/yr; M4 about 20/yr; M5 about 1 in total. Benchmarks: SPY, 60/40, inverse vol at equal vol.

## 2b. Second-round theory (written after M1-M4 first results, before the tests below)
- **M6, insurance by horizon.** Literature (Dew-Becker, Giglio, Le, Rodriguez 2017) says investors pay for protection against *realised* variance at
  short horizons and almost nothing for news about distant variance. So the right hedge for selling front insurance is the mid-curve, whose
  premium is ~0, not SPY, which costs the equity premium. Book: long SVXY (short front), long VIXM sized by rolling beta to cancel vol
  risk; on only while VIX < VIX3M (the insurer is paid carry). Predict SR > hedged-with-SPY version; equity alpha positive; ~0 when gate is reversed.
- **M7, flow composite.** L1 SPY days -3..+3, L2 TLT -3..0 long and +1..+4 half short, L3 rebalancing (sign of month-to-date SPY minus TLT at day -5;
  long the loser, short the winner on days -4..0). Equal risk, no weights fitted.
- **V, vote audit.** Do the fund's six risk-off votes lower risk only, or lower return too? Predict: votes built on *fear prices*
  (VIX high, inversion) cut exposure when it is best paid; votes built on *realised trend/vol* cut risk.

## 2c. Third-round theory: M8, option-implied Kelly (written before its test; motivated by the M2 rejection and the vote audit, so 2003-2023 is not virgin)
Martin (2017, QJE, "What is the Expected Return on the Market?") shows that under the negative correlation condition E_t[R_m] - R_f >= R_f * SVIX_t^2, tight for a
log investor. The growth-optimal share is f* = (E[R]-R_f)/Var_t. Put the two together: **f_t = IV_t^2 / E_t[RV]**, no fitted parameter.
Option prices give the numerator (what the insured pay), realised variance gives the denominator (the risk actually borne). The other
side: option buyers / forced de-leveragers. It is neither "cut when VIX is high" nor pure vol targeting: high VIX with calm tape = lever
up; high VIX with an even wilder tape = cut.
E_t[RV] = EWMA(.94), the RiskMetrics constant. Scale c is set by risk budget only (expanding mean of f = 1), cap 1.5.
Predictions: (i) beats buy&hold, 1/RV (Moreira-Muir) and IV^2 alone at equal risk; (ii) overlay (f-1)*SPY has SR>0 in 1993-2002, 2003-2015, 2016-2023;
(iii) placebo: for GLD (GVZ), USO (OVX) the own-variance ratio should NOT help, because their premium is a covariance, not their variance;
(iv) with VXEEM/EEM it should help partly. Size: overlay SR about 0.3-0.5. As a timing overlay on one asset it can NOT reach the gates alone.

## 2d. Fourth-round theory (written before its tests)
**M5 made concrete.** Six-asset inverse-vol book (SPY, EFA, EWC, IEF, TLT, GLD). Sigma_t from a discounted Wishart filter (conjugate Bayes): vol half-life 63d,
correlation half-life 126d, prior = zero correlation worth 63 days. Equal-risk-contribution weights then shrink TLT/IEF automatically as the posterior
correlation with stocks turns positive. Prediction: same return, lower drawdown in 2022; SR gain over inverse vol small (<0.15) because there is one regime change.
**Regime audit.** Scale the same book by (B) the fund's six-vote label 1/.75/.4, (C) realised-vol target only, (D) votes without the two fear-price votes.
Prediction from the vote audit: C, D >= B, because fear-price votes sell when insurance is dear.
**M9, combined sleeve.** Equal risk in M6 (gate, half mid-curve hedge), L1, L2. These legs were chosen after seeing 2016-23, so its dev Sharpe is
biased upward; 2011-2015 is only a partial check.

## 2e. M10, entropy of the cross-section (written before its test)
Market variance = average correlation x average stock variance. Pollet & Wilson (2010) argue only the correlation part is aggregate risk, so it should carry
the premium. Define H_t = entropy of the eigenvalue shares of the 63d correlation matrix of the 200 most liquid stocks that day, normalised by log(rank).
Low H = crowded into one bet. Predictions: (i) low H raises *future realised variance* beyond EWMA variance (early warning); (ii) low H means
higher, not lower, SPY return (risk is paid). Placebo: average stock variance should not predict return once H is included. About 8 x 12/3 = 32
independent observations: this can inform risk, never pass as alpha.

## 4. Results (all net, 5 bp a side, next-open execution; SR = Sharpe; "aT" = alpha t)
aT on the long history is against SPY, TLT, GLD, HYG and the SPY overnight gap; "official" aT is lab.py's ten factors, 2016-23. SRs are not in excess of cash.

| Idea | Pre-2016 SR | 2016-23 SR | aT 2016-23 | Verdict |
|---|---|---|---|---|
| M1 month-end SPY, unscaled | 0.57 | 0.63 | 0.8 | Effect real but small; mechanism as stated REJECTED |
| M1 same, vol-scaled (official) | 0.55 | 0.34 | -0.2 | below gates |
| M1 TLT month-end long/short | 0.56 | 0.17 | 0.6 | faded; costs eat it |
| M1 auction rule, TLT | -0.07 (0.51 in 2006-10) | -0.32 | -0.6 | gone, as Somogyi et al. report |
| M2 vol-control flow | -0.59 / -0.45 | -0.61 | -1.3 | REJECTED, wrong sign in all three periods |
| M3 VIX premium, SPY-hedged (linear) | 0.29 | -0.22 | -0.5 | no insurance premium left after equity beta |
| M4 HYG residual reversion | -1.25 | -0.67 | -1.6 | gross about zero; neither side closes measurably |
| M5 Bayesian ERC | 0.72 (ivp 0.85) | 0.64 (ivp 0.67) | -2.0 | no gain |
| M6 gated front, full mid-curve hedge | -0.45 | 0.66 | 1.5 | sign flips across periods |
| M6 gated SVXY, no hedge (known idea) | 0.78 | 0.88 | 1.8 (official 1.7) | rests on ONE day, below |
| M7 flow composite | 0.73 | 0.26 | 0.1 | decays |
| M8 option-implied Kelly, overlay | -0.43 / 0.31 | -0.23 | 0.6 | REJECTED: works in one of three periods |
| M9 combined sleeve | 0.58 | 0.62 (official 0.70) | 0.9 (official 1.0) | below gates, legs picked in-sample |
| M10 entropy overlay | n/a | 0.06 | -0.8 | REJECTED: entropy predicts variance with the wrong sign |

### What the natural experiments said
- **Settlement.** If cash settlement drove the month-end rebound, it should start on day -5 under T+5, -3 under T+3, -2 under T+2. In the S&P 500 it starts on
  day -3 in all three regimes (day -4, -5 are negative under T+5; day -3 is still +18 bp under T+2, t 1.1). So the entry date does not follow
  the rule. Do not shift the date for T+1.
- **February 2018.** The gated short-vol sleeve was out because VIX/VIX3M closed at 1.016 on 2018-02-02. SVXY then opened -84% on 02-06 versus the prior
  close. Gate at 1.05: SR 0.38. Same gate one day late: SR 0.21, drawdown -36%. The 0.88 is one coin flip, not a finalist.
- **Regime audit of the fund's overlay** (inverse-vol book, 2006-23; own approximation of the engine's rules, no 20-session logic etc.): six-vote scaling changes SR by -0.06
  (bootstrap 5-95%: -0.22..0.09); plain vol targeting +0.06 (-0.05..0.17) with about a tenth of the turnover and a similar 2016-23 drawdown (-13.9% both;
  2006-15 -12.0% vs -9.5%). Neither difference is significant. SPY was better paid with VIX>25 or VIX>VIX3M than without in both halves on return,
  not consistently on Sharpe. Only the realised-vol vote was followed by lower Sharpe in both.

### Caveats
Trial count includes duplicates from reruns after crashes and two official rows that are identical (VIXM is not in the panel, so the "half-mid"
official test is the unhedged sleeve). Bucket/regression looks are logged with NaN Sharpe. TLT shorts at up to 50% and SPY hedges break the 5% short
limit, so those legs were research measurements, not tradeable books. Single-ETF weights above 25% likewise. Treasury auction dates are a second-Thursday rule, not the true calendar.
Cboe, Treasury, arxiv, Fed and SSRN hosts were blocked: indices came from Yahoo/FRED, papers from search extracts only.

## 5. Next steps
1. Shadow-compare a plain vol target with the six-vote overlay on the inverse-vol book (risk engineering, not alpha).
2. If Treasury auction data become reachable, test the concession scaled by announced size and dealer take-up, 2006-2023, before anything else on M1.
3. Do not spend more trials on single-asset equity timing: 8 years cannot reach alpha t 3 unless the true information ratio exceeds 1.1.
