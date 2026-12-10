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
| 1 | Repo, scaffolding, SPEC, CLAUDE.md, setup checklist | ✅ waiting on keys |
| 2 | Reference repo study + `research/NOTES.md` | ⏳ |
| 3 | Data layer, calendars, caching + tests | ⏳ |
| 4 | Backtest engines, costs, validation + tests | ⏳ |
| 5 | Strategy library, primitives, variant generator | ⏳ |
| 6 | Ledger, FX, brokers, risk, allocator + tests | ⏳ |
| 7 | Supabase migrations + GitHub Actions | ⏳ |
| 8 | Dashboard (all panels, auth, mobile) | ⏳ |
| 9 | Deploy, Day 0 research, first trade run | ⏳ |

## Setup checklist

1. **Alpaca (paper):** set the paper balance to $10,000 **first**, then generate API keys.
   Resetting a paper account issues new keys and disables the old ones.
2. **Supabase:** a free project named `modiv-quant`. You need its Project URL and service role key.
3. **FRED:** a free API key from <https://fred.stlouisfed.org/docs/api/api_key.html>.
4. **GitHub Actions secrets** (repo → Settings → Secrets and variables → Actions):
   `ALPACA_KEY`, `ALPACA_SECRET`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `FRED_API_KEY`.
5. **Vercel:** a project from this repo with root directory `web`. Env vars:
   `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `DASHBOARD_PASSWORD`, `SESSION_SECRET`.
6. **Local dev:** `cp .env.example .env` and fill it in (it is gitignored).

## Operating it

- **Pause trading:** set `TRADING_ENABLED` to `false` in the Supabase `settings` table.
- **Emergency stop:** GitHub → Actions → **kill** → *Run workflow*. This flattens both sleeves and halts.
- **Local:** `make test`, `make trade-dry`, `make research`, `make dev`.

## Known limitations

These are written up fully in the verdict report.

- The universe is today's tickers, so backtests carry **survivorship bias** (an upward bias).
- TSX quotes come from yfinance and may be delayed. CA fills are simulated, never real.
- Alpaca paper accounts get IEX data only, a thin slice of US volume.
- Five trading days cannot establish statistical significance.
- Fully automated TSX order entry is likely **not available** to Canadian retail investors (see
  SPEC §12). The CA sleeve is a research simulation.
