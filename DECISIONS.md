# DECISIONS.md

Deviations from `SPEC.md`, and choices the spec left open. Newest at the bottom.
Format: **D-NNN (date): decision.** Reason.

- **D-001 (2026-12-10): Repo named `modiv-quant-terminal`** (as SPEC §4.1/§6), not "Quant Project".
  Kai's chat said "Quant Project or something"; the spec name is more specific and matches the layout.
- **D-002 (2026-12-10): Repo created with the GitHub REST API** (`POST /user/repos`, private) instead of
  `gh repo create`, because GraphQL is unavailable from the Claude Code cloud session. Same result.
- **D-003 (2026-12-10): Starting capital is $100,000 USD, not $10,000.** Kai's instruction. That is also
  Alpaca's default paper balance, so no reset is needed. The ±1% first-run equity check uses $100k.
  SPEC.md is left verbatim; `engine/config.yaml` (`capital.starting_usd`) is the source of truth.
  Side effects: whole-share sizing is much less lumpy, and the verdict's capacity section starts at $100k.
- **D-004 (2026-12-10): Supabase project `modiv-quant` was created through the Supabase connector**
  (ref `yjrjlzoaxiaxugpqlidv`, region ca-central-1, free plan).
- **D-005 (2026-12-10): GitHub Actions secrets must be entered by Kai in the GitHub UI.** The cloud
  session's proxy blocks the Actions secrets/variables API, and the Supabase connector can't read the
  service-role key. Everything else (reading runs, dispatching workflows) is driven from the session.
- **D-006 (2026-12-10): Vercel has no GitHub connection** (no Git namespaces on the account), so the
  dashboard is deployed from the session through the Vercel connector rather than by Git push.
  Kai can connect GitHub to Vercel later to get auto-deploys.
- **D-007 (2026-12-10): A dedicated cloud environment `modiv-quant-terminal`** allowlists FRED, Alpaca
  (paper + data), Yahoo Finance, BoC Valet and the Supabase project, so engine code can be tested
  against real data from Claude Code sessions.
- **D-008 (2026-12-10): Features use a forward-filled price view (`MarketData.px`, ≤5 rows).** The panel's
  index is the union of NYSE and TSX sessions, so each symbol has NaN on the other exchange's extra
  sessions. On the raw frame, `rolling(200, min_periods=200)` never filled and the 50/200 trend, RSI(2) and
  Bollinger families never traded. Forward-filling only repeats the last known price, so it is causal. The
  backtester still uses the raw frames, so there are no fills or returns on a closed exchange.
- **D-009 (2026-12-10): Walk-forward design.** Fixed-parameter candidates (base, Optuna, genetic) have
  parameters chosen only on data ≤ `validation.search_end` (2017-12-31). Their OOS series is every day
  from `oos_start` (2018-01-01), which is the same as stitching the 3y/6m walk-forward test windows. Per
  family, a separate "walk-forward" candidate re-picks the best train-window Sharpe among that family's
  trials every 6 months, and only its stitched test windows are reported. Intraday has no 15-minute
  history before 2018, so it is fitted on 2018–19 and judged OOS from 2020-01-01. The LightGBM ranker
  retrains each window, with label purging and a 5-day embargo.
- **D-010 (2026-12-10): DSR uses N = every backtest ever run, and V = the variance of all trials' OOS
  Sharpes.** That includes families that fail badly after costs (overnight, intraday), which makes V large.
  With V ≈ 0.5 and N ≈ 600, the Sharpe a skill-less best trial would show is about 2.2, so an honest
  Sharpe of 1.0 gets a DSR near 0. This is the strictness the spec asks for (DSR > 0.95), and it is
  expected that few or no strategies pass. In that case `allocator.baseline_if_none_pass` runs the
  inverse-vol baseline, and the reason is logged.
- **D-011 (2026-12-10): PBO (CSCV, S=16) is computed per family** over that family's trials' OOS returns.
  If a family has fewer than 5 trials, the pool of all trials is used instead. Genetic variants form one family.
- **D-012 (2026-12-10): Overnight and intraday are judged at the spec's minimum costs** (US slippage of at
  least 5 bps per side). Both show positive gross edges (overnight SPY Sharpe ≈ 0.9 gross, 2018–2026) that
  costs remove. They stay in the library as documented negative results rather than being tuned to a
  lower cost assumption.
- **D-013 (2026-12-10): The LightGBM ranker uses LightGBM's native API**, so scikit-learn is not a dependency.
- **D-014 (2026-12-10): Broad-market, bond, credit, international and currency ETFs are exempt from the 30%
  sector cap** (`risk.sector_cap_exempt`). They aren't sectors, and capping SPY or XIU.TO as a "sector"
  would block the inverse-vol baseline. They still face the 25% single-ETF cap and the sleeve gross limit.
- **D-015 (2026-12-10): Per-strategy virtual books start at zero cash, so a book's value is its P&L.**
  A strategy's capital is its allocator weight × consolidated equity, recomputed every run; its book
  records only the shares it actually received (netted fills split back largest-remainder) and the cash
  those fills cost. Live US books are reconciled to Alpaca at the start of every run (Alpaca wins; any
  difference goes to the largest holder or an `UNATTRIBUTED` book and is logged, ERROR after 3 runs).
  Shadow books trade a notional of `max_weight_per_strategy` × the book on live prices with modelled slippage.
- **D-016 (2026-12-10): Trade-run ids are deterministic per 15-minute slot** (`T{YYYYMMDDHHMM}` floored).
  A GitHub re-run of the same slot therefore produces the same client order ids, and Alpaca (or the
  sim) returns the existing order instead of a second one.
- **D-017 (2026-12-10): Open orders count as already held.** Each run adds the unfilled, unallocated part
  of earlier runs' open orders (opg/cls auctions, TSX sim orders waiting for a later quote) to each
  strategy's current position before netting, and pending buys reduce buying power. Without this, a
  CA order waiting for the next delayed quote was re-ordered by the following run (caught by the
  end-to-end test).
- **D-018 (2026-12-10): TSX sim fills land on a later run.** yfinance `.TO` quotes are ~15 minutes
  delayed, and a market-style sim order fills only on the first quote printed *after* the order, so a CA
  order sent at 10:07 ET typically fills at the 10:37 run on the 10:21 quote. The fill records that
  quote's price and timestamp. Pre-open, staleness is measured against the last session's close, so
  opening-auction orders can be sized off yesterday's close.
- **D-019 (2026-12-10): Pre-open trade runs only within 30 minutes of the open**
  (`schedule.preopen_window_minutes`): the 09:07 and 09:22 ET slots in winter. Earlier cron slots exit
  immediately, which keeps Actions minutes down. On early-close days the `cls` cutoff and the intraday
  flat time move to close − 15 minutes.
