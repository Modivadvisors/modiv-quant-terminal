# research/NOTES.md

What was studied, what was used, what was skipped and why. The clones live in `research/`
(gitignored); only this file is committed.

## 1. stefan-jansen/machine-learning-for-trading (MIT code; book prose is copyrighted)

The repo is now the **3rd edition** layout (27 chapters + 9 case studies), not the 2nd-edition
chapter numbers the spec mentions. The 2nd edition lives on the `second-edition` branch. I did a
shallow sparse checkout of the relevant chapters only (~150 MB) and **did not** run the data download.

| ML4T location | What I took | How it shows up here |
|---|---|---|
| `16_strategy_simulation/12_dsr_validation.py` | DSR math: expected max Sharpe from `(1-γ)Φ⁻¹(1-1/N) + γΦ⁻¹(1-1/(Ne))`, computed in **native (per-period) Sharpe units**, with non-excess kurtosis (normal = 3) in the variance term | `quant/validation/dsr.py` works per-period and annualizes only for display. Attribution comment included |
| `07_defining_the_learning_task/07_multiple_testing.py`, `06_strategy_definition/02_cv_foundations.py` | Label buffer (purge) vs feature buffer (embargo); in pure walk-forward the embargo is zero, but purging still matters when labels span the boundary | `quant/validation/walkforward.py` purges the label horizon (5 days for the weekly ranker) and adds a configurable embargo |
| `case_studies/etfs/03_financial_features.py` | Feature families: momentum/vol and their differences, oscillators and trend ratios, drawdown and distance from extremes, cross-asset/macro state, a "tradability gate" | The signal-primitive families in `quant/features/primitives.py`; the tradability gate = price > $5 + freshness + liquidity |
| `18_transaction_costs/01_cost_taxonomy.py`, `11_cost_cliff.py` | Cost = commission + half-spread + square-root impact `η·σ·√participation`; the "cost cliff" idea that intraday edges die first | `quant/backtest/costs.py` (impact applies only above the 1%-of-15-min-volume threshold the spec sets); FRAGILE = dies at 2× costs |
| `25_live_trading/10_safety_risk_demo.py`, `07_order_state_machine.py`, `02_etfs_deployment_loop.py` | Kill switch, position limits, shadow mode with a virtual portfolio, explicit order states, "four buckets not one status" when submitting | `quant/risk/`, shadow sub-ledgers, and order status tracking (new / accepted / filled / rejected / canceled) |
| `16_strategy_simulation` (vectorbt notebooks) | The idea of cross-checking a vectorized backtest against an event-driven one | A vectorized engine for search + an event-driven simulator (whole shares, cash) used for cross-checks and shadow mode |

Skipped: the deep-learning, RL, text/RAG, crypto and options chapters (out of scope or not
explainable enough for a one-week test), and the `ml4t-*` companion libraries (an extra dependency
surface; the few formulas we need are short and are re-implemented with tests).

## 2. wilsonfreitas/awesome-quant (library menu)

Each candidate was installed on Python 3.11 with `uv` (whole set in ~3 s), on 2026-12-10.

| Need | Pick | Version | Why |
|---|---|---|---|
| Arrays / frames / stats | numpy, pandas, scipy | 2.4.6 / 3.1.2 / 1.17.1 | Standard. pandas 3 (copy-on-write) is assumed in the code |
| Cointegration, OLS | statsmodels | 0.15.0 | Engle–Granger `coint`, ADF |
| Daily + intraday history, TSX quotes, market monitor | yfinance | 1.8.0 | Free, covers `.TO`, futures, indices, FX. Verified from this session: SPY daily back to 2010, RY.TO 15-min bars |
| Calendars | exchange_calendars | 4.13.4 | Direct XNYS/XTSE calendars (pandas_market_calendars wraps the same data). Verified: XTSE closed 2026-12-28 (Boxing Day observed) while XNYS is open; both close early 2026-12-24 |
| Parameter search | optuna | 5.1.0 | TPE sampler for base-strategy params; trials are counted toward the DSR |
| ML ranker | lightgbm | 4.7.0 | Fast on a CPU runner |
| Parquet cache | pyarrow | 26.0.1 | |
| HTTP (Alpaca, FRED, BoC, Supabase PostgREST) | requests | 2.34.2 | Thin, testable clients instead of three SDKs |
| Tests / lint | pytest, ruff | 9.2.0 / 0.17.6 | |

