# MODIV QUANT TERMINAL

A systematic **paper-trading** research engine for US and Canadian (TSX) equities, with a
terminal-style dashboard. It starts with $100,000 USD of paper capital, runs a Day 0 research pass
(backtests plus engine-generated strategy variants under strict validation), then paper-trades
continuously, with a holiday pause, and writes a statistically honest checkpoint verdict every week.

It runs as four deterministic roles (no LLM anywhere; see D-033):

| Role | Runs | Does |
|------|------|------|
| **Lab** | `lab.yml`, every 3 h | Genetic search for new variants, steered by the feedback scoreboard; skips anything already tested; counts every trial |
| **Incubator** | trade + research runs | candidate → shadow ($0, simulated) → probation (25% weight, 20 sessions) → live |
| **Risk officer** | every 15-min trade run | Cuts a strategy on a drawdown past 1.5× its backtest max (3–10% band) or a z-score < −2, and sells the same run |
| **Reporter / feedback** | nightly research run | Daily report and weekly checkpoint verdicts; scores each strategy group's outcomes (Beta/Thompson) so the lab spends more time where strategies survive |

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
| 9 | Verdict generator, Vercel project, Day 0 research | ✅ (Day 0 ran 2026-12-10: 405 trials, baseline live) |
| 10 | Multi-role pipeline: lab, probation, risk officer, feedback, continuous test | ✅ |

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
(`settings.test_start_date`, set to 2026-12-11; the config default is 2026-12-14). The first trade run checks that Alpaca equity is
$100,000 ±1% and halts with a log entry if it isn't.

## Operating it

- **Pause trading:** set `TRADING_ENABLED` to `false` in the Supabase `settings` table.
- **Emergency stop:** GitHub → Actions → **kill** → *Run workflow*. This flattens both sleeves and halts.
- **Local:** `make test`, `make trade-dry`, `make research`, `make dev`.
- **Verdicts:** after every checkpoint (the 5th session, each week's last session, and the last
  session before a pause) the next research run writes a `final_report` row titled
  "CHECKPOINT k VERDICT" (template-generated, no LLM). They appear in the RPT panel.
- **End the test:** set `test_end_date` in `settings`; the final verdict follows that session, and
  `trade.yml` switches itself off.
- **Public repo housekeeping:** GitHub disables scheduled workflows in a public repo after 60 days
  without a commit. Push something, or re-enable them in the Actions tab.

## Known limitations

These are written up fully in the verdict report.

- The universe is today's tickers, so backtests carry **survivorship bias** (an upward bias).
- TSX quotes come from yfinance and may be delayed. CA fills are simulated, never real.
- Alpaca paper accounts get IEX data only, a thin slice of US volume.
- A few weeks of trading cannot establish statistical significance; the checkpoints say so.
- Fully automated TSX order entry is likely **not available** to Canadian retail investors (see
  SPEC §12). The CA sleeve is a research simulation.
