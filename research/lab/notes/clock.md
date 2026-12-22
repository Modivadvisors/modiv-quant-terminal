# clock: time-of-day clienteles
_Theory section written before the first test (22 Dec). Results are appended below it._

## 1. What is known (P = primary text/abstract read, S = search summary only; most publisher sites were blocked)
| Fact | Source |
|---|---|
| Overnight return predicts overnight (+) and intraday (-) for up to 60 months; authors say costs make it unattractive | Lou, Polk, Skouras 2019 JFE, https://personal.lse.ac.uk/polk/research/TugOfWar.pdf (S) |
| Frequent "up overnight, down by day" predicts higher returns next month (daytime arbitrageurs over-correct); no net effect in China | Akbas, Boehmer, Jiang, Koch 2022 JFE, https://econpapers.repec.org/RePEc:eee:jfinec:v:145:y:2022:i:3:p:850-875 (S) |
| Same-half-hour continuation at multiples of one day, 40 days; other lags reverse within an hour | Heston, Korajczyk, Sadka 2010 JF, https://arxiv.org/abs/1005.3535 (P) |
| Reversal and momentum come from past INTRADAY returns, not overnight | Barardehi, Bogousslavsky, Muravyev, https://jacobslevycenter.wharton.upenn.edu/wp-content/uploads/2022/09/Bogousslavsky.pdf (S); Miwa 2019 (S) |
| Last-half-hour cross-sectional reversal, about 3.5 bps/day gross | Baltussen, Da, Soebhag, https://www3.nd.edu/~zda/EOD.pdf (S) |
| Closing-auction deviations revert almost fully overnight | Bogousslavsky, Muravyev 2023 JFM, https://ideas.repec.org/a/eee/finmar/v66y2023ics1386418123000502.html (S) |
| Mispricing trades earn by day and lose at the close/overnight (carry cost) | Bogousslavsky 2021 JFE, https://ideas.repec.org/a/eee/jfinec/v141y2021i1p172-194.html (S) |
| News topics explain part of the night/day gap and its continuation | Glasserman et al. 2025, https://arxiv.org/abs/2507.04481 (P) |
| State-space efficient price + inventory pressure, half-life 0.92 day | Hendershott, Menkveld 2014 JFE, https://faculty.haas.berkeley.edu/hender/price_pressures.pdf (S) |
| Low-turnover months reverse, high-turnover months continue | Medhat, Schmeling 2022, https://repec.cepr.org/repec/cpr/ceprdp/DP15857.pdf (S) |

**What is added here.** The literature uses ONE pressure (Hendershott-Menkveld) or reports slot-by-slot sorts. We use several
pressures with a home slot and their own decay, filter them jointly, and trade only the forecast of the *multi-day
close-to-close* return, i.e. what is left after the clienteles have cancelled each other out.

## 2. Models
Everything is on returns in excess of the cross-sectional mean. Slots s: N = close to open, D = open to close (half-hour data
splits D into O first half hour, M midday, L last half hour; and N into after-hours, dark, pre-market).

### A. Relay (state space)
    p_t,s = m_t,s + sum_k x^k_t,s            observed = efficient + clientele pressures
    m_t,s = m_t,s-1 + w_t,s                  news
    x^k   = phi_k x^k(-1 day) + f^k_t        pushed only in the home slot of k, decays through the others
    f^k_t = rho_k f^k_t-1 + e^k_t            parent orders are split over days (Heston et al.)
Forecast over H days: E[r(H)] = sum_k { -(1-phi_k^H) x^k + f^k * sum_{h=1..H} rho_k^h * phi_k^(H-h) }.
A slot return is news + own flow - decay of the others, so its reduced form is a kernel per slot:
    E[r(H)] = sum_s sum_j K_s(j) r_s,t-j ,  K_s = mix of exponentials
estimated as walk-forward pooled ridge on EWMAs of slot returns (half-lives 1, 5, 21 days). Slots differ in the share of
news variance q_s = var(w_s)/var(r_s): news arrives at night, so q_N > q_D.
- A1: K_D(short) < 0 and more negative than K_N(short). Size: tens of bps per week between extreme quintiles.
- A2: same-slot continuation, cross-slot reversal, largely cancelling close to close.
- A3 placebo: swap the N/D labels at random per stock-day. Any gain over plain reversal must vanish.
- A4 placebo: ETFs. Pressure on a basket is arbitraged, so the disagreement must predict nothing.

