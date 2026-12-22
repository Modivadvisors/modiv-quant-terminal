"use client";
import { Panel, Markdown } from "../ui";

const COMMANDS = `
| CODE | KEY | WHAT IT SHOWS |
|---|---|---|
| \`HELP <GO>\` | F1 | This page |
| \`MAIN <GO>\` | F2 | Launchpad: day counter, equity vs benchmark, P&L, sleeves, regime, live strategies, alerts, last trades |
| \`MKT <GO>\` | F3 | Market monitor: indices, sector heatmaps, futures, VIX term structure, yield curves, FX, commodities, macro, events |
| \`<TICKER> US <GO>\` / \`<TICKER> CN <GO>\` | | Security page, e.g. \`SPY US\`, \`RY US\` (\`RY CN\` opens the same NYSE line): chart with MA/Bollinger/RSI, signals, our position and orders |
| \`PORT <GO>\` | F4 | Positions blotter, exposures, cash, reserved USD, FX transfers |
| \`TRD <GO>\` | F5 | Every order and fill with slippage; click a row for the full written reason |
| \`STRAT <GO>\` / \`STRAT <id> <GO>\` | F6 | Pipeline counts, leaderboard (live, probation, shadow, recent cuts) and the generator's feedback scoreboard / one strategy's rules, lineage and curves |
| \`BT <GO>\` | F7 | Backtest lab: every variant tested, walk-forward segments, trials counter |
| \`RISK <GO>\` | F8 | Drawdown, VaR/CVaR, vol, betas, correlations, limit use, kill switch |
| \`LOG <GO>\` | F9 | Run history and the event log |
| \`RPT <GO>\` | F10 | Daily reports and the weekly checkpoint verdicts (PDF export) |
| \`CFG <GO>\` | | Read-only config, limits, universe and events |

Keys: \`/\` focuses the command line, **Tab** completes, **↑/↓** walks the history or the suggestions, **Esc** clears. Data refreshes every 30 s while NYSE or TSX is open and every 5 min otherwise.
`;

const METHOD = `
## What this is
A $100,000 **paper** book (no real money, ever), entirely in Alpaca's paper account: the book on this screen is the Alpaca account. It trades only what Alpaca can trade; Canada is held through its NYSE/Nasdaq listings (RY, TD, CNQ, EWC and others) in USD (D-045). On Dec 11 a simulated TSX sleeve also ran; it was retired on Dec 12. On Day 0 a research run tests strategies on history and promotes the ones that survive; then it trades every session from Dec 11, 2026 with no human input. It pauses flat for the holidays (Dec 19 – Jan 3) and a template writes a checkpoint verdict every week. There is no AI language model anywhere in the trading loop or the reports: every number comes from a formula in the code.

## Walk-forward testing
A backtest that tunes its parameters on the same data it is scored on will always look good. Walk-forward avoids that: fit on 3 years, then trade the **next 6 months** with those settings frozen, then roll forward 6 months and repeat. Only the stitched-together out-of-sample (OOS) months count. OOS starts in 2018, so every strategy is judged through the 2020 crash and the 2022 bear market. Signals use bar *t*'s close and fill at bar *t+1*'s open; a deliberately leaky "canary" strategy must fail the look-ahead test, which proves the test can catch leaks.

## Why the Deflated Sharpe Ratio matters
Try enough random rules and the best one will show a high Sharpe ratio by pure luck. The **Deflated Sharpe Ratio** (Bailey & López de Prado, 2014) corrects for that: it estimates the Sharpe you would expect from the *best of N skill-less trials* (N = every variant ever tested, rejected ones included, shown on BT) and adjusts for fat tails and skew. Then it gives the probability that the true Sharpe beats that bar. Promotion needs DSR > 0.95. That is why the trial counter matters: more searching means a higher bar.

**PBO** (probability of backtest overfitting, via combinatorially symmetric cross-validation with S = 16 blocks) asks a related question: when the variant that looked best in-sample is taken out-of-sample, how often does it land below the median? Promotion needs PBO < 0.30.

## Promotion rules (all from config.yaml)
OOS Sharpe > 1.0, DSR > 0.95, PBO < 0.30, max drawdown < 15%, at least 40 OOS trades, still profitable at **2× costs** (otherwise it is flagged FRAGILE), and correlation < 0.7 with every live strategy. If nothing passes, the inverse-volatility baseline runs so the capital isn't idle, and that fallback is logged.

## How the variant generator works
Strategies are built from a grammar: **ENTRY** and **EXIT** rules made of 40+ primitives (momentum, moving-average gaps, RSI, z-scores, volatility, breakouts, calendar effects, cross-asset signals such as WTI for energy names or the GoC curve for banks), a **UNIVERSE** filter and a **SIZING** rule. Two searches explore it: **Optuna** tunes the parameters of each base family, and a **genetic search** (population 60, 5 generations, crossover and mutation) breeds new combinations. Fitness uses only data up to 2017, so OOS stays clean, and it is penalized by correlation with variants already accepted, which keeps the search from returning near-copies. Each night is capped at 300 variants, each gets an auto-written hypothesis, and every one is counted toward the DSR.

## How costs are modeled
Slippage as measured from real quotes near the open (US stocks 6.5 bps a side, the most traded funds 2) plus a square-root market-impact term above 1% of 15-minute volume, $0 commission (Canadian names trade on their US listings, so the same model applies, with no FX conversion). Every strategy is re-run at 2× costs.

## Allocation and risk
At most 12 strategies holding money at once (live plus probation), weighted by inverse volatility, each ≤ 30% of the book, scaled by the regime (RISK-ON 1.0, NEUTRAL 0.75, RISK-OFF 0.4). Each strategy has its own virtual sub-ledger; orders are netted to one per symbol per broker. Hard limits: long-only, no leverage, ≤ 15% per stock, ≤ 25% per ETF, ≤ 30% per sector, gross ≤ 100% per sleeve. A −3% day flattens and halts until the next session; a −7% week halts until Kai re-enables trading. The pipeline has four roles, all deterministic. The **lab** runs a genetic search every 3 hours, steered by a feedback scoreboard. **Shadow** simulates each candidate on live prices with zero capital. **Probation** trades at 25% weight for 20 sessions before a strategy goes fully **live**. The **risk officer** checks every 15-minute run and cuts a strategy whose drawdown passes 1.5× its backtest max (3–10% band), or whose forward-vs-backtest z-score falls below −2; its positions are sold the same run. Cuts and graduations feed back into the scoreboard.

## Known limitations
- **A few weeks is a small sample.** Forward Sharpe and z-scores over a few weeks are mostly noise; the checkpoint verdicts say so.
- **Survivorship bias:** the universe is today's names; delisted losers are missing, so single-stock backtests are biased upward.
- **Canada through US listings:** the NYSE lines of Canadian companies move with the TSX price and USDCAD together, so Canada positions carry currency risk in USD terms.
- **Paper fills are generous:** Alpaca paper ignores queue position and market impact.
- **Scheduling:** GitHub Actions cron can lag by several minutes; the engine decides on the last completed bar only.
- **Free data:** Yahoo, FRED and Bank of Canada data can be revised, delayed or missing; stale symbols are never traded.
`;

export default function HelpPanel() {
  return (
    <div className="grid-main">
      <Panel title="COMMANDS" style={{ gridColumn: "span 5" }}><Markdown text={COMMANDS} /></Panel>
      <Panel title="METHODOLOGY, IN PLAIN ENGLISH" style={{ gridColumn: "span 7" }}><Markdown text={METHOD} /></Panel>
    </div>
  );
}