Considered and **not** used:
- **vectorbt**: powerful, but it pulls in numba (slow cold install on a runner) and hides the fill
  timing. The spec wants every number traceable to a formula, so the vectorized engine is our own (~200 lines).
- **pandas-ta / ta**: indicators like RSI, ATR and Bollinger are a few lines each; owning them keeps the
  t vs t+1 alignment explicit and tested.
- **quantstats / empyrical-reloaded**: metrics are re-implemented in `quant/validation/metrics.py`
  with unit tests, so the dashboard numbers match the code exactly.
- **Riskfolio-Lib / PyPortfolioOpt**: the allocator is inverse-vol with caps, which needs no optimizer.
- **alpaca-py SDK**: the REST endpoints we need are few; a small `requests` client is easier to test.
- **supabase-py**: pulls in realtime/storage/auth clients we don't need; we call PostgREST directly.

## 3. Fincept-Corporation/FinceptTerminal (AGPL-3.0: reference only, no code copied)

Looked only at the README and its feature list: Dashboard, Markets, Portfolio, Economics,
Backtesting, Algo Trading, Screener, analytics (VaR, Sharpe, portfolio optimization, factor
discovery). Ideas taken: a launchpad landing page, a separate economics/macro panel, risk analytics
grouped on one screen. **No source files were opened for copying, and none of its name or branding is used.**

## 4. API facts checked (don't invent API behavior)

Checked live from this session on 2026-12-10 with the paper keys:
- Paper account: `status=ACTIVE`, equity and cash **$100,000**, `multiplier=2` (margin buying power
  $200k). **The engine caps gross exposure at 100% of sleeve equity itself**; it never relies on
  `buying_power`. `pattern_day_trader` and `daytrade_count` came back `null` on a fresh account, so the code
  treats missing fields as "unknown" and logs them.
- `GET /v2/clock` works; Alpaca reports next open/close in ET with offset.
- Market data on the free plan: **historical SIP bars are available** (daily back to at least 2016, and
  15-min) as long as the end is more than 15 minutes ago. Live/latest quotes use `feed=iex`. IEX historical
  15-min bars for 2016 return empty, so deep intraday history must use `feed=sip`.
- FRED `series/observations` works with the key (DGS10 latest 2026-12-08). BoC Valet
  `observations/FXUSDCAD/json` works without a key.
- yfinance: `CAD=X`, `.TO` tickers, `^VIX3M` all return data. Plain curl to Yahoo gets 429s;
  yfinance's own session (cookie + crumb) is fine.
- GitHub Actions: cron is UTC, default branch only, may be delayed (SPEC §9.3); the job decides
  on the last *completed* bar.

## 5. Alpaca order rules (from the docs)

`docs.alpaca.markets` is not on this session's network allowlist, so these come from a web search
restricted to alpaca.markets domains (2026-12-10):
- **`opg`** (market/limit on open): orders submitted **after 9:28 ET** and before 19:00 ET are **rejected**.
  After 19:00 ET they queue for the next day's opening auction.
  → The engine submits `opg` orders before 09:25 ET (a 3-min safety margin). Otherwise it falls back to a
  marketable-limit DAY order after the open and logs `OPG_CUTOFF_MISSED`.
  Source: https://docs.alpaca.markets/us/docs/orders-at-alpaca, https://docs.alpaca.markets/us/reference/postorder
- **`cls`** (market/limit on close): orders submitted **after 15:50 ET** and before 19:00 ET are **rejected**.
  → The engine submits `cls` orders before 15:45 ET. The 15:37 ET cron slot (20:37 UTC in EST) is the
  intended one, so a run delayed past 15:45 skips the overnight entry for that day and logs why.
- `opg`/`cls` aren't supported for extended-hours orders. We never trade extended hours.
- Fractional/notional: limit orders allowed, TIF DAY/GTC only, not in the pre-open window.
  → **Whole shares only** (per spec), which also makes `opg`/`cls` straightforward.
  Source: https://docs.alpaca.markets/us/docs/fractional-trading