### B. Untested move (volume clock)
In Kyle terms r = lambda*flow + news. A move with volume V far below normal was not contested: few holders had the
chance to trade against it. With v = log(V / usual V for that stock and clock slot), posterior news share is q(v) = q0 + b v, b > 0.
    U_t = - sum_j delta^j r_D,t-j * g(-v_t-j)     (g increasing; expect reversal)
- B1: reversal of low-v moves > reversal of high-v moves. B2: the VWAP-close distance adds to it (price ended away from where
  volume traded). B3 placebo: v taken from a random other stock must give no difference.

### C. Programme exhaustion (half-hour data)
A split parent order leaves a clock signature: C_t = mean over last 5 days of same-half-hour autocovariance of returns.
While the signature lives, f > 0 (continue); when it dies, x decays unopposed (reverse the accumulated move).
- C1: E[r(5)] rises in C*sign(R5). C2 placebo: signature measured at shifted half-hours (lag of 1 day + 1 bar) must give nothing.

### D. Closing pressure
The last-half-hour move is price-insensitive (index, MOC) flow: x^L with a fast decay. Expect overnight/next-day reversal of the
r_L not matched by the rest of the day. Needs large moves to pay 10 bps round trip.

**Who loses:** A/B/C impatient daytime buyers paying for immediacy; D passive funds obliged to trade the close.
**Main risk to all:** this is short-term reversal in disguise; the lab's reversal factors must not span it.
**Execution limits:** shorts <= 30%, so finalists run 30% long / 30% short, not 50/50.

## 3. Results
(The panel was rebuilt after the first session; numbers from the first session, trials 205-208 and 222-227, are on the old panel.)
- **Facts, top 600 stocks (old panel).** Night winners keep winning at night (gross Sharpe 0.75) and lose by day (-0.68); day winners win by
  day (0.36) and lose at night (-0.82). The tug-of-war signs are all as published, but worth about 1 bp per trade against a 5-8 bp cost.
- **Slot kernels, clean panel (descriptive, logged).** 1/5/21-day Fama-MacBeth on night and day returns, abnormal volume, VWAP-to-close and
  tug frequency: no close-to-close coefficient is stable in both halves. Largest next-day coefficient 1.6 bps per 1 sd.
  B1 (low-volume moves reverse more) is not there at 1-5 days; B2 (VWAP distance) is zero.
### Added before testing: E. Verdict on news
A gap of 3+ sd is a public signal; the day session is the institutions' answer to it. If they push the same way on high volume the
night price was too small (drift); if they push back it was overdone. E[r(H) | gap g, day r_D] = b*r_D*1(|g|>3), b > 0.
Placebo: the same r_D on days without a gap must have b <= 0.
- **A (relay), clean panel: no signal rather than inverted or too expensive.** Gross Sharpe -0.10, net -0.54, alpha t -2.9. An inverted
  book would gross +0.10 before paying costs. Pooled weights flip sign between refits; the random N/D swap does as badly (old panel).
- **A4 ETF placebo failed the wrong way:** ETFs show *more* day-session reversal (-6.8 bps/sd at 5 days, t -2.4, second half only)
  than stocks. Index and macro ETFs one at a time: |t| <= 2.1 in 56 cells, i.e. chance.
- **E (verdict on news): rejected.** 4,022 gaps of 3+ sd: day-session coefficient -6 bps (t -1.3) at 5 days, about 0 at 10-21. The gap itself drifts
  (34 bps at 10 days, t 2.0), which is plain post-news drift. Placebo as predicted: on quiet days the day session reverses (-8.8 bps, t -2.4).
- **F (trade that quiet-day reversal): real gross, too expensive, not new.** Gross 0.53, net -0.09; in stressed markets 0.67 / 0.28. Alpha t negative:
  the 1-week and 1-month reversal factors span it (R2 0.6-0.7).
