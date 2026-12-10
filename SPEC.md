# MODIV QUANT TERMINAL: FULL BUILD SPEC FOR CLAUDE CODE

Read this whole document before you write any code. It is the complete spec. When you create the repo, save this file as `/SPEC.md`, then write a `CLAUDE.md` that sums it up in under 150 lines so every future session has the key rules.

---

## 0. WHO I AM AND WHAT THIS IS

- I'm Kai, a first-year Commerce student at Queen's University (Smith School of Business), based in Toronto/Vancouver (timezone America/Toronto).
- I'm applying to Queen's investment clubs. This project has two jobs: (1) a real experiment to see whether a systematic strategy can make money, and (2) a portfolio piece I can demo and explain in interviews. So every number must be explainable, and every trade must carry a written reason a finance interviewer would accept.
- I already built AXIOM, a separate Bloomberg-inspired market intelligence app. This project is a NEW, separate repo. Don't touch AXIOM.
- I build with Claude Code, deploy on Vercel, and use Supabase. I'm comfortable with the basics but not a senior engineer. Write clean, commented code and a README I can follow.
- How I want updates: short, direct summaries at each milestone. When you need something from me, give a numbered checklist with exact clicks and links, then stop and wait.

## 1. THE GOAL

1. Start with **$10,000 USD** of paper capital (a total book split between US and Canadian markets, see section 4).
2. **Day 0 (research):** pull data, backtest a strategy library, have the engine create its own strategy variants, validate them strictly, and send only the survivors live.
3. **Days 1 to 5 (live paper trading, one full trading week):** trade actively on live prices with full logging. Every trade must be traceable to a strategy, a signal, and a written hypothesis.
4. **Verdict:** answer three questions with numbers:
   - How much did it make (absolute, %, vs benchmarks)?
   - Is the edge statistically real or just luck/overfitting?
   - Could I actually run this with real money as a **Canadian resident**? (Section 12 has real regulatory blockers you must check.)
5. A **Vercel-hosted dashboard that looks like a Bloomberg Terminal**, where I check in every day and see everything: markets, portfolio, strategies, trades, risk, logs, reports.

**Pure quant. No LLM anywhere in the trading loop or report generation.** Statistical ML (like a LightGBM ranker) is allowed if it's validated walk-forward like everything else. Reports are generated from templates.

## 2. SCOPE: WHAT IT TRADES

**In scope:** US stocks, US-listed ETFs, Canadian (TSX) stocks and Canadian ETFs.
**Out of scope:** crypto, options, futures, forex trading, leverage, margin. (Futures, FX, rates and commodities still appear as *data* in the market monitor and as signal inputs.)

## 3. ARCHITECTURE OVERVIEW

```
                     ┌──────────────────────────────┐
                     │  GitHub Actions (scheduler)  │
                     │  trade-run  /  research-run  │
                     └──────────────┬───────────────┘
                                    │ runs Python engine
       ┌────────────────────────────┼─────────────────────────────┐
       ▼                            ▼                             ▼
 Alpaca PAPER API            Internal TSX simulator         Data sources
 (US stocks + ETFs:          (Canadian stocks + ETFs:       yfinance, Alpaca data,
  real paper fills)           simulated fills on            FRED, Bank of Canada
                              live/delayed quotes)          Valet API
       └────────────────────────────┬─────────────────────────────┘
                                    ▼
                        Supabase Postgres (single source
                        of truth for ledger, logs, metrics)
                                    ▼
                    Next.js dashboard on Vercel (read-only,
                    password-protected, Bloomberg-terminal UI)
```

