# CLAUDE.md: MODIV QUANT TERMINAL

Condensed rules for every session. `SPEC.md` is the full, authoritative spec; read the relevant
section before working on a component. Log any deviation from the spec in `DECISIONS.md`.

## What this is
- A **paper-trading** quant experiment for Kai (Queen's Commerce, timezone America/Toronto) and an
  interview portfolio piece. Every number must be explainable; every trade carries a written reason.
- **$100,000 USD** paper book (changed from the spec's $10k, see D-003), **entirely in the Alpaca paper account**:
  the book is the Alpaca account (D-045). Only what Alpaca can trade; Canada through its NYSE/Nasdaq listings, in USD.
- Day 0 research picks strategies; then a **continuous** paper test (Dec 11 onward; paused
  Dec 19–21 only, D-052) with template checkpoint verdicts every week (D-033).
- A separate project from AXIOM. Never touch AXIOM.
- **Pure quant for every systematic strategy**: no LLM in their signals, sizing or the template report.
  Statistical ML (LightGBM) only when validated walk-forward like everything else.
- **The firm (D-042, D-043, Kai's decisions):** *analysts* = research + lab (systematic, as above);
  *board* = five Claude members and the PM voting nightly (PM and quant 2 votes each, the rest 1; 5 of 8 passes a strategy, D-057); *PM* = the engine plus a Claude PM agent
  (hourly checks, a midday review, the nightly report); *compliance* = code (`quant/board.py`,
  `quant/pm.py`, `quant/council.py`, risk limits, DB constraints). A shadow strategy gets capital only
  by board approval (then probation → live). The PM may exit/skip any position and `add` within an
  approved strategy's logic (≤2% each, ≤10% total, stop required). The idea book holds board-approved
  single stocks (≤10% total, 3% each). Agents only write DB rows; the deterministic engine executes
  under every hard limit. AI-written text is always labelled. Procedure: `agent/PLAYBOOK.md`.

## Absolute rules (never break)
1. **No real money, ever.** No live-trading path, no "live mode" flag. The engine refuses to start
   unless the Alpaca base URL is exactly `https://paper-api.alpaca.markets` (unit tested).
2. On the first run, assert Alpaca equity ≈ $100,000 (±1%); otherwise stop and tell Kai.
3. **Never print, log, or commit secrets.** `.env` is gitignored; `.env.example` is committed.
4. Don't invent API behavior. Check current docs (Alpaca, yfinance, BoC Valet, FRED, GitHub
   Actions, Vercel, Supabase) and record what you checked in `research/NOTES.md`.
5. Don't copy FinceptTerminal code (AGPL). ML4T code is MIT: adapt it with attribution comments,
   but don't copy book prose. Don't run ML4T's 4 GB data download.
6. Brand the dashboard "MODIV QUANT TERMINAL", with no Bloomberg logos, wordmarks or trademarks.
7. Every tunable lives in `engine/config.yaml`; nothing is hardcoded. The test start date lives in the
   DB `settings` table, not in code.
8. Simple and correct beats clever. Every dashboard number traces back to a DB row and a code formula.

## Scope
- Trades only what Alpaca can trade (D-045): US stocks and ETFs, and Canadian companies / Canada ETFs
  through their NYSE/Nasdaq listings (`ca_stock`, `ca_etf`). No TSX orders, no TSX sim. Long-only, except
  shorting at up to 130/30 when `risk.allow_short_us` is on (D-044): easy-to-borrow names only, ≤ 5% each,
  longs ≤ 130%, shorts ≤ 30%, net ≤ 100% of the book. No margin
  borrowing, no crypto, options, futures, or FX trading (these appear only as data and signal inputs).

## Architecture
- **GitHub Actions** runs everything (trade every ~15 min in market hours; research nightly). Cron
  is in UTC, runs only on the default branch, and can lag. Avoid :00/:30. Decide on the last
  **completed** bar only, and tolerate 15 min of lag.
- **Alpaca paper**: every order, IEX data feed. The TSX sim (`quant/execution/tsx_sim_broker.py`) is retired
  (D-045): `sleeves.tsx_sim: false`, and the config loader refuses a CA sleeve while it is off.
- **Supabase Postgres** is the single source of truth. RLS is on and anon has no access. Only the
  service key reads or writes, server-side.
- **Vercel** hosts only the Next.js dashboard (Hobby crons are once a day, so no trading there).
- Data: Alpaca, yfinance, FRED, Bank of Canada Valet. History is cached as parquet in the Actions cache.

## Money and ledger
- Since D-045 there is no sleeve transfer and no reserve: consolidated equity = Alpaca equity. The
  Dec 11 day-0 transfer (and its $450 simulated FX fee) is history, unwound on paper on Dec 12.
- The sleeve/FX code (`SleeveLedger`, `sleeves`, `fx` in config) stays dormant while `tsx_sim` is off.

## Hard risk limits (each one unit tested)
- Gross long exposure ≤ 100% per sleeve; with US shorting on (D-044) the US sleeve is 130/30 (longs ≤ 130%,
  shorts ≤ 30%, net ≤ 100%, ≤ 5% per short). Max 15% per stock, 25% per ETF, 30% per sector (both countries).
- Daily −3% → flatten and halt until the next session. Weekly −7% → halt until `TRADING_ENABLED` is
  set back to true by Kai.
- Earnings blackout for short-horizon single-stock strategies (on by default).
- Stale data: never trade a symbol whose price is older than the staleness limit.
- Read Alpaca's account each run (PDT flag, daytrade_count, buying power); handle 403s gracefully.

## Orders
- US: marketable limit orders (last ± buffer bps). `opg`/`cls` are off on the paper account
  (`alpaca.auction_orders: false`, D-047): open strategies buy at the first run after the open.
- Idempotent client order ID: `{run_id}-{strategy}-{symbol}-{side}`. A rerun never double-orders.
- (Retired, D-045) TSX sim: limits fill only if the next observed price crosses them; market-style orders fill at the
  next price ± slippage; open/close orders fill at the official price; whole fills only; record the
  source quote and its timestamp.
- Reconcile at the start of every run. Alpaca is the truth for the US sleeve.

## Strategy engine
- Each strategy has `id, family, params, universe_filter, timeframe (1d|15m),
  generate_signals(), exit_rules, hypothesis` (the economic WHY in plain English).
- Base families: trend/TSMOM, cross-sectional momentum, short-term mean reversion, pairs
  (long-only; L/S may hold capital only for US-only pairs with shorting on, D-044), intraday ORB/VWAP/gap fade/
  momentum (US, D-047), overnight, calendar, low-vol,
  Canada cross-asset (energy/WTI, banks/GoC curve, CAD regime, gold miners), regime overlay
  (RISK-ON/NEUTRAL/RISK-OFF scales exposure), inverse-vol baseline, LightGBM ranker.
- A name that was sold needs a fresh signal: its entry must switch off before it can be bought again (`hold_from_rules`, D-064).
- Variant generator: 40+ primitives, a grammar (ENTRY/EXIT/UNIVERSE/SIZING), Optuna plus a genetic
  search with a diversity penalty, an auto-written hypothesis for each variant, ≤300 variants per night.
  **Count every trial** (rejected ones too) toward the multiple-testing correction.

## Validation (be strict)
- No look-ahead: signal on bar t, fill at t+1 open (or the next 15-min bar). A leaky canary test must fail.
- Walk-forward (e.g. 3y train / 6m test, 2015 to now). Report OOS only, covering 2020 and 2022.
- Exact training ties: keep the parameters closest to the family's textbook set (`walk_forward_tie_rule`, D-062). STRAT shows the
  traded parameters' own record beside the stitched one.
- Purging and embargo for anything trained on labels.
- Costs: US slippage as measured from quotes (`costs.us.measured_slippage_*`, D-059; max(5bps, ½ spread) if unmeasured) plus impact above 1% of 15-min volume; CA max(8bps, ½ spread),
  commission $0 (plus a $4.95 scenario), extra slippage when quotes are delayed. Re-run at 2× costs and
  flag strategies that die there as FRAGILE.
- DSR (Bailey & López de Prado) and PBO via CSCV (S=16).
- **Promote only if**: OOS Sharpe > 1.0, DSR > 0.95, PBO < 0.3, MaxDD < 15%, ≥ 40 OOS trades,
  profitable at 2× costs, correlation < 0.7 with every live strategy (all set in config). This strict
  bar applies to a direct Day 0 promotion; otherwise capital comes only through the looser screen plus
  forward shadow evidence, starting at quarter weight (D-033).
- Store every backtest: params, metrics, equity, trades, rejection reason, trial number.

## Allocator
- K ≤ 12 strategies holding capital (live + probation; 6 until D-046), inverse-vol weights, ≤ 30% of book each, scaled by regime.
- Pipeline roles (D-033), all deterministic: **lab** (genetic search every 3 h, skips tested genomes)
  → **shadow** ($0, simulated on live prices) → **probation** (25% weight, 20 sessions) → **live**.
  The **risk officer** runs every trade run and cuts on DD > min(10%, max(3%, 1.5× backtest DD)) or
  z < −2, selling that run; then a 20-session cooldown. Outcomes feed a Beta/Thompson **scoreboard**
  that sets the lab's budget per group. Log every reason. Thresholds live in `config.pipeline`,
  `config.risk_officer`, `config.lab` and `config.scoreboard`.
- Per-strategy virtual sub-ledgers, netted into a single order per symbol per broker.

## Workflows
- `trade.yml` at `7,22,37,52 14-20` + `7 21` UTC Mon–Fri, exits fast when NYSE is closed, 10-min timeout.
- `research.yml` 22:13 UTC Mon–Fri plus Sat 15:13 UTC (deep run), 120-min timeout.
- `lab.yml` at :43 every 3 h (01–19 UTC), 75-min timeout, sharing research's concurrency group.
- **Who starts runs (D-037):** Supabase `pg_cron` + `pg_net`, not GitHub. GitHub's `schedule:` fired
  once in 18 h here, so the workflows have no `schedule:` block. The jobs `mqt-*` call the
  workflow-dispatch API at the times above (UTC; `supabase/migrations/20261211000001_dispatcher.sql`),
  using a fine-grained PAT in Vault (`github_dispatch_token`, this repo only, Actions write). Check with
  `select * from ops.dispatch_status limit 20` (204 = accepted, `no_token` = Vault secret missing). To
  change a time, re-run `cron.schedule('<job>', '<cron>', ...)` and edit the migration to match.
- `kill.yml` (manual): flatten both sleeves and set TRADING_ENABLED=false. `ci.yml`: tests and lint.
- **PM agent (D-042/D-043):** Claude scheduled tasks (fresh cloud sessions, Toronto time): hourly checks
  10:11/11:11/13:11/14:11/15:11, a midday review at 12:11, and the nightly report → board meeting →
  email at 18:41, all following `agent/PLAYBOOK.md`. The email goes via the Gmail connector (recipient in `settings`).
- All workflows: `workflow_dispatch`, a concurrency group (no cancel), pip/data cache, and runtime
  minutes logged to the DB. Public repo: standard runners are free and no budget applies (dispatch
  runs don't depend on the 60-day inactivity rule). Private repo: stay under
  `actions.target_minutes`, with research depth reduced and the lab skipped if on pace to go over.

## Dashboard (`/web`)
- Next.js App Router, TypeScript, Tailwind, lightweight-charts, SWR. Supabase is reached only from
  server routes. A middleware password gate (httpOnly signed cookie) protects every route, APIs included.
- Terminal look: black #000, panels #0A0A0A, borders #2A2A2A, amber #FF9F1C, data #E8E8E8,
  muted #8A8A8A, up #00D26A, down #FF3B30, header bar #0B2E6B, F-keys #FFD400 with black text.
  Monospace, 11–12px, tabular numbers, uppercase labels. No rounded corners, shadows, gradients or emoji.
- Command line `<GO>` with autocomplete and history, an F-key row, a ticker tape, NYSE status,
  and a status bar.
- Panels: MAIN, MKT, `<TICKER> US|CN`, PORT, TRD, STRAT, BT, RISK, LOG, RPT, CFG, HELP.
- Mobile (<768px): a single column, the command bar kept, tables scroll horizontally.

## Timeline (2026)
- Dec 10 build + Day 0 research · **live from Fri Dec 11** (moved up from Dec 14 at Kai's request, D-034)
  · Dec 18 = triple-witching, checkpoint 1, flat at the close · paused Dec 19–21 · trading again from Dec 22 (D-052),
  weekly checkpoints, open-ended.

## Working style
- Kai's standing permissions (D-058): don't ask before routine work (fixes, deploys, the fund's database and scheduled tasks,
  evidence-based changes to the tests). Do it with tests green and report it afterwards. The absolute rules, the risk limits, the
  promotion gates, the kill switch and the test calendar are not covered.
- Short milestone summaries. When Kai must act, give a numbered checklist with exact clicks, then stop.
- Small, logical commits; push often to `origin`. Tests must be green before any deploy.
- Commands: `make dev`, `make test`, `make research`, `make trade-dry`.
