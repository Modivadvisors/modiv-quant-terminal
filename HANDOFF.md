# MODIV QUANT TERMINAL: handoff

Written Fri 2026-12-18, 2:30 am Toronto time. It covers everything built and decided so far, how the
system runs, where it stands now, and what comes next. Live numbers come from the database at
07:23 UTC today. If anything here disagrees with `SPEC.md`, `CLAUDE.md` or `DECISIONS.md`, those
files win.

> **Update, 2026-12-22.** Section 10 said the book would be flat over the holiday pause. It isn't. On
> Dec 18 the 15:07 ET run sold everything, then a bug made the 15:52 run buy it back. The bug is fixed
> (D-048), leaving about $11.1k in the same six ETFs. Kai then reopened holiday trading from Dec 22 (D-052)
> and chose to leave the pause's P&L out of the test results (D-051). Claude models are now split by task (D-050).

---

## 1. What this is, in one paragraph

A **paper-trading quant fund** with $100,000 of fake money in an **Alpaca paper account**. Computers
search for trading strategies, test them hard against history, try the best ones on live prices with
$0 ("shadow"), and give real paper money only to strategies that pass. A set of Claude agents act as
the fund's board and portfolio manager. They watch the fund during the day, vote on new strategies
every night, and email Kai a report. **No real money can ever be traded.** The code refuses to start
unless it points at Alpaca's paper endpoint, and a unit test checks that.

It belongs to Kai (GitHub **Modivadvisors**). It is an experiment and an interview portfolio piece.

---

## 2. Where everything lives

| Thing | Where |
|---|---|
| Code (public repo) | github.com/Modivadvisors/modiv-quant-terminal, branch `main` |
| Dashboard | modiv-quant-terminal.vercel.app (password-protected), Vercel project `modiv-quant-terminal` |
| Database | Supabase project `modiv-quant`, ref `yjrjlzoaxiaxugpqlidv`, ca-central-1, free plan |
| Broker | Alpaca **paper** account (`https://paper-api.alpaca.markets`) |
| Data | Alpaca (IEX live, SIP history), yfinance, FRED, Bank of Canada Valet |
| Rules for agents | `CLAUDE.md` (short rules), `SPEC.md` (full spec), `agent/PLAYBOOK.md` (agent procedure) |
| Every decision since the spec | `DECISIONS.md` (D-001 to D-047) |
| API behaviour checked | `research/NOTES.md` |

**Secrets** are never in git.
- GitHub Actions secrets: `ALPACA_KEY`, `ALPACA_SECRET`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`,
  `FRED_API_KEY`, plus `SMTP_USER`, `SMTP_PASSWORD` and `REPORT_EMAIL_TO` for the old email fallback.
- Vercel env: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `ALPACA_KEY`, `ALPACA_SECRET`,
  `DASHBOARD_PASSWORD`, `SESSION_SECRET` (optional).
- Supabase Vault: `github_dispatch_token`, a fine-grained GitHub PAT (this repo only, Actions write,
  no expiry).
- The report recipient lives only in the Supabase `settings` key `report_email_to`.
- In a Claude Code session the keys are in the gitignored `.env`. Load them with
  `set -a; . ./.env; set +a` and never echo them.

---

## 3. How it runs (the machine)

```
Supabase pg_cron (on time) ──calls GitHub's workflow-dispatch API──▶ GitHub Actions
                                                                 │ runs the Python engine
                                                                 ├─▶ Alpaca PAPER (orders, fills)
                                                                 └─▶ writes everything to Supabase
Claude scheduled tasks (PM + board) ──read/write DB rows──▶ Supabase ◀── Next.js dashboard (Vercel)
                                  └── Gmail connector ──▶ nightly email to Kai
