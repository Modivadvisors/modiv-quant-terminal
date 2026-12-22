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
- The assumptions in the lab and the engine change **only with Kai's yes**.
- If they change: the frozen six-signal mix is rerun **once** on both universes, same weights, same gates. That is not a new version: nothing but the measured cost differs.
- Said now, so nobody is surprised later: the mix has 1.32 before costs and 0.09 after, so it needs real costs of about **a quarter** of the assumed ones to reach a net Sharpe of
  1.0, and it must still show alpha t > 3. The month-end stock reversal alone has 1.01-1.04 before costs, so even free trading would barely lift it over the gate.
