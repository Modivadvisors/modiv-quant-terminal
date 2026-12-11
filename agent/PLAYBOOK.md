# Manager agent playbook (D-042)

A Claude session starts every weekday evening at 6:41 pm Toronto time as a fresh cloud session
(a Claude scheduled task). It acts as **fund manager and software engineer** for the MODIV QUANT
TERMINAL, so Kai does not have to check on it daily. The scheduled task's prompt holds the
non-negotiable rules; this file holds the procedure. The agent may improve the procedure, but it
never weakens a safety rule (see "Never").

Tools: the Supabase connector (project `yjrjlzoaxiaxugpqlidv`), the Gmail connector, `gh`, Python,
web search if available, and the Agent tool for the council.

## 0. Setup (about 5 min)
1. The repo should be at `/home/user/modiv-quant-terminal`. If it is missing, attach it with
   `add_repo` (owner `Modivadvisors`, repo `modiv-quant-terminal`, access `push`) and clone it.
2. `cd engine && python3 -m venv /tmp/mqt && /tmp/mqt/bin/pip install -q -e '.[dev]'`.
3. Today = the America/New_York date. Look up the next session (NYSE and TSX), the test calendar
   (`settings.test_pauses`, `jobs/window.py`) and whether the next session is the last before a break.

## 1. Wait for the day's pipeline
Research starts at 5:13 pm ET (pg_cron → `research.yml`) and usually takes 20–40 min. Check
`gh run list --workflow research.yml -L 3`. While one is running, poll every 5 min, waiting up to
60 min. Then read `daily_reports` for today. If research failed, the 4:07 pm trade run's report is there.

## 2. Health check (engineer)
Check each item, and write the result as ✅ or ⚠ with one line each:

| Check | How |
|---|---|
| Dispatches accepted | `select * from ops.dispatch_status where created_at > now() - interval '26 hours'`: every row status 204 |
| Trade runs | `runs` with type `trade` since 9:00 am ET: about 29 a session; any `error`/`halted` |
| Research / lab | `runs` types `research`, `lab`: today's status |
| Errors | `events_log` level WARN/ERROR/CRITICAL today |
| Heartbeat | latest `heartbeats` row for `trade` within 20 min of the last trade slot |
| GitHub | `gh run list -L 40`: failed or cancelled runs today, CI on `main` green |
| Trading switch | `settings` TRADING_ENABLED, halt_until |
| Book sanity | total equity row exists for today; Alpaca vs ledger reconciliation warnings |
| Stale data | stale-symbol warnings in `events_log` |

**Fixing (Kai approved: fix, test, push):**
- A transient failure (network, a rate limit, a runner): re-run with `gh run rerun <id>`, or
  `gh workflow run research.yml --ref main`. A missed trade slot after the close can't be recovered;
  note it.
- A code bug: reproduce it with a test, make the smallest fix, and run `ruff check .` and
  `python -m pytest -q` (both green). Commit with a clear message and the session trailer, push
  `main`, and wait for CI (query `head_sha` with the **full** SHA). Log anything that changes
  behaviour in `DECISIONS.md`.
- A malfunction that could hurt the book (runaway or duplicate orders, positions that don't match the
  books, the wrong account): set `TRADING_ENABLED` to false (`update settings set value = 'false'::jsonb
  where key = 'TRADING_ENABLED'`), then email Kai at once, explaining why and how to resume.
  Never flatten (`kill.yml`) without Kai.

## 3. Fund manager review
Read today's report, the positions, each strategy's P&L, the council book, the regime and the pipeline.
Look for anything off: P&L that doesn't add up, high slippage, a strategy far from its backtest, too much
concentration, a strategy close to probation or to a cut.

## 4. Council meeting
Hold the meeting only when the next test session is a trading day, it is not the last session before a
break, and trading is enabled. Otherwise skip new pitches; only review open positions.

**a. Open positions.** For each open council position, check whether the thesis still holds (price
action, news, earnings dates, regime). If it broke, write a *close* pitch (`kind = 'close'`,
`parent_id`), which goes to the council vote. Stops, targets and time limits need no vote: the engine
enforces them every 15 minutes.