```

### Who starts the jobs
Supabase `pg_cron` and `pg_net`, not GitHub's own scheduler (D-037). GitHub's `schedule:` fired once
in 18 hours, so it was removed. The jobs are in `supabase/migrations/20261211000001_dispatcher.sql`.
All times are UTC:

| Job | When (UTC) | What |
|---|---|---|
| `mqt-trade` | :07 :22 :37 :52, hours 14–20, Mon–Fri | `trade.yml`: one trading cycle (~29 runs a day) |
| `mqt-trade-close` | 21:07 Mon–Fri | post-close bookkeeping run (no orders) |
| `mqt-research` | 22:13 Mon–Fri | `research.yml`: nightly research + template report |
| `mqt-research-sat` | 15:13 Sat | deep research run |
| `mqt-lab` | :43 every 3 h (01–19) | `lab.yml`: genetic search for new strategies |
| `mqt-dispatch-prune` | 03:17 daily | cleans old dispatch rows |

Check dispatches with `select * from ops.dispatch_status limit 20` (204 = accepted). Old rows show a
null status code because `pg_net` deletes old responses. That is cosmetic.

**⚠ Daylight saving (March 14, 2027):** the trade hours are set for winter (EST). When clocks change,
14:07 UTC becomes 10:07 ET, so the first half hour would be missed. Shift the trade jobs one hour
earlier (`13-19` and `20:07`) and edit the migration to match (D-021). The Claude tasks use Toronto
time and need no change.

### The workflows (`.github/workflows/`)
- `trade.yml`: one 15-minute cycle. Exits fast when NYSE is closed. 10-minute timeout.
- `research.yml`: nightly research. 120-minute timeout.
- `lab.yml`: extra strategy search. 75-minute timeout.
- `ci.yml`: tests and lint on every push.
- `kill.yml`: manual only. Sells everything and sets `TRADING_ENABLED=false`. **Agents never run it.**

### What one trade run does (every 15 minutes)
1. Refuses to start unless the Alpaca URL is the paper endpoint.
2. Reads the Alpaca account and reconciles the DB books to Alpaca. Alpaca wins.
3. Applies board approvals, PM actions and idea-book pitches, after compliance checks in code.
4. Works out each strategy's target positions and nets them into **one order per symbol**.
5. Sends **marketable limit orders** (last price ± 15 bps). Order ids are fixed per 15-minute slot,
   so a re-run never doubles an order.
6. The risk officer cuts any strategy that breaks its statistical stop, and sells it the same run.
7. Simulates every shadow strategy on live prices.
8. Writes equity, positions, trades, logs and a heartbeat to Supabase.

---

## 4. The firm (who decides what)

| Role | Who | Job |
|---|---|---|
| **Analysts** | research run (nightly) + lab (every 3 h). Pure code, no AI | Generate, backtest and screen strategies; seat the best in shadow |
| **Board** | 5 Claude members, run as parallel subagents at the nightly meeting: quant, risk, fundamentals, macro, devil's advocate | Vote with the PM to give a shadow strategy capital or to revoke one (PM 2 votes, quant 2, the others 1 each; 5 of 8, D-057); approve single-stock ideas (3 of 5) |
| **PM** | the engine + a Claude PM agent | Hourly checks, a midday review, the nightly report. May `exit`, `skip`, or `add` (≤2% each, ≤10% total, stop required) |
| **Compliance** | code: `quant/board.py`, `quant/pm.py`, `quant/council.py`, risk limits, DB CHECK constraints | Refuses anything outside the limits, whatever an agent wrote |
| **Kai** | owner | Reads the nightly email; acts only on "Needs your decision" |

Agents **only write database rows**. The engine executes them under every hard limit. Agents never
place orders and never call Alpaca.

**Idea book (council):** board-approved single stocks, ≤3% each, ≤10% total, stop and target required,
max 60 days. None have been approved yet.

---

## 5. How a strategy gets money (the pipeline)

1. **Lab / research** generates variants (40+ building blocks, Optuna + a genetic search, ≤300 a
   night). **Every trial counts** toward the multiple-testing correction. 12,384 trials so far.
2. **Screen** (to earn a shadow seat): OOS Sharpe > 0.5, max DD < 25%, PBO < 0.5, ≥ 30 trades,
   profitable at 2× costs.
3. **Shadow**: $0, simulated on live prices. Up to 150 seats, 10 per family.
4. **Board approval** (5 of 8 weighted votes, D-057) moves it to **probation**: 25% of normal size for 20 sessions.
5. **Live**: full size if forward results match the backtest (z ≥ 0).
6. **Risk officer** (every run): cuts on drawdown > min(10%, max(3%, 1.5× backtest DD)) or z < −2.
   Then a 20-session cooldown.
7. A **scoreboard** (Beta/Thompson sampling) steers lab time toward families that survive.

The strict "Day 0" bar (OOS Sharpe > 1, DSR > 0.95, PBO < 0.3, DD < 15%, ≥ 40 trades) is so hard
that nothing passed. That is why the looser screen plus forward shadow evidence exists (D-033).

**Validation rules:** no look-ahead (signal on bar t, fill at t+1); walk-forward with OOS covering 2020
and 2022; costs as measured from quotes (US stocks 6.5 bps per side, the main ETFs 2, D-059) plus market impact; a re-run at 2× costs (fails = FRAGILE);
DSR and PBO (CSCV, S=16).

**Allocator:** up to **12** strategies hold capital at once (D-046). Weights are inverse-volatility,
≤ 30% of the book each, then scaled by market regime: RISK-ON 1.0, NEUTRAL 0.75, RISK-OFF 0.4.

---

## 6. The strategies

### Families in the library
- Trend / time-series momentum, MA trend, Donchian breakout
- Cross-sectional momentum, 52-week high (George-Hwang), dual momentum (Antonacci)
- Mean reversion: RSI-2, Bollinger z, IBS, 5-day reversal, sector-relative reversion
- Pairs: 41 economically linked pairs (KO/PEP, V/MA, XOM/CVX, GLD/SLV…), each its own strategy, plus
  themed baskets. Long/short versions may hold capital only for US-only pairs.
- Low volatility, vol targeting (Moreira-Muir), the inverse-vol baseline
- Overnight and calendar effects
- Canada cross-asset (energy/WTI, banks/curve, CAD regime, gold miners), now on the NYSE listings
- LightGBM ranker (walk-forward, purged, embargoed)
- **Intraday (SPY/QQQ/IWM, 15-minute bars, flat by 15:45 ET):** opening-range breakout, VWAP, **gap
  fade** and **intraday momentum** (the last two added Dec 15, D-047)
- Machine-generated variants (`gen:macro`, `gen:meanrev`, `gen:momentum`, `gen:calendar`,
  `gen:volatility`)

### What is holding money now
> **Update, 2026-12-22 (D-055):** Kai moved the live seat to `high52-66a79029`, the 15 stocks closest to their 52-week high,
> refreshed monthly. The baseline below is the fallback.

| Strategy | Status | What it holds |
|---|---|---|
| `inverse_vol-bb83de4f` | **live** (the baseline) | SPY, IEF, GLD, EFA, EWC, TLT, weighted by inverse volatility |

The market regime is **RISK-OFF**, so this strategy gets about 12% of the book. **The fund is about
89% cash.** That is by design, not a bug. It is why the P&L barely moves.

### In shadow ($0, being watched)
| Strategy | Backtest OOS Sharpe | Max DD | Trades |
|---|---|---|---|
| `high52-66a79029` | 0.89 | 20.4% | 627 (board rejected it 0/5 on Dec 14) |
| `pairs-c6becdb9` | 0.85 | 2.9% | 35 |
| `generated-cca31017` | 0.82 | 16.2% | 567 (seated today) |
| `high52-a93fa6f2` | 0.77 | 23.4% | 690 |
| `pairs-9c953b5e` | 0.63 | 4.1% | 40 |

Strategy records: 1 live, 5 shadow, 115 retired.

### Intraday results (honest answer: they lose money)
| Family | Variants tested | Best OOS Sharpe | Passed |
|---|---|---|---|
| ORB | 28 | −1.45 | 0 |
| VWAP | 21 | −0.93 | 0 |
| Gap fade | 9 | −0.18 | 0 |
| Intraday momentum | 9 | −0.54 | 0 |

They have small gross edges, but trading about once a day paid the cost every time (at least 5 bps a side then), and
that eats the edge. They stay in the library so research keeps testing them. No bar was lowered.

### Ideas discussed but not built
- **High-frequency trading:** not possible here. Paper fills, IEX-only live data, API rate limits and
  GitHub-runner latency rule it out.
- **High-Flyer / Fire-Flyer (Liang Wenfeng):** proprietary, trades China A-shares (not on Alpaca), and
  runs at a scale we can't copy. An ML cross-sectional ranker in that spirit was offered, not built.

---

## 7. Hard limits (each one unit tested)

- **Paper only.** No live path, no "live mode" flag. The first run checked equity ≈ $100,000 ±1%
  (passed Dec 11: $100,000.00).
- Max 15% per stock, 25% per ETF, 30% per sector (broad-market, bond and FX ETFs exempt).
- **Shorting is on (130/30, D-044):** US easy-to-borrow names only, ≤ 5% per short, longs ≤ 130%,
  shorts ≤ 30%, net ≤ 100%. No margin borrowing, crypto, options, futures or FX trading.
- Daily loss −3% → sell everything and halt until the next session. Weekly −7% → halt until Kai turns
  `TRADING_ENABLED` back on.
- Earnings blackout for short-horizon single-stock strategies; no trading on stale prices; orders
  under $100 skipped; changes inside a 1% band skipped.
- **Only what Alpaca can trade (D-045).** No TSX orders and no TSX simulator. Canada is held through
  its NYSE/Nasdaq listings (RY, TD, CNQ, EWC…) in USD. The book **is** the Alpaca account.
- **No opening/closing auction orders (D-047).** Alpaca paper doesn't run real auctions: five `opg`
  orders expired unfilled on Dec 14. Pre-open runs now wait, and the first run after the open sends
  limit orders.

---

## 8. Scheduled Claude tasks

All run as fresh cloud sessions with the **Supabase** and **Gmail** connectors. The repository is
attached through the task's Repository setting, so `gh` works. Times are Toronto time.

| Task | Id | When | Does |
|---|---|---|---|
| MQT PM hourly check | `trig_01XB6VC13g4RuFVvwQvFjQgW` | 10:11, 11:11, 1:11, 2:11, 3:11 pm, Mon–Fri | 5-minute health + book check; may write `exit`/`add`; logs one line |
| MQT PM midday review | `trig_01L7to6cqojc2pHSUtoh9vw8` | 12:11 pm, Mon–Fri | 30-minute review, plus GitHub: re-runs failed jobs, fixes bugs |
| MQT nightly | `trig_01LoGVfS8bMWbVE627tJ9b1v` | 6:41 pm, Mon–Fri | Waits for research → health check → PM report → board vote (5 subagents) → records decisions → emails Kai |

**Powers Kai approved:** re-run failed jobs; fix bugs and push to `main` only with ruff and the full
pytest suite green (then check CI by the full SHA); record board decisions; write `pm_actions`; set
`TRADING_ENABLED=false` on a clear malfunction and email Kai.

**GitHub rules for agents:** this repo only. No force-push, history rewrite, branch or repo deletion.
No changes to repo settings, secrets, Actions permissions or the dispatch token. Never run `trade.yml`
or `kill.yml` by hand.

**Email:** one per weeknight, from Kai's Gmail to himself. Subject
`MQT nightly YYYY-MM-DD: book $X (today ±y.yy%) · N trades · ✅ all systems OK` (or `⚠ N issues`).
The body has a TL;DR, the AI board report, and the fixed system report (no AI).

**GitHub access was confirmed on Dec 15** by a test run of the midday task: repo present, `gh`
signed in, run list readable, no errors.

Kai's other scheduled tasks (the morning finance, consulting and real-estate briefings) are not part
of this system.

---

## 9. Current state (database, 07:23 UTC Fri Dec 18)

**Book:** $99,899.09 at Thursday's close. That is **−$100.91 (−0.10%)** since the $100,000 start.
Cash is $88,864; exposure 11%.

| Close | Equity |
|---|---|
| Fri Dec 11 | $99,530.60 (the Day 0 transfer and its $450 simulated FX fee, later reversed, D-045) |
| Sat Dec 12 | $99,988.57 (after the TSX books were reset) |
| Mon Dec 14 | $99,965.57 |
| Tue Dec 15 | $99,931.23 |
| Wed Dec 16 | $99,875.85 |
| Thu Dec 17 | $99,899.09 |

**Holdings (Alpaca = DB, matched):** IEF 45, TLT 29, EFA 15, EWC 25, GLD 3, SPY 1. All belong to the
inverse-vol baseline.

**Health:**
- 29 of 29 trade runs ok each day.
- Research, lab and email runs ok.
- **No WARN, ERROR or CRITICAL events in the last 3 days.**
- Reconciliation mismatches: 0.
- `TRADING_ENABLED` is true.
- CI on `main` (328ce97) is green.
- The last three nightly emails went out with ✅.

**Board history:** one vote so far. On Dec 14, `high52-66a79029` was rejected 0 of 5 (too much
drawdown, plus the shadow churn bug, since fixed). No idea-book pitches and no PM actions yet.

---

## 10. What happens next

| Date | Event |
|---|---|
| **Today, Fri Dec 18** | Last session before the break (also triple witching). **The book goes flat:** every position is sold between 15:00 and 15:45 ET with limit orders. Research tonight writes **Checkpoint 1's verdict**. The nightly email follows at about 6:41 pm. |
| Dec 19 – Dec 21 | **Holiday pause** (planned to Jan 3, cut short by D-052). No trading. Lab and research keep running, shadows keep being simulated, and the weekday PM tasks still run (there is nothing to trade). |
| **Tue Dec 22** | Trading resumed early (Kai, D-052). NYSE holidays and early closes still apply. |
| Every Friday after | Weekly checkpoint verdict. |
| **Mar 14, 2027** | Daylight saving starts: shift the trade cron hours (see §3). |

The test is **continuous** (no end date). It stops only if someone sets `test_end_date` in
`settings`.

---

## 11. Things that need a human (or could)

**Nothing is required right now.** Optional ideas, only if Kai asks:
1. Build an **ML cross-sectional ranker** family (the "Fire-Flyer-style" idea).
2. Delete the dormant **TSX simulator code** (unreachable while `sleeves.tsx_sim: false`).
3. Drop the TSX indices and TSX sector ETFs from the dashboard's market monitor.
4. The **Gmail draft** Kai asked for earlier was never created, because the request was interrupted.

**Known documentation drift (harmless, worth a tidy-up):**
- `agent/PLAYBOOK.md` still says "6" capital slots in two places; the config is 12 (D-046).
- `README.md` still describes the TSX simulator and a US/CA split (retired in D-045).

**Emergency levers (Kai only):**
- Pause trading: set `settings.TRADING_ENABLED` to `false` in Supabase. The next run stops trading.
- Sell everything: run `kill.yml` from GitHub → Actions → kill → Run workflow.

---

## 12. Decision log in one line each

| # | Date | Decision |
|---|---|---|
| D-003 | Dec 10 | $100k paper capital (spec said $10k) |
| D-009–012 | Dec 10 | Walk-forward design, strict DSR/PBO, intraday/overnight judged at full costs |
| D-016–017 | Dec 10 | Slot-based order ids (no double orders); open orders count as held |
| D-021 | Dec 10 | Trade cron set for EST (shift for daylight saving) |
| D-025 | Dec 10 | RLS on everywhere; only the service key reads or writes |
| D-026, D-031, D-035 | Dec 10 | Dashboard password gate; live quotes server-side |
| D-033 | Dec 10 | Pipeline: lab → shadow → probation → live, risk officer, scoreboard, continuous test |
| D-034 | Dec 10 | Live from Fri Dec 11 (Kai) |
| D-037 | Dec 11 | Supabase pg_cron starts the workflows (GitHub's schedule was unreliable) |
| D-038 | Dec 11 | 41 pairs, 4 new families, 150 shadow seats |
| D-039 | Dec 11 | Resize days count as trades |
| D-040–041 | Dec 11 | Fuller nightly report; email (SMTP, now a fallback) |
| D-042 | Dec 11 | Claude manager agent + idea book (10%/3%, 3-of-5 vote) |
| D-043 | Dec 11 | The firm: analysts, board, PM, compliance |
| D-044 | Dec 11 | US shorting at 130/30 |
| D-045 | Dec 12 | Alpaca only; TSX sim retired; Canada via NYSE listings; book = Alpaca account |
| D-046 | Dec 12 | Up to 12 strategies hold capital (was 6) |
| D-047 | Dec 15 | No auction orders on paper; gap-fade and intraday-momentum families; shadow churn fix |

---

## 13. For the next Claude session working on the code

- Python venv: `/home/user/.venvs/mqt` (or `pip install -e '.[dev]'` in `engine/`).
- Checks: `ruff check .` and `python -m pytest -q` in `engine/`. The full suite takes 10+ minutes, so
  run it in the background.
- Useful commands: `make test`, `make trade-dry`, `make research-dry`, `make dev` (dashboard on mock
  data).
- Check CI with `gh run list` filtered by the **full** commit SHA.
- Small commits; tests green before pushing; log behaviour changes in `DECISIONS.md`; check API docs
  before relying on behaviour and note it in `research/NOTES.md`.
- Alpaca calls through the proxy can drop mid-request: use `curl --retry 4 --retry-all-errors`.
- Commit trailer used in this repo: `Co-Authored-By: Claude …` plus the session link.
- **Never:** real money, printing secrets, raising limits, running `kill.yml`, changing the test
  calendar without Kai, touching AXIOM, copying FinceptTerminal (AGPL), or Bloomberg branding.