- **G (attention gaps fade): noise.** Picked from ~60 diagnostic coefficients; gross 0.25, net -0.14.
### Added before testing: I. Index flow versus index news
Vol-target funds, leveraged-ETF rebalancers and redeemed mutual funds must sell in the day session whatever the price; macro news mostly
arrives when the market is shut. So a basket's 5-day fall that happened by DAY is pressure (E[r(5)] > 0), the same fall by NIGHT is news (zero).
Score I = -(sum of 5 day returns)/sd, minus the same for night in the placebo. Trade broad equity ETFs only: cheap, no shorts needed.
Pre-set: enter when the z-score is above 1, hold 5 days (overlapping), equal weight. Placebo: the night leg.
- **I (index flow v. news): right sign, right placebo, not enough.** Day-made 5-day falls bounce 32 bps per unit traded, night-made falls -2 bps. Net Sharpe 0.44,
  alpha t -1.0: mostly market beta. **I2 (sold by day AND bought at night):** 0.54 at 5 days, 0.56 at 3, 0.69 at 10 (alpha t 1.3); the mirror case -0.16.
  The cross-sectional ETF version is dead (gross 0.08), so the effect is a common, market-wide one.
Next predictions, written before testing: (a) country ETFs whose home market is shut in US hours: the US day session is almost pure US flow, so the bounce must be
at least as large; (b) long I2 minus short the mirror removes the market and must keep a positive alpha; (c) thresholds 0.75-1.25 must give similar results.
- **I2 follow-ups: consistent, weak.** (a) 15 Asia/EM ETFs: Sharpe 0.39, 43 bps break-even, right sign but second half 0.15; (b) long-short 0.35, alpha t 1.9
  (best alpha so far, below 3); (c) thresholds 0.75 / 1 / 1.25 at 10 days: 0.72 / 0.69 / 0.61, flat. The 10-day hold was seen after 3 and 5, so 0.69 is flattered.
  Invested ~10% of the time; usable at most as a timing overlay on an index position, not a stand-alone model.
### Half-hour tests, fixed before opening the files (small set, most liquid names first)
H1 facts: same-slot continuation at 1-5 days against adjacent-slot placebo; last-half-hour move v. next day.
H2 (closing pressure, D): fade the last-half-hour move that the rest of the day does not explain; fill at next 09:30 bar open, hold 1 and 5 days.
H3 (C): programme signature. H4: split I2's day leg into first half hour / midday / last hour; forced flow predicts the bounce comes from midday + last hour.
All fills: next bar open, 5 bps a side.
### Half-hour data: 31 names at 11:14 UTC (25 or so stocks, 6 equity ETFs)
- **H1:** same-slot continuation at lag 1 is absent in these names (-0.3 bps, t -2.2; opening half hour *reverses* -3.9 bps, t -2.4); 40 cells, max 4 bps against a 10 bp round trip.
- **H2 (closing pressure):** gross Sharpe 0.32 (1 day) and 0.30 (5 days), net -1.31 and -0.25. Too expensive. **H3 (programme signature): rejected**, gross -0.19.
- **H4:** of the four parts of the day, only 5-day falls made in the LAST HOUR bounce in index ETFs: 62 bps per sd over 5 days (t 2.8); midday, open and night t < 1.3.
  I had predicted midday + last hour, so half right. Mechanism: vol-target, leveraged-ETF and MOC selling is concentrated there.
Fixed before testing **I4**: long an equity ETF when its 5-day last-hour return is below -1 sd, hold 5 days, equal weight; placebo = same rule on midday; then add the I2 night condition.
- **I4 (last-hour selling bounce): the best lead, below the gates.** Six ETFs (SPY QQQ IWM EEM XLF EFA), invested about 11% of the time. Tester of 11:07 UTC.

| Test | Net Sharpe | 2x cost | alpha t | Halves | Max DD |
|---|---|---|---|---|---|
| Last hour, hold 5 | 0.71 | 0.61 | 1.0 | 0.57 / 0.83 | -4.9% |
| Placebo: midday, hold 5 | 0.01 | -0.05 | -2.4 | -0.24 / 0.45 | -17.5% |
| Last hour + night buying, hold 5 | 0.62 | 0.52 | 1.2 | 0.26 / 1.01 | -3.9% |
| Last hour, hold 10 | 0.61 | 0.55 | 0.2 | 0.39 / 0.83 | -9.1% |

  12.4 bps per invested day against 0.2 for the midday placebo and 4.9 for buy-and-hold. Last hour minus midday: 14 bps/day, t 1.7, so even the placebo gap
  is not significant. H4 chose the last hour on the same years, so I4 is NOT an independent confirmation. All eight years are positive.