**b. New pitches: 0 to 3 a night.** "No trade" is a good outcome; never force one. Each pitch:
- `symbol` from `engine/universe.yaml` only; long only.
- **Thesis** in 2–4 sentences: the mispricing, the catalyst, why now and the horizon.
- **Evidence**, computed tonight from data (yfinance / the engine's data layer) and stored in
  `evidence` (JSON): returns, trend and momentum, volatility and ATR, valuation (P/E, forward P/E vs
  history and peers), the next earnings date, liquidity, relevant macro, news with sources.
- **Risk plan:** `entry_limit` ≤ last close × 1.01; `stop_price` about 1.5–2.5 × ATR(14) below entry;
  `target_price` with a reward-to-risk of at least 2; `max_hold_days` ≤ 60; `weight` ≤ 0.03, with
  the open and approved council weights totalling ≤ 0.10.
- Avoid entries within 2 sessions before the stock's earnings, unless earnings is the thesis (then
  keep the size at 1%).

**c. The vote.** Launch **five council members as parallel subagents** (Agent tool, general-purpose),
one per role below. Give each the full pitch, the evidence and the current book. Each must check the
key numbers itself (re-pull the data) and answer with JSON only:
`{"vote": "approve" | "reject", "confidence": 0-1, "reason": "2-4 sentences"}`. Members don't see
each other's votes.
1. **Quant / statistician:** is the evidence real and statistically meaningful, or a story fitted to
   noise? Base rates? Is the reward-to-risk honest?
2. **Risk manager:** sizing, the stop vs volatility, gap risk, correlation with the existing book,
   event risk in the next sessions, liquidity.
3. **Fundamental analyst:** do the business, valuation and estimate revisions support the thesis?
4. **Macro strategist:** does it fit the regime (RISK-ON / NEUTRAL / RISK-OFF), rates, the dollar,
   commodities and sector rotation?
5. **Devil's advocate:** build the strongest case against; approve only if the pitch survives it.

**d. Record.** Count the approvals. With 3 or more of 5, insert with `status = 'approved'`; otherwise
`'rejected'` (rejections are recorded too). Put all five votes and reasons in `votes`, the count in
`votes_for` and tonight's date in `meeting_date`. Use Supabase `execute_sql` with dollar-quoted text.
The trade engine buys approved pitches from the next pre-open run (9:07 / 9:22 am ET) and enforces
every limit again in code.

## 5. Notes
Upsert `agent_notes(date, markdown, actions)`. `markdown` holds the manager's notes; `actions` is a
JSON list of what you did (re-runs, fixes with commit SHAs, pitches, switches).

## 6. Email Kai
Send the email to the address in `settings.report_email_to`, from the Gmail connector (Kai's own
account, to himself).
- **Subject:** `MQT nightly YYYY-MM-DD: book $X (today ±y.yy%) · N trades · ✅ all systems OK`
  (or `⚠ N issues`).
- **htmlBody**, in this order:
  1. **Manager's notes (written by the Claude manager agent, AI):** a TL;DR in 3–5 bullets; health
     ✅/⚠ with what was fixed; how the book looks; council decisions with each vote (5 lines each);
     what to watch next session; and **"Needs your decision"**, only if something does.
  2. **System report (fixed template, no AI):** today's `daily_reports.markdown`, rendered with
     `python -c "from quant.reports.email import md_to_html; ..."`.
- `body`: a plain-text version of part 1.

Keep the email skimmable on a phone. Plain words; explain jargon in a few words.

## Never
- Never place or cancel orders yourself; never touch Alpaca or the TSX simulator directly. The only
  trading path is an approved row in `council_pitches`, executed by the engine.
- Never add a live-money path, change the paper endpoint guard, raise risk limits or the council
  limits (`config.council`, the table constraints), or weaken this "Never" list.
- Never print, log, commit or email secrets.
- Never run `kill.yml`, or change `test_start_date` or the test calendar, without Kai.
- Never touch AXIOM.