## Supabase (checked 2026-12-10, Supabase docs via the Supabase connector)
- REST is PostgREST at `/rest/v1/{table}`. Filters are `col=eq.value` / `is.null` / `gte.`; upserts are a POST with
  `Prefer: resolution=merge-duplicates` and `?on_conflict=col1,col2`; `Prefer: return=minimal` skips the echo.
- API keys: every request carries `apikey`. supabase-js copies the API key into `Authorization: Bearer`
  when there is no user session, and the gateway substitutes the right role for `/rest/v1/*`, for
  both new `sb_secret_…` keys and legacy service-role JWTs. The engine does the same.
- The service-role (secret) key bypasses RLS. With RLS enabled and no policies, `anon` and `authenticated`
  get nothing; privileges were revoked as well, as defence in depth.
- Bulk inserts: PostgREST requires every object in one request to have the same keys, so the client
  groups rows by key set.

## GitHub Actions (2026-12-10)
- docs.github.com is not reachable from the build environment, so these points were not re-checked
  against the current docs: cron is UTC, runs only on the default branch, can be delayed or dropped at
  busy times; `concurrency` groups are repository-wide; jobs are billed per job, rounded up to the
  minute; `actions/cache` keys are immutable, so the data cache is saved under a per-run key and
  restored by prefix. `ubuntu-latest` is used (D-022).
- Checked later the same day against the docs source (github/docs repo, commit of 2026-12-10;
  `content/billing/concepts/product-billing/github-actions.md`, `content/actions/reference/limits.md`,
  `.../events-that-trigger-workflows.md`):
  - "The use of standard GitHub-hosted runners is free: In public repositories". On private repos,
    the included usage is now a dollar amount ($0.006/min on standard Linux) rather than a fixed
    number of minutes.
  - Free plan: 20 concurrent jobs on standard runners. A GitHub-hosted job runs for at most 6 hours.
  - "In a public repository, scheduled workflows are automatically disabled when no repository
    activity has occurred in 60 days." The engine writes to Supabase, not to git, so someone has to
    commit at least every 60 days, or re-enable the workflows (D-033).

## Dashboard live quotes (checked 2026-12-10 with live calls)
- Alpaca market data `GET https://data.alpaca.markets/v2/stocks/snapshots?symbols=A,B&feed=iex`
  (key headers `APCA-API-KEY-ID` / `APCA-API-SECRET-KEY`) returns, per symbol, `latestTrade{p,t}`,
  `latestQuote`, `minuteBar`, `dailyBar` and `prevDailyBar{c}`. Free plan = IEX feed, real time.
- Yahoo `GET https://query1.finance.yahoo.com/v8/finance/spark?symbols=...&range=1d&interval=1m`
  (≤ 20 symbols per call) returns `close[]`, `timestamp[]`, `previousClose` and `chartPreviousClose`.
  This endpoint is unofficial and may rate-limit cloud IPs, so the dashboard falls back to the engine
  snapshot. Observed delays: CME futures ~10 min, CBOE indices (^VIX, ^TNX, ^RUT) ~15 min; TSX `.TO`
  near real time.

## Workflow dispatcher (checked 2026-12-11)
- Supabase docs (connector): `net.http_post(url, body jsonb, params jsonb, headers jsonb,
  timeout_milliseconds int default 2000) returns bigint`. It is async: the request goes out after commit,
  and responses are kept 6 h in `net._http_response`. pg_net supports only POST with a JSON body, which is
  enough here. `pg_cron` `cron.schedule(name, cron, sql)` runs in UTC, and the same name replaces the job.
  The "Scheduling Edge Functions" guide recommends Vault (`vault.create_secret(secret, name)`, read
  through `vault.decrypted_secrets`) for the bearer token.
- GitHub docs source (github/docs, `src/github-apps/data/fpt-2022-11-28/fine-grained-pat-permissions.json`):
  `POST /repos/{owner}/{repo}/actions/workflows/{workflow_id}/dispatches` needs the fine-grained PAT
  permission **actions: write**. Body: `ref` plus optional `inputs`. Headers: `Accept:
  application/vnd.github+json` and `X-GitHub-Api-Version: 2022-11-28`. The status code isn't in that file. `gh api` dispatches return an empty body, so the dispatcher treats any 2xx as accepted.