Why it's built this way (keep these constraints in mind):
- **Vercel Hobby crons only run once per day**, so Vercel ONLY hosts the dashboard. All trading and research runs on **GitHub Actions**.
- **Alpaca doesn't trade TSX listings.** US names go through Alpaca paper (realistic paper fills). TSX names go through an internal simulator you build. Both feed one consolidated ledger.
- **Alpaca paper-only accounts get IEX market data only** (a thin slice of US volume). Use IEX for live quotes, and Alpaca historical SIP bars where the free plan allows them (check the current data-plan rules in Alpaca's docs). Use yfinance for long daily history and as a cross-check.

## 4. ACCOUNTS, MONEY AND CURRENCY

### 4.1 Setup checklist (give this to me as step 1, then wait)
1. **GitHub:** create a NEW **private** repo on my account: `gh repo create modiv-quant-terminal --private --clone`. Confirm `gh auth status` first.
2. **Alpaca:** I create a Paper account with **$10,000 starting cash**. Important: in Alpaca, resetting a paper account creates a new account with NEW API keys and disables the old keys. So the order is: set the balance first, generate keys second. Tell me this explicitly.
3. **Supabase:** a new free project called `modiv-quant`. I give you the URL and service role key.
4. **FRED:** a free API key from fred.stlouisfed.org.
5. **Vercel:** link the repo's `/web` folder as a Vercel project (root directory `web`).
6. **Secrets:**
   - GitHub Actions secrets: `ALPACA_KEY`, `ALPACA_SECRET`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `FRED_API_KEY`
   - Vercel env vars: `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` (server-only, never sent to the browser), `DASHBOARD_PASSWORD`, `SESSION_SECRET`
   - Local `.env` for dev (gitignored) plus a committed `.env.example`.

### 4.2 Capital split and the consolidated ledger
- The total book is $10,000 USD. Defaults in config: **US sleeve 70%, Canada sleeve 30%**, with min/max limits (Canada between 0% and 40%) so the allocator can move capital toward whichever side earns it.
- The Alpaca paper account holds all $10,000. On day 0 the engine "transfers" the Canada allocation out of Alpaca into the TSX sim:
  - It records a `sleeve_transfers` row: USD amount, the live USDCAD rate (Bank of Canada Valet API or yfinance `CAD=X`), the FX cost, and the CAD received.
  - **FX cost model:** configurable, default 1.5% (typical retail bank/broker FX spread). Also record what it would have cost with Norbert's Gambit (around 0.1% plus commissions) so the verdict can compare.
  - That USD is then marked **reserved** inside Alpaca and can never be used by US strategies. The engine enforces this with a hard check before every US order.
- **Consolidated equity (USD)** = Alpaca equity − reserved USD + (TSX sleeve value in CAD ÷ live USDCAD).
- Show everything in USD, with a CAD toggle on the dashboard.
- Rebalancing between sleeves happens at most once a week (config), and each move pays the FX cost.

### 4.3 Hard safety guards
- The engine refuses to start if the Alpaca base URL isn't the paper endpoint (`https://paper-api.alpaca.markets`). Unit test this.
- There are no live-money code paths. There is no "live mode" flag. Don't build one.
- On first run, assert that Alpaca equity is about $10,000 (±1%). If it isn't, stop and tell me.

## 5. REFERENCE REPOS (study these before building)

Clone into `/research` (gitignored). Read the relevant parts. Write `/research/NOTES.md` covering what you used from each, what you skipped, and why.

1. **https://github.com/stefan-jansen/machine-learning-for-trading** (code is MIT; book text is copyrighted, so don't copy prose)
   - The main source for methodology: ETF momentum and mean-reversion case study, intraday NASDAQ signal design, walk-forward research design, feature engineering, LightGBM ranking, Deflated Sharpe Ratio, event-driven backtesting, and how to bridge backtests to live trading.
   - Adapt code where it helps, with attribution comments. **Don't** run its ~4 GB data download.
2. **https://github.com/wilsonfreitas/awesome-quant**
   - The library menu. Pick from it for data, indicators, backtesting, portfolio optimization, and performance analytics. Justify each pick in NOTES.md. Requirements: maintained, pip-installable, installs fast on a GitHub runner, Python 3.11 compatible. Watch for candidates like vectorbt, pandas-ta or ta, quantstats, empyrical-reloaded, riskfolio-lib/PyPortfolioOpt, pandas_market_calendars or exchange_calendars, statsmodels, optuna. Verify each one is current before using it.
3. **https://github.com/Fincept-Corporation/FinceptTerminal** (AGPL-3.0, trademarked name, C++/Qt desktop app)
   - A **feature and UX reference only.** Look at its analytics module list (VaR, Sharpe, portfolio optimization, factor discovery), its data-connector catalog, and its terminal layout ideas.
   - **Don't copy any of its code** into this repo (AGPL would infect the project) and don't use its name or branding. Write all implementations yourself.

## 6. REPO LAYOUT

```
modiv-quant-terminal/
├── SPEC.md                    # this document
├── CLAUDE.md                  # condensed rules for future sessions
├── README.md                  # setup, architecture, how to pause/kill
├── Makefile                   # make dev | test | research | trade-dry
├── .env.example
├── engine/
│   ├── pyproject.toml         # Python 3.11, pinned deps
│   ├── config.yaml            # ALL tunables live here
│   ├── universe.yaml          # tickers, metadata, sector, currency, listing
│   ├── events.yaml            # known macro/market events (verified dates)
│   ├── quant/
│   │   ├── data/              # loaders: alpaca, yfinance, fred, boc, cache
│   │   ├── calendars.py       # NYSE + TSX sessions, holidays, early closes
│   │   ├── features/          # signal primitives (section 8.2)
│   │   ├── strategies/        # base strategy classes (section 8.1)
│   │   ├── generator/         # variant generator (section 8.2)
│   │   ├── backtest/          # vectorized + event-driven engines, cost models
│   │   ├── validation/        # walk-forward, DSR, PBO, bootstrap
│   │   ├── allocator/         # live/shadow selection and weights
│   │   ├── risk/              # hard limits, kill switches
│   │   ├── execution/
│   │   │   ├── alpaca_broker.py
│   │   │   └── tsx_sim_broker.py
│   │   ├── ledger/            # sleeves, FX, reconciliation, P&L
│   │   ├── reports/           # template-based daily + final reports
│   │   └── db/                # Supabase client, typed writes
│   ├── jobs/
│   │   ├── trade_run.py
│   │   ├── research_run.py
│   │   ├── market_snapshot.py
│   │   └── kill.py
│   └── tests/
├── web/                       # Next.js dashboard (section 11)
├── supabase/migrations/       # SQL migrations (section 10)
├── research/                  # gitignored clones + NOTES.md (committed)
└── .github/workflows/
    ├── ci.yml
    ├── trade.yml
    ├── research.yml
    └── kill.yml
```

## 7. UNIVERSE AND DATA

### 7.1 Universe (`universe.yaml`)
On day 0, check every ticker: it must still trade, have usable data, and price above $5 (or C$5). Drop anything that fails and log the reason. Ticker names may have changed since this was written, so verify them; don't assume.

**US ETFs:** SPY QQQ IWM DIA; sector SPDRs XLK XLF XLE XLV XLY XLP XLI XLU XLB XLRE XLC; SMH; TLT IEF SHY; LQD HYG; GLD SLV; USO; UUP; EFA EEM; EWC (Canada ETF, used to link the two markets).

**US stocks:** AAPL MSFT NVDA AMZN GOOGL META TSLA AVGO JPM V MA UNH XOM CVX LLY COST HD PG JNJ BAC WMT NFLX AMD CRM ORCL KO PEP MRK ABBV ADBE. Also the NYSE listings of interlisted Canadian names: RY TD SHOP ENB CNQ SU CP CNI BMO BNS TRP BN MFC.

**Canadian ETFs (TSX, `.TO` on Yahoo):** XIU XIC ZEB XFN XEG XGD XRE ZAG ZCN VFV HXT.

**Canadian stocks (TSX):** RY TD BNS BMO CM NA SHOP CSU ENB TRP CNQ SU CVE IMO CP CNR ATD WCN NTR BN MFC SLF GWO POW L DOL FTS EMA AEM WPM T BCE GIB-A.

Metadata per ticker: name, exchange, currency, sector (GICS-like), asset_type, interlisted_pair (for example RY.TO ↔ RY), and typical spread in bps (estimated on day 0 from quotes, refreshed nightly).

### 7.2 Data sources
| Need | Source | Notes |
|---|---|---|
| US live quotes/bars | Alpaca market data (IEX feed) | 1-min and 15-min bars, latest quote |
| US history | Alpaca historical bars + yfinance | Daily from 2010 or earlier; intraday as deep as allowed |
| TSX live | yfinance (`.TO`) | **Check how fresh it is.** Store the quote timestamp with every price. If quotes are delayed, the sim must fill on the delayed price plus extra slippage, and the dashboard must label CA prices "DELAYED" |
| TSX history | yfinance | Daily is deep. **Intraday only goes back about 60 days**, so flag intraday CA backtests as LOW CONFIDENCE |
| US macro | FRED | DGS10, DGS2, T10Y2Y, DFF, CPIAUCSL, UNRATE, BAMLH0A0HYM2 |
| Canada macro + FX | Bank of Canada Valet API (free, no key) | Official USDCAD, GoC bond yields, BoC policy rate |
| Market monitor | yfinance | ^GSPC ^IXIC ^DJI ^RUT ^GSPTSE ^VIX ^VIX3M, ES=F NQ=F YM=F RTY=F, CL=F BZ=F NG=F GC=F SI=F HG=F, ^TNX ^IRX ^FVX ^TYX, CAD=X DX-Y.NYB EURUSD=X JPY=X |
| Calendars | pandas_market_calendars or exchange_calendars | NYSE (XNYS) and TSX (XTSE): holidays and early closes differ between the two |
| Events | `events.yaml`, maintained by hand | FOMC, US CPI, US NFP, BoC decisions, Canada CPI/LFS, monthly options expiry. **Verify every date from official sources** and cite the source URL in the file |

### 7.3 Data hygiene
- Cache all history as parquet in the GitHub Actions cache, keyed by date.
- Use adjusted prices for signals and backtests. Use raw prices for order sizing.
- Every run checks data freshness. A symbol whose latest bar is older than the configured limit can't trade that run. Log it.
- Cross-check yfinance against Alpaca on overlapping US daily closes. More than 0.5% disagreement gets logged as a data-quality event.
- **Survivorship bias warning:** the universe is today's names, so backtests are biased upward. Say so on the BT panel and in the verdict.

## 8. STRATEGY ENGINE

Every strategy is a class with: `id`, `family`, `params`, `universe_filter`, `timeframe` (1d or 15m), `generate_signals(data) -> target positions/weights`, `exit_rules`, and a plain-English `hypothesis` string that explains WHY it should work (the economic intuition, not just the rule).

### 8.1 Base library
1. **Trend / time-series momentum:** MA crossovers (20/50, 50/200), Donchian 20/55 breakouts, 12-1 momentum, with ATR stops.
2. **Cross-sectional momentum:** rank sector ETFs (US and CA separately, then combined) on a 3/6/12-month blend with the most recent month skipped. Hold the top N, rebalance weekly.
3. **Short-term mean reversion:** RSI(2) < 10 while above the 200DMA (Connors-style), IBS (internal bar strength), Bollinger z-score, 5-day reversal on large caps.
4. **Pairs / stat-arb:** Engle-Granger cointegrated pairs within a sector and currency (for example RY/TD, CNQ/SU, CP/CNR, XOM/CVX, KO/PEP). Default is long-only, buying the laggard. A full long/short version runs in **shadow mode only**.
5. **Intraday (15-min bars, US focus):** 30-minute opening-range breakout and VWAP reversion. Every position is flat by close. These must tolerate scheduler lag (see 9.3).
6. **Overnight anomaly:** buy at the close, sell at the open (SPY, QQQ, XIU). US uses Alpaca `cls`/`opg` order types; the TSX sim fills at official close/open prices. This one exists to test whether costs kill it.
7. **Calendar effects:** turn-of-month, pre-holiday, and the mid/late-December seasonal window. Test them; don't assume they work.
8. **Low-volatility anomaly:** rank by trailing realized vol, hold the lowest-vol names (needs prices only).
9. **Canada-specific cross-asset ideas:**
   - Energy rotation: hold CA energy (XEG, CNQ, SU, CVE, IMO) only when the WTI trend (CL=F) is up.
   - Banks vs curve: CA banks (ZEB) conditioned on the slope of the GoC curve from BoC Valet.
   - CAD regime: tilt toward TSX exporters when USDCAD is trending up (CAD weakening).
   - Gold miners (XGD, AEM, WPM) conditioned on the gold trend (GC=F) and real yields.
   - Interlisted check: track RY.TO vs RY×USDCAD and so on, as a **data-quality and research panel only, not a trading strategy** (retail can't arbitrage it after costs).
10. **Regime overlay (applies to all strategies):** SPY and XIU vs their 200DMA, VIX level and the VIX/VIX3M ratio, realized vol, and credit stress (HYG/IEF trend). The output is a regime label (RISK-ON / NEUTRAL / RISK-OFF) that scales exposure.
11. **Inverse-vol / risk-parity sleeve:** a benchmark-style baseline the active strategies have to beat.
12. **LightGBM cross-sectional ranker** (adapted from ML4T methodology): forecasts next-week returns from price-based features, trained walk-forward only, with strict purging and an embargo between train and test windows.

### 8.2 Variant generator (the engine's "own theories")
- **Signal primitives library (at least 40):** returns over n days, MA ratios, RSI(n), z-scores, realized vol, ATR, breakout flags, IBS, relative strength vs benchmark, sector-relative strength, volume surge, gap size, distance from 52-week high, commodity/FX/yield conditionals, regime label, calendar flags, days to event.
- **Grammar:** `ENTRY = primitive op threshold [AND|OR filter] ; EXIT = {opposite signal | time stop n bars | ATR stop k | trailing stop p%} ; UNIVERSE = {US ETFs | US stocks | CA ETFs | CA stocks | a sector} ; SIZING = {equal | inverse-vol}`
- **Search:** Optuna for the parameters of base strategies, plus a genetic search over the grammar (mutate thresholds, swap primitives, crossover, a diversity penalty so it doesn't converge on clones).
- **Auto-written hypothesis** for every variant, built from its rules plus the intuition of its family. Example: "Hold CA energy names when WTI's 50-day trend is positive and the regime is not RISK-OFF; exit on a 2×ATR stop. Rationale: TSX energy equities have high oil beta, so commodity trend should lead them."
- **Budget:** at most 300 new variants per night. **Count EVERY variant tried** (rejected ones included) toward the multiple-testing correction.

### 8.3 Validation (this decides what "reliable" means, so be strict)
- **No look-ahead:** the signal is computed on bar t; the fill happens at bar t+1 open (daily) or the next 15-min bar (intraday). Unit test this with a deliberately leaky strategy that must fail.
- **Walk-forward:** rolling windows (for example 3y train / 6m test for daily strategies), stepping through 2015 to now. Report **out-of-sample (OOS) stats only.** The OOS periods must include the 2020 crash and the 2022 bear market.
- **Purging and embargo** for anything that uses labels (the ML ranker).
- **Cost model:**
  - US: $0 commission, slippage = max(5 bps, half the measured spread), plus a market-impact term for orders above 1% of average 15-min volume.
  - CA: commission configurable (default $0, plus a scenario with $4.95/trade), slippage = max(8 bps, half the measured spread). Add extra slippage when quotes are delayed.
  - FX cost on transfers between sleeves.
  - Every strategy is also re-run at **2× costs**. Strategies that die at 2× costs get flagged FRAGILE.
- **Deflated Sharpe Ratio** (Bailey & López de Prado):
  - `DSR = Φ( (SR̂ − SR₀)·√(T−1) / √(1 − γ₃·SR̂ + ((γ₄ − 1)/4)·SR̂²) )`
  - `SR₀ = √V[SRₙ] · ( (1 − γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e)) )`, with γ ≈ 0.5772 (the Euler–Mascheroni constant), N = number of trials, V = the variance of Sharpe ratios across trials, and γ₃, γ₄ = skew and kurtosis of returns.
- **Probability of Backtest Overfitting** via CSCV (combinatorially symmetric cross-validation) with S=16 blocks.
- **Promotion rule** (all of these must hold, and every threshold lives in config):
  - OOS Sharpe > 1.0
  - DSR > 0.95
  - PBO < 0.3
  - Max drawdown < 15%
  - At least 40 OOS trades
  - Still profitable at 2× costs
  - Correlation < 0.7 with every strategy already live
- Store every backtest: params, metrics, equity curve, trade list, the rejection reason (if rejected), and the trial number.

### 8.4 Allocator
- At most **K = 6 live strategies** (configurable).
- Weights are inverse-vol, max 30% of book per strategy, then scaled by the regime overlay.
- **Shadow mode:** EVERY candidate (live or not) is simulated on live prices with zero capital, so the leaderboard shows what each would have done in reality.
- **Nightly review:**
  - Demote a live strategy if it breaches its drawdown limit, or if its live cumulative P&L z-score vs its backtest expectation is below −2.
  - Promote a shadow strategy if it passes 8.3 AND its live shadow performance isn't contradicting its backtest.
  - Log every promotion and demotion with the reason.
- Each strategy keeps a **virtual sub-ledger.** The engine nets them into single orders per symbol per broker.

## 9. EXECUTION, RISK AND RUN LIFECYCLE

### 9.1 Hard risk limits (enforced in code, every one unit tested)
- Long-only by default. `allow_short_us: false` (shadow mode can simulate shorts).
- **No leverage:** gross exposure ≤ 100% of each sleeve's equity.
- Max 15% of total equity in any single stock; max 25% in any single ETF.
- Max 30% in one sector across both countries.
- **Daily loss kill switch:** if consolidated equity is down 3% on the day, flatten everything intraday and halt until the next session.
- **Weekly kill switch:** −7% halts everything until I flip `TRADING_ENABLED` back on.
- Optional earnings blackout (on by default) for short-horizon single-stock strategies, using earnings dates from yfinance. Mid-December has some big US reporters, so check.
- **Stale data:** never trade a symbol whose price is older than the configured staleness limit.
- **Day trading:** the SEC approved FINRA's removal of the pattern-day-trader rule and its $25k minimum in April 2026. Still, read Alpaca's account object every run (the `pattern_day_trader` flag, `daytrade_count`, buying power), handle any 403/PDT-style rejection gracefully, and log it.

### 9.2 Orders
- **US (Alpaca):** use marketable limit orders (limit = last ± a buffer in bps), not raw market orders. Use `opg`/`cls` time-in-force for open/close strategies, respecting Alpaca's cutoff times (check them in the docs). Use whole shares unless fractional is clearly supported for that order type.
- **Client order IDs must be idempotent:** `{run_id}-{strategy}-{symbol}-{side}`. A rerun must never double-order.
- **TSX sim broker:** same interface as the Alpaca broker. Fill rules:
  - A limit fills only if the next observed price crosses it.
  - Market-style orders fill at the next observed price ± slippage.
  - Open/close orders fill at the official open/close.
  - Partial fills aren't modeled (whole fills only).
  - Every fill records the source quote and its timestamp.
- **Reconciliation** at the start of every run: Alpaca positions vs the ledger. Alpaca is the source of truth for the US sleeve. Any mismatch gets logged and corrected, and repeated mismatches raise an alert.

### 9.3 Scheduling (GitHub Actions)
- **GitHub Actions cron is in UTC, only runs on the default branch, and can be delayed by several minutes or more at busy times.** Avoid :00 and :30. Design every strategy to tolerate a lag of up to 15 minutes: decide on the last COMPLETED bar, never on a "current" bar.
- `trade.yml`:
  - Cron `7,22,37,52 13-21 * * 1-5` (covers both EST and EDT).
  - The job checks the NYSE and TSX calendars plus Alpaca `/v2/clock`, and exits within seconds when both markets are closed.
  - Runs on `ubuntu-slim` if available, otherwise `ubuntu-latest`. Timeout 10 min.
- `research.yml`: daily at 22:13 UTC Mon–Fri plus Saturday 15:13 UTC (weekly deep run). Runs on ubuntu-latest, timeout 120 min.
- `kill.yml`: manual only. Flattens all positions in both sleeves and sets `TRADING_ENABLED=false`.
- `ci.yml`: runs tests and lint on every push.
- Every workflow: `workflow_dispatch`, a `concurrency` group with cancel-in-progress false, cached pip and data, and a step that logs runtime minutes to the DB.
- **Minutes budget:** a private repo on GitHub Free gets about 2,000 Actions minutes a month. Target under 1,500. Show projected monthly usage on the dashboard, and auto-reduce research depth if it's on pace to go over.

### 9.4 Trade-run lifecycle (`jobs/trade_run.py`)
1. Load config. Create a `runs` row (run_id, type, started_at, git sha).
2. Check `TRADING_ENABLED`, the kill-switch state, and which markets are open.
3. Reconcile the ledger with Alpaca.
4. Fetch the latest bars and quotes, and check freshness.
5. Compute the regime label.
6. Compute signals for **all live and shadow strategies.**
7. Have the allocator produce target weights for live strategies.
8. Run risk checks; clip or block and log every intervention.
9. Diff targets vs current positions to get the orders.
10. Submit US orders to Alpaca and CA orders to the sim. Poll US fills for up to 60 seconds.
11. Update the sub-ledgers, positions, equity curve (consolidated plus per-strategy plus per-sleeve), and risk metrics.
12. Write a `trade_explanations` row for every order: strategy, hypothesis, signal values at decision time, regime, target vs actual weight, expected holding period.
13. Write a market snapshot and a heartbeat. Close the run row with its status.

### 9.5 Research-run lifecycle (`jobs/research_run.py`)
1. Refresh data.
2. Update spreads and liquidity estimates.
3. Run the variant generator.
4. Backtest and validate.
5. Update the shadow results.
6. Run the allocator's nightly review: promote or demote.
7. Generate the daily report.
8. On the final day, generate the verdict report (section 12).

## 10. DATABASE (Supabase Postgres, migrations in `/supabase/migrations`)

Use timestamptz everywhere, numeric for money, and indexes on (symbol, ts), (strategy_id, ts), (run_id). RLS enabled with no anon access; the dashboard reads only through server routes using the service key.

Tables (add columns as needed, but keep these):
- `settings` (key, value jsonb): TRADING_ENABLED, kill states, test start date, sleeve targets
- `runs` (run_id, type, started_at, finished_at, status, git_sha, minutes_used, error)
- `events_log` (ts, run_id, level, category, message, payload jsonb)
- `heartbeats` (ts, component)
- `instruments` (symbol, name, exchange, currency, sector, asset_type, interlisted_pair, active)
- `market_snapshots` (ts, symbol, last, change_pct, volume, source, quote_ts, delayed bool)
- `macro_series` (series_id, date, value, source)
- `regime` (ts, label, components jsonb)
- `strategies` (strategy_id, family, name, params jsonb, hypothesis, origin [base|optuna|genetic], parent_id, created_at)
- `backtests` (backtest_id, strategy_id, trial_no, period, metrics jsonb, oos_sharpe, dsr, pbo, max_dd, trades, fragile bool, passed bool, rejection_reason)
- `backtest_equity` / `backtest_trades`
- `strategy_status` (strategy_id, status [candidate|shadow|live|demoted], since, reason)
- `signals` (ts, run_id, strategy_id, symbol, value, target_weight)
- `orders` (client_order_id, run_id, broker [alpaca|tsx_sim], symbol, side, qty, type, limit_price, tif, status, submitted_at)
- `fills` (client_order_id, ts, qty, price, fees, slippage_bps, quote_ts)
- `trade_explanations` (client_order_id, strategy_id, hypothesis, signal_snapshot jsonb, regime, rationale_text)
- `positions` (ts, sleeve, symbol, qty, avg_cost, last, market_value, unrealized_pnl, strategy_id)
- `equity_curve` (ts, scope [total|us|ca|strategy:<id>], equity_usd, equity_cad, cash, exposure)
- `sleeve_transfers` (ts, usd, fx_rate, fx_cost, cad)
- `risk_metrics` (ts, var_95, cvar_95, vol_ann, beta_spy, beta_xiu, max_dd, gross_exposure, sector_exposure jsonb, limit_utilization jsonb)
- `daily_reports` / `final_report` (date, markdown, metrics jsonb)
- `actions_usage` (month, minutes_used, projected)

## 11. DASHBOARD: BLOOMBERG TERMINAL LOOK (`/web`)

### 11.1 Stack
- Latest stable Next.js (App Router), TypeScript, Tailwind.
- Charts with TradingView `lightweight-charts`. Data loading with SWR.
- Server route handlers query Supabase with the service key. **No Supabase keys in the browser.**
- Auto-refresh every 30s during market hours and every 5 min otherwise.
- **Auth:** middleware-enforced password gate (`DASHBOARD_PASSWORD`) with an httpOnly signed cookie. Every route is protected, including the API routes.
- Must work on my phone: below 768px, collapse to a single-column stack of panels, keep the command bar, and make tables scroll horizontally.

### 11.2 Visual spec
Match the Bloomberg Terminal aesthetic as closely as possible, but **brand it "MODIV QUANT TERMINAL"** and use no Bloomberg logos, wordmarks or trademarks anywhere.
- **Colors:**
  - Background `#000000`, panel background `#0A0A0A`, borders `#2A2A2A`
  - Primary text amber `#FF9F1C`, data text `#E8E8E8`, muted `#8A8A8A`
  - Up `#00D26A`, down `#FF3B30`, panel header bar `#0B2E6B` with white text
  - Function-key tabs: yellow `#FFD400` background with black text
  - Alert `#FF3B30` blinking at most once per second (respect prefers-reduced-motion)
- **Type:** monospace only (IBM Plex Mono or JetBrains Mono via next/font). 11–12px base, tabular numbers, uppercase labels.
- **Layout:** dense, multi-panel grid with 1px borders. No rounded corners, shadows, gradients, or emoji.
- **Top bar:** brand, a scrolling ticker tape (indices, futures, USDCAD, VIX, 10Y), and NYSE/TSX market status badges (OPEN / CLOSED / EARLY CLOSE).
- **Command line** under the top bar. Type a code and press Enter (rendered as `<GO>`). It autocompletes and keeps a history (up arrow). Also a clickable F-key row (F1 HELP, F2 MAIN, F3 MKT, F4 PORT, F5 TRD, F6 STRAT, F7 BT, F8 RISK, F9 LOG, F10 RPT).
- **Bottom status bar:**
  - Engine status (green when the heartbeat is under 20 min old during market hours)
  - Last run / next scheduled run
  - Alpaca connection
  - Today's error count
  - TRADING ENABLED/HALTED
  - Actions minutes used this month
  - ET and UTC clocks

### 11.3 Panels (function codes)
- **MAIN `<GO>` (launchpad):**
  - A big "DAY X OF 5" counter
  - Consolidated equity curve vs a blended benchmark (70% SPY / 30% XIU, in USD), plus SPY and XIU lines
  - P&L today / week / total, in $ and %
  - Sleeve split US vs CA
  - Current regime
  - Live strategies with today's P&L
  - Alerts
  - Last 10 trades with one-line reasons
- **MKT `<GO>` (market monitor):**
  - US and Canada index tables
  - Sector heatmaps for US and TSX
  - Futures, VIX term structure, US and GoC yield curves (charts)
  - FX (USDCAD prominent), commodities (oil and gold prominent, since they drive the TSX)
  - Macro prints from FRED/BoC
  - Upcoming events from events.yaml
  - "DELAYED" labels where applicable
- **`<TICKER> US <GO>` / `<TICKER> CN <GO>` (security page):**
  - Candlestick chart (1D/15m) with MA, Bollinger, and RSI overlays
  - Every strategy's current signal on this name
  - Our position and trades in it
  - Interlisted comparison where relevant
- **PORT `<GO>`:**
  - Positions blotter: symbol, sleeve, qty, avg cost, last, $ and % P&L, weight, owning strategy, days held
  - Exposure by sleeve, sector, and asset type
  - Cash and reserved USD
  - FX transfers
- **TRD `<GO>`:**
  - Every order and fill: time, broker, strategy, side, qty, intended vs fill price, slippage in bps, status
  - Expand a row to see the full explanation (hypothesis, signal snapshot, regime, rationale)
  - Filter by strategy, symbol, or sleeve
- **STRAT `<GO>`:**
  - Leaderboard of live + shadow strategies: status, family, OOS Sharpe, DSR, PBO, live Sharpe, live P&L, backtest-vs-live z-score, FRAGILE flag
  - Detail view: rules, params, hypothesis, lineage (parent → child for generated variants), backtest equity curve with the live curve overlaid
- **BT `<GO>` (backtest lab):**
  - Every variant tested (searchable, sortable), with pass/fail and rejection reason
  - Walk-forward OOS segments charted
  - A trials counter ("N strategies tested") with an explanation of why that matters for the DSR
  - The survivorship-bias disclaimer
- **RISK `<GO>`:**
  - Drawdown chart, VaR/CVaR (historical and parametric), annualized vol, beta to SPY and XIU
  - Correlation matrix of live strategies
  - Limit utilization bars
  - Kill-switch state
  - Day-trade count from Alpaca
- **LOG `<GO>`:** run history (duration, status, minutes) and the event log with level filters.
- **RPT `<GO>`:** daily reports plus the final verdict, rendered from markdown, with a PDF export.
- **CFG `<GO>`:** read-only config, limits, universe, and events.
- **HELP `<GO>`:**
  - The methodology explained plainly, written so I can use it in an interview: what walk-forward is, why the DSR matters, how the variant generator works, how costs are modeled, the known limitations
  - A command list

## 12. VERDICT REPORT (generated after Day 5, shown on RPT)

1. **Performance:**
   - $ and % return for total, US sleeve, and CA sleeve
   - Comparison vs SPY, XIU, the blended benchmark, and a 60/40 (SPY/IEF) over the same window
   - Max drawdown, win rate, average win and loss, profit factor, turnover, and total costs (commissions, slippage, FX)
2. **Per-strategy breakdown:** live P&L, what it contributed, and the backtest-vs-live gap.
3. **Statistical honesty:**
   - Annualized Sharpe from 5 days, clearly labeled "NOT MEANINGFUL"
   - A bootstrap 95% confidence interval for the week's return
   - An estimate of how many weeks of live data it would take to tell the observed edge apart from zero at 95% confidence
   - The DSR and PBO of the live set
   - A plain statement of whether this week proves anything (it won't, so say so and give the reasons)
4. **Robustness:** results at 2× costs, sensitivity to the FX cost assumption, and the effect of quote delay on the CA sleeve.
5. **Real-world readiness score (0–100)** with a checklist. Research each item and cite current sources in the report:
   - **US sleeve:** Alpaca live doesn't currently accept Canadian residents. For a Canadian, the path would be a CIRO-registered broker with an API. Interactive Brokers Canada allows API trading of **US** listings.
   - **CA sleeve:** this is a serious blocker. IBKR Canada says CIRO rules stop it from letting Canadian residents send orders for **Canadian-exchange** products through their own API or automated systems. Questrade's API allows order placement only for approved partner developers; personal apps get account and market data. So fully automated TSX trading is likely **not implementable** for a retail Canadian. Score that honestly. Propose alternatives: trade the interlisted names on US exchanges via API, or run "signal-only" mode where the engine produces orders and I place them by hand.
   - **Capacity and liquidity** at $10k vs $100k vs $1M.
   - **Taxes (general information, not advice):** frequent trading in a TFSA can be treated by the CRA as carrying on a business. Recommend talking to a professional.
   - **Operational risk:** scheduler lag, data delays, broker outages.
   - **What has to be true** before risking real money: minimum live sample size, a pre-registered live test, max drawdown tolerance.
6. **Lessons learned:** template-generated bullet points from the data: which families worked, which died to costs, and which regime the week was in.

## 13. TIMELINE (today is Thu Dec 10, 2026)

- **Thu Dec 10 – Fri Dec 11:** build, test, deploy the dashboard with seeded data.
- **Sat Dec 12 – Sun Dec 13:** Day 0 deep research run; the first live and shadow set gets chosen.
- **Mon Dec 14 – Fri Dec 18:** live paper trading, 5 sessions on both NYSE and TSX. Note that **Fri Dec 18 is the third Friday of December** (quarterly options and futures expiry, plus index rebalance effects around the close). Flag it in events.yaml after checking it, and watch the risk limits that day.
- **Sat Dec 19:** verdict report.
- If the build slips, don't start in the Dec 21–Jan 1 holiday window without telling me: thin liquidity, early closes (Dec 24) and closures (Dec 25, plus Boxing Day on the TSX) would distort the test. Put the start date in `settings`, not in code.

## 14. QUALITY BAR AND DEFINITION OF DONE

- **Tests (pytest):**
  - No look-ahead (with the leaky-strategy canary)
  - Cost model, sizing, every risk limit, kill switches
  - Idempotent order IDs
  - The paper-URL guard
  - Reserved-USD enforcement
  - TSX sim fill rules
  - FX ledger math
  - Calendar handling (TSX and NYSE holidays that differ)
  - DSR against a known worked example
  - CI must pass before any deploy.
- **`make dev`:** runs one dry-run trade cycle (no orders submitted) against real data, and starts the dashboard locally on seeded fake data.
- **`make trade-dry` / `make research`:** local equivalents of the workflows.
- **Logging:** structured JSON logs to stdout and `events_log`. No secrets in logs.
- **README:** an architecture diagram, the setup checklist, how to pause (`TRADING_ENABLED`), how to kill (`kill.yml`), how to read each panel, and known limitations.
- **Commits:** small, logical commits with clear messages. Push often.

**Done means:**
1. The dashboard is live on Vercel behind the password, and every panel renders real data.
2. The Day 0 research has run, with live and shadow strategies chosen and the reasons visible in STRAT.
3. At least one successful scheduled trade run is logged, with orders/fills (or a logged "no trade" decision with reasons).
4. Tests are green in CI.
5. You send me: the dashboard URL, which strategies went live and why (2 lines each), the current Actions-minutes projection, and anything I need to do.

## 15. WORK ORDER (do these in order; check in with me at each ✋)

1. Repo, scaffolding, SPEC.md, CLAUDE.md, the setup checklist. ✋ Wait for my keys.
2. Study the reference repos and write `research/NOTES.md`, including the library choices.
3. Data layer, calendars, caching, plus tests.
4. Backtest engines, cost models, validation (walk-forward, DSR, PBO, bootstrap), plus tests.
5. Strategy library, signal primitives, variant generator.
6. Ledger, sleeves, FX, both brokers, risk, allocator, plus tests.
7. Supabase migrations and GitHub Actions workflows.
8. Dashboard, all panels, the auth gate, and mobile layout.
9. Deploy. Run Day 0 research. Trigger the first trade run manually and verify it end to end. ✋ Send me the summary.

## 16. RULES FOR YOU (CLAUDE CODE)

- Never place real-money orders, never add a live-trading path, and never print or commit secrets.
- Don't invent API behavior. When unsure about Alpaca, yfinance, BoC Valet, FRED, GitHub Actions, Vercel, or Supabase limits, check their current docs, and note what you checked in NOTES.md.
- If a requirement here turns out to be impossible or wrong (an API limit, a dead ticker, a broken library), make the closest reasonable choice, log it in `DECISIONS.md` with the reason, and tell me in the next milestone summary.
- Prefer simple and correct over clever. Every number on the dashboard must trace back to a DB row and a formula in the code.