- **D-020 (2026-12-10): Two tables beyond the spec's list:** `virtual_books` (strategy, sleeve, state
  JSON) and `sim_orders` (the TSX sim's order book). Both are needed because each Actions run is a fresh
  process. The research code lives in `quant/generator/` to match the spec's layout.
- **D-021 (2026-12-10): The trade cron is `7,22,37,52 14-20 * * 1-5` plus `7 21 * * 1-5`, not 13–21.**
  The live test is in December (EST), when 13:xx UTC is 08:xx ET and every run would only exit. The
  21:07 UTC (16:07 ET) slot is a post-close bookkeeping run: no orders, final equity and positions
  for the day. For a summer (EDT) run, shift the hours one earlier.
- **D-022 (2026-12-10): Workflows run on `ubuntu-latest`.** GitHub's docs site is blocked from the build
  environment, so `ubuntu-slim`'s availability and limits couldn't be checked. The spec allows the fallback.
- **D-023 (2026-12-10): Trade runs act only inside the live test window** (the N sessions from
  `settings.test_start_date`), plus pre-open and post-close bookkeeping within 30 minutes of the bell.
  On the last session, overnight strategies don't open a position past the final close. After the
  last close, the research workflow writes the verdict and runs `gh workflow disable trade.yml`, so the
  schedule stops using Actions minutes (re-enable it in the Actions tab to keep going).
- **D-024 (2026-12-10): Actions minutes are logged once per workflow job** (`jobs.log_minutes`, an
  `if: always()` final step), rounded up to whole minutes the way GitHub bills them, so skipped and
  failed runs count too. Projected month = minutes so far ÷ days elapsed × days in the month.
- **D-025 (2026-12-10): Schema details.** All tables are RLS-enabled with no policies, and `anon` and
  `authenticated` have every privilege revoked (default privileges too), so only the service role
  can read or write. `instruments` is synced from `universe.yaml` and the last year of `macro_series`
  is stored by each research run. The PostgREST client splits bulk writes by key set, because PostgREST
  requires every object in one request to have the same keys.
- **D-026 (2026-12-10): `web/proxy.ts`, not `middleware.ts`.** Next.js 16 renamed the middleware file
  convention to `proxy` (checked in the bundled docs, `node_modules/next/dist/docs`). It runs on the Node
  runtime and gates every route, API routes included. The session cookie is `exp.HMAC-SHA256(exp)` with
  `SESSION_SECRET`, httpOnly, 14 days.
- **D-027 (2026-12-10): The security page's candles come from Yahoo's chart endpoint, fetched server-side**
  (`query1.finance.yahoo.com/v8/finance/chart/{symbol}`, the endpoint yfinance wraps; cached 15 min for
  daily bars, 2 min for 15-min bars). The DB stores only snapshots, not full OHLC history. MA, Bollinger
  and RSI are computed in TypeScript (`web/lib/indicators.ts`). The interlisted check compares the
  daily close of the TSX line with the US line × USDCAD (Yahoo `CAD=X`).
- **D-028 (2026-12-10): `make dev` uses seeded mock data.** `engine/scripts/seed_mock.py` runs the real
  engine offline (MemoryDB, FakeAlpaca, the TSX sim and a synthetic panel) for a Day-0 research run plus
  three simulated days, and writes `web/lib/mock-data.json` (gitignored, ~10 MB). Monitor quotes in mock
  mode are made up and labelled `source=mock`. The deployed dashboard never sets `MOCK_DATA`.
- **D-029 (2026-12-10): Two dashboard numbers are computed in the web layer, with formulas in the code.**
  Parametric VaR/CVaR (normal, 95%, 1-day) come from the consolidated equity curve's daily returns; the
  historical figures come from the engine's `risk_metrics`. The strategy correlation matrix on RISK uses
  OOS backtest daily returns, because five live days are too few. Live Sharpe and the live-vs-backtest z on
  STRAT use the same z formula as the nightly review (`allocator.live_zscore`), applied to the
  virtual-book P&L divided by the capital allocated.
- **D-030 (2026-12-10): Outside the test window, trade-workflow runs still write a market snapshot and a
  `monitor` heartbeat** (no broker calls), so MKT and the ticker tape stay current before Day 1 and after
  Day 5.
- **D-031 (2026-12-10): `SESSION_SECRET` is optional on the dashboard.** When it is unset, the cookie
  signing key is HMAC-SHA256(`SUPABASE_SERVICE_KEY`, "mqt-session-v1"). That key is already
  server-only, so this removes one secret Kai would otherwise have to create. Setting `SESSION_SECRET`
  still overrides it. Rotating the Supabase key logs every session out, which is acceptable.
- **D-032 (2026-12-10): Verdict details the spec leaves open.** The readiness score is a fixed
  100-point rubric (`final.py`, section 5) computed only from DB facts and the cited sources. Trade
  runs that ended `ok`, `skipped` or `halted` (a deliberate safety stop) count as completed; `error`
  and never-finished runs do not. The verdict is written once, by the first research run after the
  last test session closes, and a rerun replaces it.
- **D-033 (2026-12-10): Multi-role strategy pipeline and a continuous test.** At Kai's request the
  engine runs as four deterministic roles. There is no LLM anywhere; "agent" here means a scheduled job
  with a fixed rule.
  - **Lab (generator)**, `lab.yml` every 3 h, `research_run --lab`: a genetic search of
    `lab.budget_per_run` variants (scaled by the minutes budget on a private repo). It skips genomes
    already in the new `trials` table and counts every trial toward the DSR correction.
  - **Incubator**: candidate → **shadow** (zero capital, simulated on live prices) → **probation**
    (25% of its inverse-vol weight for 20 sessions) → **live**.
    - Seats: `max_shadow` 20 in shadow, at most 3 per group.
    - Probation needs ≥ 10 shadow sessions (2 for a strict pass), a forward-vs-backtest z ≥ −0.5,
      a screen that still passes, a free capital slot (K ≤ 6), and correlation < 0.7 with every
      capital holder.
    - Live needs ≥ 20 probation sessions and z ≥ 0 over the whole forward record.
    - Shadow retires on z < −2 or after 40 sessions.
    - The inverse-vol baseline holds capital only while nothing else does.
  - **Risk officer**, every trade run (15 min), replacing the nightly demotion. It cuts a probation
    or live strategy when its forward drawdown exceeds min(10%, max(3%, 1.5 × backtest max DD)), or
    when its z < −2 after ≥ 3 sessions. The cut strategy's shares are sold that same run as intraday
    orders. It then waits out a 20-session cooldown.
  - **Feedback**: a Beta(α, β) score per family / generated group, with decay 0.98 per run and
    weights in `config.scoreboard`. It is updated from screen results, probation, graduation, cuts and
    retirements. Lab budgets come from Thompson sampling with a 5% exploration floor. The nightly
    run's Optuna trials per family use the same scores.
  - **Deviation from SPEC §8 "promote only if"**: a strategy can now get *capital* without clearing
    the strict bar (OOS Sharpe > 1, DSR > 0.95, PBO < 0.3 …). It needs the looser screen
    (`pipeline.screen`: OOS Sharpe > 0.5, DD < 25%, PBO < 0.5, ≥ 30 trades, profitable at 2× costs)
    *plus* 10 sessions of forward evidence that do not contradict the backtest. It then starts at a
    quarter weight. Why: Day 0 showed the strict bar passes nothing (405 trials, best OOS Sharpe
    1.04, SR0 ≈ 2.8 inflated by a fat left tail). Forward shadow evidence is not exposed to the
    multiple-testing bias that DSR corrects. The strict bar still applies to a direct Day 0
    promotion and fast-tracks a strategy through shadow.
  - **Continuous window** (`test_window.mode: continuous`): every session from the start date,
    open-ended. It skips `pauses` (2026-12-19 … 2027-01-03), and the book goes flat at the close of
    the last session before a pause.
    - Checkpoint verdicts ("CHECKPOINT k VERDICT", the D-032 template) are written after the 5th
      session, every week's last session, and the last session before a break. Each is written once.
    - `jobs.window --finished` stays false while there is no `test_end_date`, so `trade.yml` is never
      switched off automatically.
  - **Storage**: equity and trade detail are stored only for strategies that pass the screen or hold
    a seat; every other trial is one `trials` row. Engine and dashboard reads page past PostgREST's
    1000-row cap.
  - **Actions minutes**: standard runners are free on a public repo (checked, research/NOTES.md), so
    `REPO_PRIVATE=false` turns the budget off. Unknown visibility counts as private, and there the lab
    steps aside when the month is on pace to exceed `actions.target_minutes`. GitHub disables a public
    repo's schedules after 60 days without repository activity: someone must commit, or re-enable
    them, at least every 60 days.
  - **Bugs fixed on the way**:
    - Demoted strategies' shares were never sold. Books held by a strategy without capital now wind
      down.
    - `max_dd` ignored a loss on the first day.
- **D-034 (2026-12-10): Live paper trading starts Fri Dec 11, not Mon Dec 14 (Kai's call).** It's
  set in the DB (`settings.test_start_date`); `config.yaml` keeps 2026-12-14 as the fallback default.
  Starting tomorrow rather than mid-afternoon today lets the evening research run trim the shadow seats
  first. It also adds a full session before the holiday pause: 6 instead of 5. Checkpoint rule refined:
  weekly and pre-break verdicts start only once `test_trading_days` (5) sessions have traded, so a Friday
  start doesn't get a one-session verdict. With a Monday start the schedule is unchanged. Checkpoint 1 =
  Fri Dec 18 (6 sessions).
- **D-035 (2026-12-10): The dashboard quotes live prices itself (Kai: "make sure it updates LIVE").**
  The engine still writes a 15-min snapshot. The dashboard now reads quotes directly, server-side, from
  market-data hosts only: Alpaca `data.alpaca.markets` snapshots (IEX feed) for US-listed symbols and
  Yahoo's spark endpoint for TSX, indices, futures, FX and rates. It never touches the trading API.
  Panels poll every 5 s while NYSE or TSX is open, and every 60 s otherwise. A Yahoo quote more than
  5 min old while its market is open is labelled DELAYED. When neither source answers, the engine
  snapshot is shown, labelled LAST RUN. MAIN and PORT re-mark the last broker positions at live prices:
  equity = last run equity + Σ qty × (live − run price), with live USDCAD for the CA sleeve. That is a
  display mark only; orders, risk and the ledger still use the engine's own run. Keys stay server-side,
  and a 4 s cache caps upstream calls.
- **D-036 (2026-12-10): GitHub schedules need Kai as the actor.** `trade`, `lab` and `research` had
  0 scheduled runs on Dec 10, even after a cron-changing commit. Push-triggered CI ran normally. The
  commits are authored by the `claude` GitHub account, which has no write access here. GitHub's docs
  ("actor for scheduled workflows"; "Scheduled workflow stopped running") say a schedule runs as the
  user who last changed the cron or re-enabled the workflow, and that a user with write access
  reactivates it. Remedy: Kai disables and re-enables each scheduled workflow in the Actions tab. Rule:
  sessions don't touch `cron:` lines without asking Kai to repeat that.
  *Update:* the session's `gh` token acts as Modivadvisors, so the disable/enable API calls work from a
  session (the Actions permissions read path is blocked by the proxy; these two are not). Done 21:2x UTC
  for trade, lab and research. A manual `trade` dispatch then succeeded with actor Modivadvisors in 53 s and
  wrote its heartbeat.
- **D-037 (2026-12-11): Postgres starts the workflows; GitHub's `schedule:` is not trusted.** D-036
  did not fix it. After a second disable/enable at 23:50 UTC, exactly one scheduled run fired in the next
  18 h (`lab`, 17:07 UTC, 24 min late). No `trade` slot fired on the first trading day, and no
  `research` run fired. GitHub only promises "may be delayed during periods of high loads", and gives
  no fix. So the start signal moves to Supabase: `pg_cron` fires on time and `pg_net` calls GitHub's
  "create a workflow dispatch event" API. `ops.dispatch_workflow()` is in
  `supabase/migrations/20261211000001_dispatcher.sql`, and the jobs mirror the workflow crons (UTC).
  The Saturday research job passes `deep: true`, because dispatched runs have no `github.event.schedule`.
  The token is a fine-grained PAT that Kai creates: this repo only, Actions write. It is stored in
  Supabase Vault as `github_dispatch_token`, never in git. Without it the dispatcher records `no_token`
  and starts nothing. Check results with `select * from ops.dispatch_status limit 20` (2xx = accepted).
  The engine still decides whether a market is open, and order IDs are slot-based, so a duplicate start
  is harmless. After the token is confirmed, the `schedule:` blocks come out of the workflow files, so
  GitHub has one start signal and runs aren't doubled. For Dec 11 (before the token), the session started
  `trade` by hand at each slot from 18:19 UTC. The 18:19 run booked the Day 0 transfer and sent 7 orders.
  *Update 18:40 UTC:* Kai's token is in Vault. A test dispatch returned 204, and the `trade` run started
  within a second (actor Modivadvisors). The session loop is stopped. The `schedule:` blocks are removed
  from trade, research and lab, so pg_cron is the only start signal.
- **D-038 (2026-12-11): Many more strategies, and room to forward-test them (Kai: "try way more
  strategies, like correlation trading, test everything").**
  - *Pairs:* 41 economically linked, same-currency pairs instead of 10, in six themed baskets. US staples:
    KO/PEP, PG/CL, MO/PM, HSY/MDLZ, WMT/COST. US financials: JPM/BAC, V/MA, GS/MS, WFC/C, CME/ICE. US
    industrials and energy: XOM/CVX, COP/EOG, UNP/CSX, UPS/FDX, CAT/DE, LMT/NOC, ADP/PAYX. Other US:
    HD/LOW, MCD/YUM, T/VZ, DUK/SO, MRK/ABBV, ABT/MDT. Canada: 11 bank, energy, rail, lifeco, telecom,
    utility and gold pairs. ETFs: GLD/SLV, IEF/TLT, LQD/HYG, XLU/XLRE, XLE/USO, EFA/EEM, XLB/XLI.
  - *Pair strategies:* every pair is its own strategy (`pair`, long-the-laggard), so each relationship
    earns its own record. Each basket is a strategy too (`pairs`), and the original 10-pair `pairs`
    strategy keeps its id.
  - *Long/short:* the long/short versions (`pair_ls`, `pairs_ls`) run in shadow only. Long-only remains
    the rule for capital.
  - *Universe:* 32 US large caps were added for the new pair legs (147 instruments). Existing families
    on `us_stock` (RSI-2, Bollinger, reversal, low-vol, ML ranker) now see those names too. Their ids are
    unchanged and nightly research re-scores them.
  - *New families* (each has a hypothesis, textbook defaults and an Optuna space):
    - `sector_rel`: stock vs its sector ETF, with a rolling-beta residual z-score; buy stretched laggards.
    - `dual_momentum`: Antonacci; the best of SPY/EFA(/EEM) if it beats SHY, else IEF.
    - `vol_target`: SPY/QQQ/XIU scaled to a target volatility (Moreira-Muir).
    - `high52`: the stocks closest to their 52-week high (George-Hwang).
  - *Shadow capacity:* raised from 20 seats (3 per family) to 150 (10 per family). Shadow costs no money,
    only trade-run compute, and the gates to capital are unchanged: the screen to get a seat, forward
    sessions, probation at quarter weight, and the risk officer. With many more strategies tested, the
    trial count rises, so DSR gets stricter automatically. Trials are counted, rejected ones included.
- **D-039 (2026-12-11): A resize counts as a trading decision.** The minimum-trades rule (screen 30,
  strict 40 OOS trades) counted only round trips (flat → held → flat). Strategies that stay invested
  and only resize (vol targeting, the inverse-vol baseline) scored 0 and could never pass. The rule's
  purpose is enough independent decisions to judge, so the count is now round trips plus resize days:
  OOS days with no entry or exit whose total weight change is at least `validation.rebalance_min_turnover`
  (2% of the book). Entry and exit days are not double counted, so ordinary strategies score as before.
  Stored as `oos_round_trips` and `oos_rebalances`; `oos_trades` is their sum. Walk-forward clones carry
  no turnover series, so they still count round trips only.
- **D-040 (2026-12-11): A fuller nightly report, written after the close.** Kai asked for a nightly
  report listing the strategies used with a TL;DR, every trade, each strategy's gain or loss, the P/L,
  and what to watch the next day. The report stays a fixed template with no LLM.
  - *Sections:* TL;DR; book; regime; every seated strategy (live, probation, shadow), with P&L today
    and since it started, backtest Sharpe and max drawdown, and a two-part summary taken from its
    hypothesis (the rule, then the first sentence of its rationale); every real order with its fill and
    stated reason; shadow strategies' simulated fills; watch next session (holidays, early closes,
    trading pauses, the last session before a break, checkpoints, events from `events.yaml` with
    UNVERIFIED marked, the regime's exposure scale, strategies near probation or graduation, capital
    holders at half their risk-officer drawdown limit or worse, risk limits ≥ 80% used, halts).
  - *Shadow trades are now recorded:* new table `shadow_trades` (RLS on, no policies). Until now only
    shadow books' running P&L was stored. A failed insert is logged and never stops a trade run.
  - *Written twice:* by the post-close trade run (~16:07 ET, both markets closed), so a report exists
    even if research fails, and again by research (~17:13 ET), which adds research results and stage
    changes. Same row (`daily_reports.date`), upserted.
- **D-041 (2026-12-11): The daily report is emailed every trading night.** Kai asked for it.
  `jobs.email_report` runs as the last research.yml step, even if research failed, at about 5:15 pm ET.
  It sends that day's `daily_reports` row as HTML (a small converter for our own template) plus the
  plain markdown, through Gmail SMTP (smtp.gmail.com:465, SSL) with an app password. Credentials and the
  recipient live only in GitHub secrets (`SMTP_USER`, `SMTP_PASSWORD`, `REPORT_EMAIL_TO`), never in the
  public repository. It sends once per day (`settings.report_emailed_date`), skips days with no NYSE or
  TSX session, and logs and skips if the secrets are missing. A failed send never fails the workflow.
  No LLM: the email is the same template as the RPT panel.
- **D-042 (2026-12-11): A Claude manager agent and a council book, with AI trading allowed in one
  capped sleeve.** Kai changed the core "pure quant, no LLM" rule. He wants an agent that runs
  everything as fund manager and software engineer, and that may make paper trades with enough evidence,
  "like a stock pitch", approved by a council of five agents by majority. His answers: fix, test and push
  on its own; nightly email only; labelled AI commentary; 10% of the book in total and 3% per pitch;
  simple majority (3 of 5); our 147-instrument universe; meets nightly with rule-based exits.
  - *Design:* the agent never touches a broker. It writes `council_pitches` rows (thesis, evidence,
    entry limit, stop, target, max hold, weight, and all five votes). Each trade run turns approved rows
    into one extra book, `council`, after `quant/council.py` re-checks every limit in code: universe,
    votes, 3%/10%, stop below entry and target, max hold ≤ 60, one position per symbol, and expiry
    after 2 sessions unfilled. The table's CHECK constraints are an independent second guard. Exits are
    mechanical (stop, target, time, or an approved 'close' pitch). Every other limit applies unchanged:
    per-name and sector caps, the kill switch, buying power, stale data, and flattening before breaks.
  - *Unchanged:* the systematic strategies, their validation and pipeline, and the template report
    (still no LLM). The council book is not regime-scaled or inverse-vol weighted (its sizes come from
    the pitch), and the risk officer's backtest-based cut doesn't apply (it has no backtest); its stops do.
  - *Email:* the agent emails from Kai's Gmail via the connector, so the SMTP job (D-041) is off
    (`report_email.enabled: false`) and kept only as a fallback.
  - *Limits of the agent:* it may pause trading (TRADING_ENABLED=false) on a clear malfunction, but never
    flattens, changes safety rules, raises limits or edits the test calendar without Kai.
- **D-043 (2026-12-11): The firm: analysts, board, PM and compliance.** Kai named the roles and widened
  the agents' powers.
  - *Analysts:* the research run and the lab (systematic, unchanged). They find, backtest and screen
    strategies and simulate the best in shadow.
  - *Board:* five Claude members (quant, risk, fundamentals, macro, devil's advocate) meet nightly and
    vote, 3 of 5.
    - Board approval now **replaces** the automatic shadow → probation step
      (`board.require_approval`; `lifecycle.review` no longer promotes). Kai chose "screen + board, then
      quarter size".
    - The trade run applies approvals (`quant/board.py`) only if the strategy is still in shadow, a
      capital slot is free and its backtest correlation with holders is under the limit.
    - Probation (25%, 20 sessions) → live is unchanged and mechanical. The board can revoke a holder.
  - *PM:* the engine executes approved strategies every 15 minutes. A Claude PM agent checks in hourly
    (Kai's choice), reviews in depth at midday, and reports nightly. It writes `pm_actions`
    (`quant/pm.py`, checked in code every run):
    - `exit`: take profit or cut. This includes idea-book positions when it judges the target met, as
      Kai asked.
    - `skip`: don't add to a position.
    - `add`: act intraday on an approved strategy's logic. Capital holders only, the strategy's universe,
      ≤ 2% each, ≤ 10% in total, a stop below the price, ≤ 7 days.
  - *Idea book:* the single-stock pitches of D-042, kept (Kai's choice).
  - *Compliance:* code and DB constraints. Agents only write rows; the engine executes them.
  - *Next:* shorting up to 130/30 (Kai's choice), after checking Alpaca's short-selling rules (D-044).
- **D-044 (2026-12-11): US shorting, 130/30 (Kai's choice in D-043).** Built behind
  `risk.allow_short_us`, pushed off (0f6e134), then switched on once the tests and CI passed.
  - *Scope:* US sleeve only. The TSX simulator stays long-only (it can't borrow). No options, no margin
    borrowing beyond what short proceeds pay for.
  - *Limits (code, `quant/risk/limits.py`, all unit tested):* each short ≤ 5% of the book
    (`max_short_single`); shorts ≤ 30% per sector; US longs ≤ 130%, shorts ≤ 30% and net ≤ 100% of the
    US sleeve, so the extra 30% of longs is paid for by short proceeds, not borrowed cash. The
    reserved-USD guard on buys is unchanged (short proceeds count as cash once the short fills).
  - *Alpaca rules (research/NOTES.md):* shorts only in names Alpaca marks shortable and easy to borrow,
    checked every run (unknown → no short; a name that stops being easy to borrow is bought back).
    Whole shares only. One order can't go from long to short, so a flip is split across two runs.
    Short sales go in only as day limit orders in the regular session, never opening/closing-auction
    orders (not verified for shorts, so not used).
  - *Who may short:* long/short designs (`pairs_ls`, `pair_ls`) can now hold capital if all their
    symbols are US-listed; mixed or Canadian ones stay shadow-only. They still need the board's 3-of-5
    approval (`board.apply` refuses a design that can't hold capital). The PM may write a short `add`
    (negative weight, |w| ≤ 2%, stop above the price) only for a strategy that may short. The idea book
    stays long-only.
  - *Books:* virtual books realize P&L on shorts correctly (cover below the entry = gain). Exposure in
    the risk snapshot is gross (longs + |shorts|), with long and short US use reported separately.
  - *Kill switch:* unchanged. Alpaca's close-all buys shorts back; the weekly/daily loss limits apply.
  - *Costs:* Alpaca charges no borrow fee on easy-to-borrow names, and paper trading doesn't simulate
    borrow fees, so backtests carry none. Margin interest isn't charged at 130/30, because the extra
    longs are funded by short proceeds.
- **D-045 (2026-12-12): Alpaca only. Retire the TSX simulator; Canada through its New York listings
  (Kai).** Kai: "only trade things that Alpaca can trade or see. The paper trading account is meant for
  me to see actual changes in the money." His choices: keep Canada through NYSE listings, and make the
  book match the Alpaca account exactly. This replaces the SPEC's 70/30 US/CA split and the TSX sim.
  - *Checked on Alpaca paper (`GET /v2/assets/{symbol}`, 2026-12-12):* TSX symbols (RY.TO, XIU.TO, XIU)
    return 404, so Alpaca can't trade them. 35 Canadian companies on NYSE/Nasdaq/NYSE American and 3
    Canada ETFs are tradable and easy to borrow; they are listed in research/NOTES.md.
  - *Universe:* all `.TO` lines removed (44). The Canadian names are `ca_stock` and the Canada ETFs
    (EWC, FLCA, BBCA) are `ca_etf`. Every instrument is `market: US`, in USD. Research marks instruments
    that are no longer in universe.yaml inactive in the DB.
  - *Strategies:* the Canada families keep their logic on the US lines. Energy: CNQ/SU/CVE/IMO. Banks:
    RY/TD/BMO/BNS/CM in place of ZEB. Gold: AEM/WPM/FNV/B. The broad Canada benchmark is EWC (in place of
    XIU) in the CAD regime, overnight, calendar and vol-target families, the regime vote (renamed
    `canada_below_200`) and `bench_trend(mkt=CA)`.
    - The CA pair basket uses the US tickers: CNR→CNI and T→TU. CM/NA is dropped (NA isn't on a US
      exchange).
    - The TSX sector-ETF variants are dropped. Canadian names are measured against EWC in `sector_rel`.
    - Old stored specs with `.TO` symbols still rebuild, but their signals are dropped before sizing.
    - Hypotheses note that NYSE-listed Canadian names carry the CAD move in USD.
  - *Engine:* `sleeves.tsx_sim: false`, `us_target 1.0`, `ca_target 0`. The config loader refuses a CA
    target while the sim is off. The trade run treats the TSX as having no session, makes no sleeve
    transfer, and clears any reserve, CAD cash, CA positions and CA virtual books it still finds, with a
    WARN event. The book (equity_curve `total`) is the Alpaca equity, and no `ca` scope is written. The
    TSX sim code stays in the repo, but nothing can reach it while `tsx_sim` is off.
  - *Live baseline:* inverse_vol-a645d1f6 (with XIU.TO and ZAG.TO) is retired. inverse_vol-bb83de4f
    (SPY/IEF/GLD/EFA/EWC/TLT) takes its place as live baseline, with the old US virtual book (its US
    shares) moved to it. This is the same rule as before, re-listed, not a new promotion, so it doesn't
    go to the board.
  - *Books reset (DB, 2026-12-12):* the simulated XIU.TO/ZAG.TO holdings were closed on paper and the
    $30,000 reserve released. The $450 simulated FX fee and the CAD P&L were written off, so the book
    equals Alpaca equity from the next run. The Dec 11 history (sleeve_transfers, CA orders and fills)
    is kept, with an events_log note.
  - *Reports and dashboard:* the benchmark is 70/30 SPY/EWC (USD). The SLEEVES panel became ACCOUNT, the
    TSX status badge is gone, PORT shows exposure by country, and the reports drop the CA sleeve lines.
- **D-046 (2026-12-12): up to 12 strategies may hold capital at once (Kai).** `allocator.max_live` goes
  from 6 to 12 (SPEC §9 said K = 6, configurable). Counted as before: live plus probation, so a 13th
  needs a free seat (the board's `board.apply` and research's day-0 pick both read this value).
  Nothing else changes: each strategy is still capped at 30% of the book and weighted by inverse
  volatility, then scaled by the regime, and every risk limit still applies. With 12 seats full each
  gets about 8% of the book. The fund is fully used from 4 strategies on, so more strategies spread
  the same money thinner (more diversification, smaller bets each); they don't add leverage.
- **D-047 (2026-12-15): no opening/closing auction orders on the paper account; two more intraday
  families (Kai asked for intraday strategies and a full health check).**
  - *Auction orders off:* on Mon Dec 14 the 09:07 ET run sent its first five market-on-open (`opg`)
    orders (EFA, EWC, GLD, IEF, TLT). Alpaca accepted them and expired them unfilled at 09:33. The 09:37
    run re-sent them as marketable-limit DAY orders, and they filled. Alpaca forum threads (staff and users)
    say the paper account doesn't run real auctions and `opg`/`cls` orders there may expire or be
    cancelled (research/NOTES.md). New `alpaca.auction_orders: false`: pre-open runs wait, the first run
    after the open sends DAY limits, and overnight buys in the 15:00–15:45 window go in as DAY limits.
    The auction path stays in the code (tested) behind the switch.
  - *Intraday families:* `intraday_gap` (fade an opening gap of ≥ `gap_min` below yesterday's close; buy
    after the first 15-minute bar, flat by 15:45) and `intraday_imom` (Gao, Han, Li & Zhou 2018: if
    the market is up more than `thr` from yesterday's close by an early bar, buy in the afternoon and
    sell by 15:45). Same universe (SPY/QQQ/IWM), long only, one trade per session at most, same
    no-look-ahead rule, judged like every family (search 2018–19, OOS from 2020, all trials counted).
    A quick check before adding them: after the 5 bps-per-side cost floor neither is profitable OOS (gross
    OOS Sharpe 0.16 and −0.05), the same reason ORB/VWAP fail (gross Sharpe ≤ 0.4 eaten by ~1 round trip
    a day). They are expected to be rejected; they are added so research tests them nightly, not to lower
    any bar.
  - *Shadow books follow the capital path's filters (bug fix, found by the board on Dec 14):* shadow
    books re-sized every run from live prices with no rebalance band or minimum order, so two 52-week-high
    shadows bought and sold 1 AAPL share back and forth all day, adding simulated costs a capital-holding
    strategy wouldn't pay. `update_shadows` now skips changes inside `risk.rebalance_band` and below
    `risk.min_order_usd`, as `make_and_submit` and `build_orders` do.
- **D-048 (2026-12-18): The book was not flat over the Dec 19 – Jan 3 pause (bug, fixed; one-off deviation).**
  The 15:07 ET run sold the whole inverse-vol baseline before the pause, but the 15:52 ET run bought it back:
  the last-day exit only applied inside the cls window [15:00, 15:45) ET. Fix (3691add): `closing_out(phase)`
  (open and (cls window or past the flat time)) drives the last-day exit for capital, wind-down and shadow
  books until the close; the test now runs the 15:52 ET and post-close slots. About $11.1k (11% gross:
  IEF, TLT, EFA, EWC, GLD, SPY) is held through the pause. Agents can't place orders, so flattening it means
  Kai running `kill.yml` (which also sets TRADING_ENABLED=false). The board (5/5) recommended holding and
  leaving the choice to Kai. This is a deviation from "flat before a pause", not a policy change. P&L over
  the pause is off-test and is kept out of forward-test statistics.
- **D-049 (2026-12-21): paused days no longer report "today +0.00%" (reporting bug, fixed).** With positions held
  over the pause (D-048) and no trade runs marking the book, the Dec 21 report showed Friday's equity as if it
  were today's. A report on a day without a mark now says when the book was last marked and shows today as n/a.
  Paused trade runs also read the Alpaca account (read-only) and log its equity to `events_log`; the report
  quotes it. It is not written to `equity_curve`. **Correction to D-048 (found by the board):** that only defers
  the pause P&L. The first mark on Jan 4 is compared with Dec 18, so the whole pause move will count as one
  test day in the daily report, the daily-loss check and the final report's returns. No code excludes it yet;
  how to treat it is open for Kai to decide before Jan 4.
- **D-050 (2026-12-22): Claude models by task (Kai).** Routine work runs on the lighter Sonnet tier (hourly
  checks, collecting health facts, the nightly email). Judgement runs on the stronger Opus tier (trade
  calls, the midday review, pitches, the board, strategy research, code fixes). The model is set on each
  scheduled task; `agent/PLAYBOOK.md` says how work is split inside a task. An hourly check on the light
  tier must get a strong-tier second opinion before a discretionary `exit` or `add`. Nothing changes in
  the engine: research, the lab and the trade runs are Python and use no Claude model.
- **D-051 (2026-12-22): a trading pause doesn't count as a test result (Kai; closes D-049).** A pause's P&L is
  the first mark after it minus the last mark before it. That amount is taken out of every return: the daily
  report, the checkpoint verdicts, the strategy reviews and risk officer, inverse-vol weights, VaR and drawdown,
  and the dashboard's P&L. Benchmarks skip the same stretch. The account value always shows the real figure, and
  the report states the amount left out. Two exceptions: the −3% daily and −7% weekly loss limits still read the
  real account, because they are a safety brake; and closed round trips use real fill prices. Code:
  `jobs/window.py` (`exclude_pause_pnl`), mirrored in `web/lib/panels.ts`; switch: `test_window.exclude_pause_pnl`.
- **D-052 (2026-12-22): trading reopens for the holidays (Kai).** The pause, planned as Dec 19 – Jan 3, ends after
  Dec 21; the first session back is Tue Dec 22. NYSE holidays and early closes still apply through the calendar.
  Set in the DB (`settings.test_pauses`) and in `config.yaml`.
- **D-053 (2026-12-22): an original-research lab and a daily research session (Kai).** Beside the search over known
  strategy families, the firm now develops its own models from a mechanism up (`research/lab/`, rules in its README).
  Data: the 1,000 most-traded US stocks and ETFs of each day since 2016, delisted names included. Researchers see
  2016–2023 only. 2024 onward is a sealed exam: one sitting per finalist, enforced by the database. Every test goes to
  the append-only `research_trials` table. Finalists need a net Sharpe above 1, alpha t above 3 after ten known factors,
  and an independent rebuild. A pass earns the engine's normal backtest, a shadow seat and a board pitch, never capital
  directly; no promotion gate changes. Signals stay pure code: Claude designs models, no model output comes from an LLM.
  `originals.yml` runs the tests in GitHub Actions, so keys and exam data never reach a session. A scheduled Claude task
  works on it every evening for at least 30 minutes (playbook §3b).
- **D-054 (2026-12-22): a new strategy comes with a picture and a walkthrough (Kai).** Only when one is implemented, never
  nightly for the existing ones. "New" means a strategy that trades the account for the first time, or the first seated
  strategy of a design the engine never had. Shadow variants of known designs, which the search swaps all the time, don't
  count. The nightly research run draws the card (`quant/reports/cards.py`): the rule in five plain steps, its most recent
  finished backtest trade (win or lose, never picked), its backtest against the S&P 500, and whether it passed the tests.
  Text comes from fixed templates (`quant/reports/explain.py`), no LLM. The PNG goes to a private storage bucket with a
  7-day link; the queue is the setting `strategy_cards`, which the nightly email empties. A failed card never stops
  research and is retried. New dependency: matplotlib.
- **D-055 (2026-12-22): the 52-week-high strategy takes the live seat from the inverse-vol baseline (Kai).** Neither passed
  every test, so Kai asked for one with a better return or less risk; Claude picked this one. `high52-66a79029` against `inverse_vol-bb83de4f`, out of
  sample since 2018: 14.3% against 5.5% a year, worst drop 20.3% against 21.3%, Sharpe 0.91 against 0.66, better in 7 of 9
  years. This overrides the board's 0 of 5 vote of Dec 14 and skips the quarter-size probation; the seat, the 30% cap, the
  regime scaling, every risk limit and the promotion tests are unchanged. The baseline goes to shadow and returns on its
  own if the risk officer cuts the new holder. The board shouldn't revoke it only for the tests it already failed when Kai
  chose it. Known weak points: its stock list is today's large companies, which flatters the backtest (since
  2018, holding all 62 equally made 18.7% a year, Sharpe 1.10, with a 31% drop: more return than the strategy, deeper drop;
  its return beyond that list is 2.9% a year, t 0.7, so not proven skill); it lost about 5% over the last 26 weeks; and it swings nearly twice as much.
  Passed over: `generated-c028ef39` (Sharpe 1.01). Its signal is the same for all 12 sector funds, so it always bought the
  first three in our list (XLE, XLF, XLK); that result is an accident of ordering.
- **D-056 (2026-12-22): symbols added to the universe get their full price history (data bug, fixed).** The daily price
  refresh only fetched the last few days, also for symbols the cache had never held, until the next full reload (30 days
  without a cache). The Canadian NYSE listings added on Dec 12 (D-045) therefore had about two weeks of prices, and no
  stored backtest has a trade in them before 2026: rules that use them were tested without them. `build_daily_panel` now
  downloads the full history of any symbol with less than a year in the cache. Results of strategies that use those names
  will change at their next evaluation. The 62 US stocks and the live strategy were not affected.
- **D-057 (2026-12-22): strategy votes are weighted; the PM votes too (Kai).** Kai asked for a hybrid of the board and Claude,
  "you and the quant have higher votes than the rest". The PM (Claude) and the quant have 2 votes each, the other four members 1:
  8 in total, 5 to pass an approval or a revocation. The PM and the quant together are one short, so they can't pass anything
  alone. The PM writes its vote down before the members vote. The idea book keeps 3 of 5, one member one vote. Everything after
  the vote (screen, slot, correlation, quarter-size start, risk limits) is unchanged. Weights: `config.board.votes`; the database
  refuses an approval below 5.
- **D-058 (2026-12-22): standing permissions (Kai: "approve everything straight up").** Without asking, Claude may: fix bugs, ship
  code, change the fund's database and manage its scheduled tasks, for this fund only and with all tests green, reporting it
  afterwards; and change how strategies are tested (costs, data, settings) when the evidence is measured and the rule was written
  down first, never making a pass mark easier. Kai hears from us once a night, plus at once if something breaks and trading is
  paused. `.claude/settings.json` lets sessions on this repo work without a prompt per command. Unchanged: no real money, no higher risk
  limits, no secrets in the open, the kill switch and the test calendar stay with Kai.
- **D-059 (2026-12-22): tests charge measured trading costs (Kai).** Measured from historical best bid/ask quotes at 09:45 New York, 2016-2023;
  the charge is the upper 95% bound of the mean half-spread plus 1 bp. A side: US stocks 6.5 bps (HSY, PAYX, YUM 9.5), Canadian companies in New York
  5, the eleven biggest funds 2, other funds 4, FLCA 13. This replaces max(5 bps, half an estimated spread): the estimate was noise for liquid names
  (NVDA 121 bps, GLD 43, SPY 1). The old rule stays for symbols without a measurement; market impact and the 2x stress test are unchanged. The average
  charge over the 127 symbols falls from 10.2 to 5.5 bps. Effect on the 18 seated daily strategies: Sharpe since 2018 changes by -0.03 to +0.13, median +0.02;
  the live one goes from 0.86 to 0.87. No promotion gate changed. Stored results update at each strategy's next evaluation. The lab
  charges by liquidity rank: 6.5 / 9.5 / 13.5 / 21.5.
- **D-060 (2026-12-22): a market-wide signal decides when to hold, never which symbols (generator bug, fixed).** Generated
  strategies ranked names by their lead signal. When that signal is one number for the whole market (yield curve, VIX, oil,
  calendar flags), every name tied and the first columns of our list won: `generated-c028ef39` only ever held XLK, XLF and XLE.
  - *Size, measured:* each of the 584 stored generated strategies was rebuilt on real prices with the list reversed
    (stand-ins for the three FRED series, which need a key; that doesn't matter for ties). The weights of 264 changed:
    250 with a market-wide signal (241 rules, 9 rankings) and 14 with ordinary ties (such as 0/1 breakout flags or
    closes exactly at the day's high). 8 held shadow seats, 21 were already retired, 235 never had a seat. None held
    capital. One more, `generated-fa8290a4` (retired), uses a basket that no longer exists and can't be rebuilt.
  - *Rule now:* names tied at the cut-off are all held and share the same total exposure in smaller slices, sized as the genome
    says (`size_positions(share_ties=True)`, every generated strategy). A market-wide signal can't be a RANK key: it is no longer
    generated, and a stored one is refused.
  - *Passed over:* breaking ties by ticker name (repeatable, but still an arbitrary pick); rejecting every genome with fewer slots
    than tied names (would throw out honest timing rules on large groups); forcing inverse-vol weights (the genome already
    chooses its sizing).
  - *Stored results:* the 8 shadow seats were retired the same day. The rules text of an affected rule changes, so it gets a new id
    and genome hash: old rows stay as history under the old id, and the lab may test the new rule as a new, counted trial. If a
    strategy seated under the old rule turns up later, the nightly run retires it and tests the new rule as one more trial. The
    trial count only goes up; no gate changed.
  - *Not changed, for Kai to decide:* the hand-written families still use "first columns win" on exact ties. That includes the live
    `high52-66a79029` (D-055), where several stocks can sit exactly at their one-year high: the list order affected its holdings
    on 41 of 2,256 days since 2018, last in September 2024. Also `high52-a93fa6f2` (shadow, 229 days) and, rarely, `ibs` and
    `reversal_5d`.
- **D-061 (2026-12-22): the 52-week-high strategies hold every stock tied at its high (Kai: "Build the tie rule").** Every stock
  exactly at its one-year high scores 1.0. With more of them than slots, the first in our list won; with at least twice as many,
  the average rank dropped them all and the book went to cash. Now all are held, in smaller equal slices with the same total
  exposure (`rank(method="min")` and `share_ties=True` in `make_high52`). This closes the point D-060 left to Kai for this family.
  - *Live `high52-66a79029`, 2018 to Dec 22, 2026, measured costs:* 14.25% to 14.39% a year, Sharpe 0.870 to 0.877, worst drop 28.6%
    both ways. Reversed list 14.51%, 20 random lists 14.12% to 14.58%. Only two monthly rebalances had more than 15 tied (Oct 2021:
    16, Aug 2024: 19), none reached 30. Shadow `high52-a93fa6f2`: 12.29% to 12.63% a year, Sharpe 0.805 to 0.827. Chosen because the
    list order no longer matters, not for the return.
  - *Trials:* 56, counted as 19,712 to 19,767. Ids, seats, statuses and gates are unchanged; so are the live holdings on Dec 22. The
    first possible effect is the month-end rebalance.
  - *Passed over:* `share_ties` alone (still goes to cash when twice as many tie); a second ranking signal as tie-breaker (one more
    choice to fit).
  - *Correction to D-055:* its 20.3% worst drop belongs to the walk-forward record, which switches parameters every six months. The
    rule that trades (15 stocks, 85%) fell 28.6% in Feb-Mar 2020, more than the baseline's 21%. That record itself hangs on a tie: three
    parameter sets had the same training Sharpe for early 2020 and the first one tried won (20.2% or 28.9%, depending on the order).
    Fixed in D-062.
  - *Not changed:* `ibs` and `reversal_5d` still use "first columns win"; ties there are rare.
- **D-062 (2026-12-22): exact training ties in the walk-forward keep the set closest to the textbook (Kai: "Merge with rule on").** When parameter
  sets tie exactly on training Sharpe, the first one Optuna tried wins, so trial order decides the record. The `optuna` pick and PBO have
  the same fault.
  - *Size, all 22 searched families:* 39 of 380 windows tie (4 families); in 2 the tied sets then returned something different
    (`high52` early 2020, `pairs` early 2024). Only `high52` moves visibly: Sharpe 0.83 with a 21.3% worst drop, or 0.78 with 29.1%, depending on
    the order. Its current window is tied too (0.85 or 0.90 at 15 stocks), so trial order picked the live rule. Numbers:
    `research/lab/notes/ties.md`.
  - *Rule, written down before the first run:* `validation.walk_forward_tie_rule: nearest_default` keeps the set with the fewest changes from
    the family's textbook set, then the lowest values. A tie means the data give no reason to leave the textbook. Passed over: averaging the
    tied sets (the record of a mix nobody trades, and the book still needs one set).
  - *What changes:* the nightly `high52` walk-forward candidate becomes 15 stocks at 0.90, a new id (`high52-99ce644d`) that has to
    earn its own seat. `high52-66a79029` keeps its id, seat and rules, but is then re-tested on its own, so its stored worst drop goes from
    21.3% to 28.6%. That is over the 25% shadow screen, but a live seat is judged on forward results only, and its loss limit is the 10% cap
    either way (tested).
  - *The switch to its own record would have come anyway in January 2027:* the id includes the last four windows, so the window opening on Jan 1 gives the
    nightly candidate a new id (`high52-014366f3` if the parameters stay). The live rule's parameters never roll forward, although its
    hypothesis says they are re-chosen every 6 months.
  - *Display:* a walk-forward backtest now stores the current parameters' own Sharpe, worst drop and CAGR, the tie counts, and whether the
    record is stitched or fixed. STRAT shows them under the stitched numbers. No gate reads them.
  - *Trials:* 901, counted as 19,768 to 20,668. No gate, seat or status changed, and no existing id.
- **D-063 (2026-12-22): a capital holder's P&L in the daily report starts when it gets capital (report bug, fixed).** `high52-66a79029`
  took the live seat at 15:53 ET on Dec 22 without a trade, yet the report showed its simulated shadow day, +$235, as LIVE while the
  book made +$20. The report now counts from the strategy's first mark with capital and says so. Display only: the ledger, the risk
  officer and the stored report of Dec 22 are unchanged. *Open:* `stage_returns` still counts the whole changeover day, so that
  simulated +0.78% is the first day of the live record the risk officer sees.
- **D-064 (2026-12-23): a name that was sold needs a fresh signal (Kai: "Fix stops everywhere").** `hold_from_rules` checked entries right after
  exits on the same bar. When a time, ATR or trailing stop fired while the entry signal was still on, the name was bought back at the same close, so the stop did nothing.
  - *Size, since 2018:* `trend_ma`'s ATR stop never acted (7,892 of 7,892 bought back). Generated rules with a stop: 89% bought back, 393 of 403 rules
    held something different from what they say, and in 127 no stop ever acted. Time stops of `pairs`, `rsi2`, `sector_rel`, `ibs`: about a third; `boll_z` 8%; `donchian` none.
  - *Rule, written down before the first run:* after any exit, the entry signal must be off for one bar with a price before the name can be bought
    again. Every caller, no new parameter. Passed over: dropping `atr_k` from `trend_ma` (leaves the
    generated rules broken), waiting one bar (only adds costs), waiting N days (one more parameter to fit), keeping the behaviour and rewording the texts.
  - *It is not an improvement in returns:* neutral for `trend_ma` (median Sharpe 0.60, with a working stop 0.56 to 0.60), neutral to worse elsewhere. The reason is
    that the stored, explained and tested rule is now the one that runs.
  - *Generated rules:* the text of a rule with a stop now says it waits for a fresh signal, which gives it a new id and genome hash. The next nightly run
    retires the three generated shadows that have a stop (`b9002ed3`, `301bfd27`, `d837e7fd`) and tests their new rules (`55e6413c`, `181f66a7`, `339c80a8`)
    as new, counted trials that need their own seat (the D-060 path). On these numbers the first two miss the 0.5 shadow screen (Sharpe 0.75 to 0.23 and 0.69 to 0.46); the third barely moves. The lab may test the
    other corrected rules again.
  - *Hand-written families* keep their ids, as in D-061. That includes the shadows `pairs-9c953b5e` and `pairs-c6becdb9`, whose holdings differ on 40 and 24 of
    2,256 days. The live `high52-66a79029` doesn't use this code.
  - *Texts:* `quant/reports/explain.py` says that a name waits for a fresh signal wherever a stop can fire. Stored backtests update at each strategy's next evaluation.
  - *Trials:* 160, counted as 20,669 to 20,828. No gate changed. Numbers: `research/lab/notes/stops.md`.
    A second session's independent check gave identical holdings in 72 of 72 strategies: 52 more trials, 20,979 to 21,030.
- **D-065 (2026-12-23): cached prices are re-adjusted after every dividend and split (data bug, fixed by the nightly PM).** Yahoo lowers all
  earlier adjusted closes when a stock goes ex-dividend. The nightly refresh only fetched the last days, so older cached closes stayed on
  the old scale, and the 30-day full reload never ran because every save made the cache look new (last full download: Dec 11).
  - *Effect:* 35 of 135 tickers have gone ex-dividend since then, leaving their older prices about 0.1% to 1.4% too high. SPY closed Dec 23 at 734.44. Its
    200-day average is about 732.5, but the engine saw about 734.7, so it voted "below". A replay of the old cache gives the
    stored label (RISK-OFF, 3 votes); correct prices give RISK-ON (1 vote: Canada). Both flipped votes are close calls (SPY by 0.3%, credit
    by about 0.005%; without the Dec 22 bar credit reads weak and the label is NEUTRAL). Backtests carry one false daily loss the size of the dividend per ticker, once; not re-measured.
  - *Fix:* a ticker whose adjusted close changed on the first overlapping date gets its full history again; a `daily_full` marker records the
    last real full download, so the 30-day reload runs, and once now. Cached bars that Yahoo has since dropped are kept and rescaled
    (on Dec 23 it no longer returned Dec 22 for 132 of 135 tickers). The board's quant and devil's advocate
    found two gaps in the first version (a dropped bar right before an ex-date; a failed second download), fixed the same night. Five tests.
  - *Consequence:* from the next run the exposure scale may go from 0.4 to 0.75 or 1.0 by the existing rule. No limit, gate or parameter changed.
- **D-066 (2026-12-24): the checkpoint verdict credits only strategies that passed the tests (report bug, fixed by the nightly PM).** The
  readiness score gave 15 points for "passed strict validation" to any holder other than the baseline. `high52-66a79029` holds its seat by Kai's
  decision (D-055) and failed four gates, so checkpoint 2 should read 53 of 100, not 68. The check now reads the latest stored backtest. The table also showed
  the US sleeve at +43%, which was the Dec 12 unwind moving money, not a return: sleeve rows are hidden while `tsx_sim` is off.
  One test. The stored checkpoint 2 text is unchanged. No trading, gate or limit changed.
- **D-067 (2026-12-24): every trade run logs its regime votes and margins (board request).** The `regime` table keeps one row per day, so the
  NEUTRAL reading at 18:07 UTC on Dec 24, between two RISK-ON runs, was overwritten and can't be explained. Each run now writes a `regime` row to
  `events_log` with all votes and the distance of SPY, EWC and HYG/IEF from their moving averages. Logging only: the label and the scaling are unchanged. One test.
- **D-068 (2026-12-25): two record fixes (Kai: yes to both).**
  - *Overfitting check:* when `research_run` re-tested a seat that the night's search hadn't regenerated, it passed no family returns, so PBO always
    fell back to all trials. D-011 says per family (all trials only under 5 family trials). Re-tests now use the night's trials of their own family.
    No threshold changed. *Effect on stored nights:* `high52-66a79029` 0.68 and 0.71 become 0.21 and 0.23; it still fails Sharpe, DSR and drawdown.
    Generated seats, all trials then family, Dec 22 to 24: 0.50 to 0.62, 0.68 to 0.72, 0.71 to 0.66: stricter on two of three nights, and the 13 retired on
    Dec 24 would have been retired either way. `inverse_vol` has too few trials and keeps the pool.
  - *Risk record:* a strategy that comes to capital from shadow is judged from its first mark with capital (`capital_returns`, the same start as the daily
    report, D-063). On the seat day only moves after that mark count, so a real loss that day is never dropped; with no later mark the record starts the
    next session. `high52-66a79029`: Dec 22 (+0.78%, simulated) leaves, the record starts Dec 23. Probation to live is unchanged, and so are all limits.
  - *Open:* daily returns divide by the previous session's allocation. On Dec 24 the allocation rose from about $12,000 to $30,000 at the open, so that day
    reads +1.77% in the record against +0.71% on the capital it had. It exaggerates losses in the same way. Not changed here. Two tests.
- **D-069 (2026-12-25): no doubled limit for the "Santa Claus rally" (Kai allowed 2x this week if it looked beneficial; it doesn't).** The cap in use is
  30% of the book per strategy. Window left: last four sessions of December and first two of January.
  - *Index, S&P 500 price:* +1.05% on average since 1950 (up 71%), but +0.39% since 2006 against +0.24% for any six days (t 0.3), and negative in each of the last three years.
  - *Our live strategy, `high52-66a79029`, replayed:* -0.31% on average over 16 windows (2010 to 2025), up in 7, worst -3.8%, against +0.35% for any six days; it trailed SPY by 0.5 points.
  - Doubling a position whose average in this window is a loss adds risk without expected gain. All limits stay; this permission isn't carried over to other weeks.
- **D-070 (2026-12-30): a holder's percentages use the capital it held during the session (report bug, found by the board's devil's advocate, fixed by the nightly PM).** The
  daily report divided a holder's P&L by its last allocation of the day. On Dec 30 the regime turned NEUTRAL in the 21:07 UTC run, after the close, so the allocation fell from
  about $30,040 to $22,477 with no trade, and `high52-66a79029` read -1.04% instead of -0.78%. The base is now the largest allocation of its last session. Dollar figures were
  right. Display only: the ledger, the risk officer and the stored Dec 30 report are unchanged. One test.
- **D-071 (2026-12-31): the checkpoint verdict counts a strategy from its first mark with capital (report bug, fixed by the nightly PM).** D-063 fixed this in the daily report only.
  Checkpoint 3 showed `high52-66a79029` at -$227.03 "Live P&L"; that starts at its first shadow mark on Dec 11, so it holds simulated money. Since it got capital it made -$197.37, as the
  daily report says. The same shadow days, with no allocation to divide by, made its gap z read n/a. Display only: the book's figures, the score, the risk officer and the stored checkpoint 3 are unchanged.
  One test. *Open:* the table lists only strategies that hold capital now, so the inverse-vol baseline's result from Dec 11 to 22 is missing from it.
- **D-072 (2027-01-01): a generated ranking gives its own reason first, for the side it holds (text bug, found by the board's fundamental analyst, fixed by the nightly PM).**
  The "why" listed the side conditions before the ranking, and the daily report shows only the first reason, so `generated-0513faeb` (holds the calmest ETFs) was explained by trends.
  `generated-959c7423` holds the *most* volatile stocks, yet its text cited the low-risk effect. The ranking's reason now comes first, and one that holds the side opposite to its usual
  story says it has no established reason. Text only: rules, ids, trial hashes, signals and gates are unchanged. One test. *Open:* entry conditions still quote a story without regard to their direction.
