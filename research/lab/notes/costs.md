# costs: what does it really cost to trade these stocks?

**Sections 1-3 were written and pushed before any quote was downloaded** (22 Dec 2026). Kai said yes to the measurement. This is a measurement, not a signal.
The lab assumes 5 / 8 / 12 / 20 bps a side by liquidity rank (1-300, 301-600, 601-1,000, 1,001-2,000). Those numbers were never measured.

## 1. Sample, fixed by a random seed
- 2016-2023 only. Per rank bucket and year: 40 random dates, one random stock of that bucket on each (ranks as of the evening before; they need half a year of history, so 2016 means July to December). Plus 30 a year from the eleven ETFs
  SPY IWM EFA EEM VNQ TLT IEF LQD HYG EWC GLD. Shortened sessions are left out.
- Five moments: 09:30:30, 09:35, 09:45, 12:00, 15:55 New York. At each, the first 50 consolidated (SIP) best bid/ask quotes within five minutes.
- Half-spread = (ask - bid) / (2 x mid). Dropped: missing sides, crossed quotes, and spreads over 10% of the price (stubs). A moment counts if it has a valid quote; its value is
  the median of its quotes. The share dropped is reported.

## 2. How it is read
- Reference moment: **09:45**, after the first rush and close to when the engine's first orders go in. The mean, not the median, because wide names cost real money.
- Proposed cost per bucket = upper 95% bound of the mean at 09:45, **plus 1 bp** for slippage beyond the quote, rounded up to a half bp.
- The proposal is made whichever way it points. A bucket that turns out dearer than assumed is raised.
- Limits: a quoted spread is what a small order that crosses the market pays. It ignores fees, moves between decision and fill, and size (our orders are a few thousand dollars at most).

## 3. What may follow
- The assumptions in the lab and the engine change **only with Kai's yes**. (Since D-058: measured evidence is enough, reported afterwards; a pass mark is never made easier.)
- If they change: the frozen six-signal mix is rerun **once** on both universes, same weights, same gates. That is not a new version: nothing but the measured cost differs.
- Said now, so nobody is surprised later: the mix has 1.32 before costs and 0.09 after, so it needs real costs of about **a quarter** of the assumed ones to reach a net Sharpe of
  1.0, and it must still show alpha t > 3. The month-end stock reversal alone has 1.01-1.04 before costs, so even free trading would barely lift it over the gate.

## 4. Result (22 Dec 2026, 7,600 moments, 233 without a quote, 0.0% of quotes dropped)
Half-spread in bps a side, mean by New York time, and the proposal by the rule in section 2:

| Group | 09:30:30 | 09:35 | **09:45** | 12:00 | 15:55 | upper bound 09:45 | proposed | assumed |
|---|---|---|---|---|---|---|---|---|
| Rank 1-300 | 10.2 | 6.7 | **4.9** | 2.4 | 1.7 | 5.5 | **6.5** | 5 |
| Rank 301-600 | 19.0 | 11.3 | **7.5** | 3.4 | 2.3 | 8.3 | **9.5** | 8 |
| Rank 601-1,000 | 28.5 | 15.7 | **11.1** | 4.7 | 2.9 | 12.4 | **13.5** | 12 |
| Rank 1,001-2,000 | 48.9 | 29.4 | **18.3** | 7.8 | 4.4 | 20.5 | **21.5** | 20 |
| 11 ETFs | 1.1 | 0.8 | **0.7** | 0.7 | 0.7 | 0.7 | **2** | 5 |

- **The stock assumptions were about right, slightly low. The ETF one was too high.** Stocks were dearer in 2020-23 than in 2016-19 at 09:45 (6.2 against 3.6 bps for ranks 1-300).
- The six-signal mix needed about a quarter of the assumed costs. The measured ones are higher, so real costs don't rescue it.
- **Stock spreads fall to about a third of their 09:45 level by midday to the close** (15:55: 24-34%). That is a fact about execution, not a result: a signal traded later in the day also earns
  a different return, and the overnight part may be gone. It needs its own pre-registered test, and the mix itself stays closed to re-runs (section 3).
- Status: **approved by Kai and applied on 22 Dec 2026** (section 6).

## 5. Kai said yes to the measured costs (22 Dec 2026). Follow-up sample for the engine, written before fetching
The engine trades 127 symbols and charges max(5 bps, half an estimated high-low spread). That estimate is noise for liquid names (NVDA 121 bps, SMH 150, GLD 43, SPY 1), so a floor
change alone would not bring measured costs into its tests. Not yet measured: its other ETFs and its Canadian companies listed in New York.
- Sample: every such symbol, 16 random full sessions each in 2018-2023 (seed 20261223), 09:45 New York only. Same quotes, same filters, same rule: upper 95% bound of the group mean + 1 bp,
  rounded up to half a bp. Two groups: "other ETFs" and "Canadian listings". A symbol whose own mean is over twice its group's proposal gets its own mean + 1 bp, rounded up.
- Then in the engine: measured numbers for US stocks (6.5), the eleven ETFs (2) and these two groups; the old rule stays for anything unmeasured. The 2x stress test and impact stay.
- In the lab: 6.5 / 9.5 / 13.5 / 21.5 by rank, 2 for the eleven ETFs; other ETFs take the "other ETFs" number if that is dearer than the old one for their rank, else the old one.

## 6. Follow-up result, and the mix rerun (22 Dec 2026)
880 moments, 35 without a quote (Emera 16 and Brookfield 15: their New York tickers didn't exist yet; 4 others).

| Group | mean | median | charged a side |
|---|---|---|---|
| Canadian companies listed in New York | 3.4 | 2.6 | **5** |
| Other ETFs in the engine | 2.1 | 0.9 | **4** |
| FLCA (own number: a thin fund) | 12.0 | | **13** |

- First run corrected: the ticker B was Barnes Group until 2025, not Barrick. Barrick was fetched as ABX and GOLD instead (2.9 bps, not 33.7), same dates. That lowered the Canadian number from 6 to 5.
- HSY, PAYX and YUM pay 9.5 in the engine: they rank 301-600, unlike the other 59 US stocks. That is dearer than section 5 said.
- **The mix, rerun once (trials 403-404, identical weights): net Sharpe 0.01 on the top 1,000 (0.09 before) and -2.18 on ranks 1,001-2,000.** It fails the same gates as before. It is closed for good.