## 4. Summary
| Idea | Verdict | Why |
|---|---|---|
| Tug of war by slot | true, untradeable | about 1 bp per trade |
| A relay state space (reduced form; no Kalman filter was fitted) | no signal | gross about 0; neither inverted nor merely expensive |
| B untested move / VWAP distance | rejected at 1-5 days | descriptive only; no stable coefficient |
| E verdict on news | rejected | only ordinary post-gap drift |
| F quiet-day reversal | known, too expensive | spanned by reversal factors |
| G attention gap | noise | selected from many cells |
| C/H3 programme signature | rejected | gross negative, 25-odd names |
| D/H2 closing pressure in stocks | too expensive | 1-3 bps break-even |
| I/I2/I4 forced day flow in index ETFs | promising, below gates | placebos fail as predicted; alpha t 1.0-1.9 |

**Ledger:** 42 rows, 9 of which are descriptive or bookkeeping. The descriptive rows cover about 243 comparisons; row "looks-correction" adds counts missing from earlier rows.
Rows up to 337 used the older testers; 374 onward the drift-charging one (374-376 were reproduced on the final file).
**Not done:** no finalist frozen, no look-ahead audit, last-hour threshold flatness untested, pre-market/after-hours and auction data unused, stocks beyond the top ~25 at half-hour frequency.

## 5. Next steps, in order
1. **I4 on ETFs not used here.** When the half-hour set is complete, run the frozen rule (z < -1 on the 5-day last-hour sum, hold 5) once on DIA, VOO, XLE, XLK, XLV, XLI, XLU, FXI,
   and on GLD and TLT, where equity vol-target flow is weaker. Accept only if the pooled event-day excess over buy-and-hold has t > 2. These share the same market days, so this is a weak replication;
   the 2024+ exam is the only independent one.
2. Condition on a computed flow proxy rather than the return: leveraged-ETF rebalancing demand = sum over funds of AUM*L*(L-1)*day return, over last-hour volume. Predict the bounce scales with it.
3. Auction pressure: daily close (auction) over the 15:30 bar's close; fade over the next night and 5 days. Only for large moves, since 10 bps round trip.
4. Rerun H2/H3 with 100+ names; H3 needs gross Sharpe > 0.5 before any more work. `work/clock/hh.py` builds the arrays, `hhtests.py` and `i4.py` run the tests.

## 6. Pre-registration of the I4 replication (head of research, before the bars of these ETFs were looked at)
One run of the frozen rule: 5-day sum of last-hour returns below -1 sd, long at the next open, hold 5 days. ETFs: DIA VOO XLE XLK XLV XLI XLU FXI.
**Pass, all three:** (a) pooled event-day return minus the same ETF's average day has t > 2, clustered by date; (b) the last hour beats the midday placebo
in at least 6 of 8 ETFs; (c) net Sharpe > 0.5 with both halves positive. Reported next to it, not part of the rule: the sector ETFs' part that SPY's own
signal doesn't explain, because DIA and VOO are nearly the same thing as SPY. Any fail closes I4 as a standalone strategy.

### Result (one run, trials "I4-REPLICATION-eight-new-ETFs" and its placebo; an independent rewrite reproduced the original 0.71 first)
**FAIL.** (a) 7.4 bps per held day over the ETF's average day, t 1.57 (needed > 2): fail. (b) The last hour beats midday in 6 of 8: pass. (c) Net Sharpe
0.64, halves 0.47 / 0.82: pass. Alpha t 0.6. Beyond SPY's own signal the new ETFs add 0.1 bps a day (t 0.4): it is one market-wide bounce, not eight.
The pattern repeats in sign and size but isn't significant, so I4 is closed as a standalone strategy. Do not vary the window or the threshold on
2016-2023. It may only be used as an input to the leveraged-ETF flow test (LOG.md, open thread 1), where the flow is computed, not guessed.
