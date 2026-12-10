# MODIV QUANT TERMINAL

A systematic **paper-trading** research engine for US and Canadian (TSX) equities, with a
terminal-style dashboard. It starts with $100,000 USD of paper capital, runs a Day 0 research pass
(backtests plus engine-generated strategy variants under strict validation), paper-trades the
survivors for one week, then produces a statistically honest verdict.

> **Paper only.** There is no live-money code path. The engine refuses to start unless it is
> pointed at Alpaca's paper endpoint.

The full spec is in [`SPEC.md`](SPEC.md). The condensed rules are in [`CLAUDE.md`](CLAUDE.md).
Deviations are logged in [`DECISIONS.md`](DECISIONS.md).

## Architecture

```
GitHub Actions (trade every ~15 min / research nightly)
        │ runs the Python engine (/engine)
        ├── Alpaca PAPER API ........ US stocks + ETFs (real paper fills)
        ├── Internal TSX simulator .. Canadian stocks + ETFs (simulated fills)
        └── Data: Alpaca (IEX), yfinance, FRED, Bank of Canada Valet
                    ▼
        Supabase Postgres (ledger, logs, metrics: single source of truth)
                    ▼
        Next.js dashboard on Vercel (/web, read-only, password-protected)
```

## Status

| # | Milestone | Status |
|---|-----------|--------|
| 1 | Repo, scaffolding, SPEC, CLAUDE.md | ✅ |
| 2 | Reference repo study + `research/NOTES.md` | ✅ |
| 3 | Data layer, calendars, caching + tests | ✅ |
| 4 | Backtest engines, costs, validation + tests | ✅ |
| 5 | Strategy library, primitives, variant generator | ✅ |
| 6 | Ledger, FX, brokers, risk, allocator + tests | ✅ |
| 7 | Supabase migrations + GitHub Actions | ✅ |
| 8 | Dashboard (all panels, auth, mobile) | ✅ |
| 9 | Final verdict generator, Vercel project | ✅ code · ⏳ needs the secrets below |

## Setup (what's already done, and what still needs Kai)

Done: Supabase project `modiv-quant` (ca-central-1, all migrations applied, RLS on, no anon access);
Vercel project `modiv-quant-terminal` (root `web`, `SUPABASE_URL` set); Alpaca paper account at
$100,000; FRED key; workflows committed.

Still needed. These are secrets, so they're entered by hand and never committed:

1. **GitHub Actions secrets** (repo → Settings → Secrets and variables → Actions → New repository secret):
   `ALPACA_KEY`, `ALPACA_SECRET`, `FRED_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`
   (`SUPABASE_SERVICE_KEY` is the Supabase **secret** key: Project Settings → API Keys).
2. **Vercel** (project `modiv-quant-terminal`): connect this GitHub repo (Settings → Git), then add
   the env vars `SUPABASE_SERVICE_KEY` and `DASHBOARD_PASSWORD` (Sensitive). `SESSION_SECRET` is
   optional (D-031). Every push to `main` redeploys the dashboard.
3. **Local dev:** `cp .env.example .env` and fill it in (gitignored). `make dev` runs the dashboard
   on seeded mock data without any keys.

Once the GitHub secrets exist, the nightly research workflow (22:13 UTC weekdays, deep run Sat 15:13
UTC) does the Day 0 research, and the trade workflow starts paper trading on the first test session
(`settings.test_start_date`, default 2026-12-14). The first trade run checks that Alpaca equity is
$100,000 ±1% and halts with a log entry if it isn't.

## Operating it

- **Pause trading:** set `TRADING_ENABLED` to `false` in the Supabase `settings` table.
- **Emergency stop:** GitHub → Actions → **kill** → *Run workflow*. This flattens both sleeves and halts.
- **Local:** `make test`, `make trade-dry`, `make research`, `make dev`.
- **Verdict:** the first research run after the last test session closes writes `final_report`
  (template-generated, no LLM). It appears in the RPT panel.

## Known limitations

These are written up fully in the verdict report.

- The universe is today's tickers, so backtests carry **survivorship bias** (an upward bias).
- TSX quotes come from yfinance and may be delayed. CA fills are simulated, never real.
- Alpaca paper accounts get IEX data only, a thin slice of US volume.
- Five trading days cannot establish statistical significance.
- Fully automated TSX order entry is likely **not available** to Canadian retail investors (see
  SPEC §12). The CA sleeve is a research simulation.