- GitHub PAT docs (`managing-your-personal-access-tokens.md`): fine-grained tokens can be non-expiring
  ("Infinite lifetimes are allowed"). The creation form can be pre-filled with
  `/settings/personal-access-tokens/new?name=…&description=…&expires_in=none&actions=write`.
  Repository selection is not a URL parameter, so the repo is picked by hand.
- Observed: GitHub `schedule:` fired 1 of ~45 slots in 18 h after re-enabling (D-037).

## Report email: Gmail SMTP (checked 2026-12-11)
- Google's Workspace help page "Send email from a printer, scanner, or app"
  (https://support.google.com/a/answer/176600) lists the SMTP server as `smtp.gmail.com`, port 465 for
  SSL (587 for TLS), with sign-in by the full email address and an app password. support.google.com
  could not be fetched from the build session (host not allowed), so this was read from Google's own
  search result summary. Confirm on first send.
- App passwords need 2-Step Verification on the account (g.co/2sv) and are created at
  myaccount.google.com/apppasswords. Python's `smtplib.SMTP_SSL` + `ssl.create_default_context()` is
  used (standard library).

## Auction orders on the paper account (checked 2026-12-15, web search + our own orders)
- Our five `opg` market orders sent at 09:08 ET on Dec 14 were accepted and then **expired unfilled at
  09:33** (GET /v2/orders:by_client_order_id). Alpaca forum threads say paper `opg`/`cls` orders are not
  run through a real auction and may expire or be cancelled:
  https://forum.alpaca.markets/t/opg-moo-orders-being-canelled/4441,
  https://forum.alpaca.markets/t/opg-orders-being-canceled-with-no-context/7992,
  https://www.quantconnect.com/forum/discussion/9463/paper-trading-alpaca-market-order-opg-not-executing/.
  No official doc found that states the paper behaviour. → `alpaca.auction_orders: false` (D-047).

## Short selling at Alpaca (checked 2026-12-11, web search; docs.alpaca.markets is blocked from the
build container, so these are from search summaries of Alpaca's docs, support pages and forum)
- Margin and short selling need ≥ $2,000 equity; Reg T initial margin 50%; short maintenance margin is
  the greater of $5.00/share or 30% for stocks at $5 or more (greater of $2.50/share or 100% below $5).
  docs.alpaca.markets/us/docs/margin-and-short-selling
- Alpaca opens shorts only in easy-to-borrow (ETB) names. The asset object (GET /v2/assets/{symbol})
  has booleans `tradable`, `shortable`, `easy_to_borrow`, `marginable`, `fractionable`. Our check needs
  all of tradable, shortable and easy_to_borrow.
- ETB shorts carry $0 locate and borrow fees; paper trading doesn't simulate borrow fees ("coming soon")
  or dividends. docs.alpaca.markets/us/docs/paper-trading, alpaca.markets/support/short-selling-fees
- A sell with no position is read as a short sale; non-shortable names are rejected ("asset cannot be
  sold short"). Fractional orders can't open or add to a short.
- Alpaca won't hold a long and a short in the same symbol; a sell that would cross zero, or one blocked
  by shares reserved for other open orders, can be rejected. So the engine closes first and opens the
  other side in the next run. alpaca.markets/learn/how-to-fix-common-trading-api-errors-at-alpaca
- Not verified: whether market-on-open/close (`opg`/`cls`) orders may open a short. The engine never
  sends them for short sales.

## Alpaca-tradable Canada (checked 2026-12-12, live `GET /v2/assets/{symbol}` on the paper API)
- TSX symbols are not on Alpaca: `RY.TO`, `XIU.TO` and `XIU` return 404 ("asset not found"). So the
  TSX sleeve can't be placed on Alpaca at all; D-045 retires it.
- Tradable, shortable and easy to borrow (exchange in brackets): RY, TD, BMO, BNS, CM, MFC, SLF, BN, BAM,
  ENB, TRP, CNQ, SU, CVE, CCJ, CNI, CP, WCN, GIB, NTR, AEM, WPM, FNV, B (Barrick), TECK, BCE, TU, RCI, FTS,
  EMA, QSR, MGA (NYSE); SHOP, TRI, OTEX (Nasdaq); IMO (NYSE American); EWC, FLCA (NYSE Arca), BBCA (Cboe BZX).
- Not usable: NA on Alpaca is Nano Labs, not National Bank; CSU is Capital Senior Living, not
  Constellation; ATD isn't listed. These stay out.
- A Canadian company's NYSE line is priced in USD: roughly the TSX price ÷ USDCAD, so a USD holder
  carries the CAD move.

## Verdict sources: real-world readiness (checked 2026-12-10, web search)

These back §5 of the final verdict (`engine/quant/reports/final.py`, `SOURCES`). They describe the
situation as found on this date. Re-check before acting on any of them.

- **Alpaca live trading for Canadians:** an Alpaca staff reply on the community forum says Alpaca
  doesn't accept accounts from Canada, because doing so needs Canadian registration.
  <https://forum.alpaca.markets/t/live-trading-availability-for-canadian-residents/7027>.
  Live trading outside the US is an invite-only beta
  (<https://alpaca.markets/blog/non-us-live-trading-beta>). Paper accounts are open to anyone.
- **Interactive Brokers Canada:** the TWS API docs page "Canadian Residents Restricted From
  Programmatically Trading Canadian Products" cites CIRO/IIROC DMR 3200 A.1.(b)(i). API orders on
  Canadian marketplaces are blocked for Canadian residents. US-listed products are not covered by
  that restriction.
- **Questrade API:** the getting-started docs say order execution is available to partner
  developers only. Personal apps get account and market data.
- **TFSA:** frequent trading inside a TFSA can be treated as carrying on a business, which makes the
  gains taxable (Canadian Western Trust v. The King, Tax Court of Canada; EY TaxMatters, July 2023).
  The report states this as general information and points to a tax professional.

## QuanterLab: outside check of simple rules (checked 2026-12-22, connector on Kai's account)

- **What it is:** a hosted backtester (daily bars, fills at the day's close, rounded figures, no orders). It ran only from a
  new session; reports open to anyone with the link, so no original idea is sent to it.
- **Limits found:** asked for a fixed rule over 10 years, it tuned the rule on earlier data and tested the last 1 or 3 years.
  Its Donchian channel stops at 100 days and a condition can't scale a column, so the 52-week-high rule can't be run.
  It doesn't state its costs.
- **Cross-check:** its chosen settings, rerun on our adjusted prices over about the same dates (close fills, 10 bps a side):

  | Rule | Test | QuanterLab return / Sharpe / worst drop / trades | Ours |
  |---|---|---|---|
  | SPY RSI(2) <7, >62 | 1 y | +8% / 0.9 / −7% / 10 | +9.7% / 1.1 / −6.1% / 10 |
  | SPY RSI(3) <7.75, >70 | 1 y | +6% / 0.8 / −4% / 2 | +6.5% / 0.9 / −3.7% / 2 |
  | SPY SMA 211 in, 112 out | 1 y | −2% / −0.1 / −9% / 15 | −3.2% / −0.2 / −10.3% / 18 |
  | GLD SMA 101 in, 123 out | 1 y | −13% / −0.5 / −28% / 10 | −11.2% / −0.4 / −27.5% / 9 |
  | SPY RSI(2) <8, >71 | 3 y | +33% / 1.0 / −8% / 31 | +35.5% / 1.1 / −8.2% / 30 |
  | SPY RSI(2) <8, >77 | 3 y | +22% / 0.6 / −16% / 29 | +25.8% / 0.7 / −15.8% / 29 |

  Holding SPY: +7% and +54% there, +7.6% and +59.5% here. Leaving out dividends would explain that gap; not confirmed.
  Two runs are left out: one had an extra sell condition (+27% there, +46% for the plain rule here), and one RSI(4) run
  whose settings could not be reproduced (37 trades there, 4 here). This checks price data and return arithmetic in a
  standalone script, not the engine's own backtester.
- **Pairs scan** (S&P 500, 3 years, default filters): 3 of 126,253 pairs passed: KEY/RF, RF/TFC, KEY/PNC. None of these
  banks is in `universe.yaml`. GS/MS, which we already test, failed only at the spread Hurst filter (0.47 against 0.45).
  Passing a scan of that many pairs is not evidence of a profit; nothing was added.
- No result here counts toward a promotion gate or a board vote.
