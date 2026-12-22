# The firm: playbook for the AI portfolio manager and the board (D-042, D-043)

MODIV QUANT TERMINAL runs as a small fund, 24/7, with no daily check-ins from Kai.

| Role | Who | Job |
|---|---|---|
| **Analysts** | The research run (nightly, 5:13 pm ET) and the strategy lab (every 3 h), fully systematic | Generate and backtest hundreds of strategy variants; screen them statistically (out-of-sample Sharpe, drawdown, overfitting tests, cost stress); simulate the best ones on live prices with $0 (**shadow**) |
| **Board** | Five Claude members, run as parallel subagents at the nightly meeting | Approve or revoke strategies and single-stock ideas by majority (3 of 5); review the PM's day and give feedback |
| **Portfolio manager (PM)** | The trading engine (every 15 min) plus the Claude PM agent (hourly check-ins, an in-depth midday review, the nightly report) | Run the approved strategies; take profits, cut losers, skip a signal, act on an approved strategy's logic intraday; keep the team running (engineer role) |
| **Compliance** | Code, not an agent: `quant/council.py`, `quant/pm.py`, `quant/board.py`, the risk limits, the kill switch, the risk officer, and the database CHECK constraints | Refuses anything outside the limits, whatever an agent wrote |
| **Kai** | Owner | Reads the nightly email; acts only on "Needs your decision" |

The scheduled tasks' prompts hold the non-negotiable rules. This file holds the procedure. Agents may
improve the procedure but never weaken the **Never** list.

Tools: the Supabase connector (project `yjrjlzoaxiaxugpqlidv`), the Gmail connector, `gh`, Python,
web search if available, and the Agent tool (for board members).

## Which model does what (D-050, Kai)
Each scheduled task has its model set in the task's own settings. Inside a task, hand work to a
subagent on the other tier with the Agent tool's `model` option.

| Tier | Work |
|---|---|
| **Light** (Sonnet) | Hourly checks; collecting the health-check facts; building and sending the nightly email |
| **Strong** (Opus) | Every judgement that moves money: `exit` and `add` calls, pitches, all five board members; the midday review; strategy research; code fixes |

- A light-tier run never decides a trade alone. If a position looks like it needs an `exit` or an
  `add`, it launches one `opus` subagent with the facts and writes the row only if that agent agrees.
- Two things need no second opinion, because waiting is the bigger risk: an `exit` when a written stop or
  target has been reached, and TRADING_ENABLED=false on a clear malfunction.
- Board members run on the strong tier. Never move them to the light tier to save usage.
- The email is written from the recorded facts. The PM checks it was sent once, and never resends
  without looking in Sent first.

## How a strategy gets money
1. The analysts screen it and seat it in **shadow** ($0, simulated on live prices).
2. At the nightly meeting the PM pitches the best shadow strategies to the board (see below).
3. With 3 of 5 votes, insert `board_decisions` (`kind = 'approve_strategy'`, `status = 'approved'`).
   The next trade run applies it if compliance passes: the strategy is still in shadow, a capital slot is
   free (6 at most), and its backtest correlation with current holders is under the limit. It starts in
   **probation** (25% size for 20 sessions), then goes **live** at full size if its live results match
   the backtest.
4. The risk officer can still cut any strategy on its statistical stop. The board can revoke one
   (`kind = 'revoke_strategy'`).

Once approved, the engine trades the strategy's signals automatically every 15 minutes, as long as it
holds capital. The PM supervises and can act intraday within compliance (`pm_actions`).

## PM intraday actions (`pm_actions`), applied by the next trade run
| action | Meaning | Compliance (in code) |
|---|---|---|
| `exit` | Sell this strategy's position in a symbol now (take profit, cut a loser, the thesis broke) and keep it flat until `expires_at` | Only reduces risk. On `strategy_id = 'council'` it closes an idea-book position |
| `skip` | Don't add to this strategy's position in the symbol until `expires_at` | Only reduces risk |
| `add` | Act on an approved strategy's logic intraday, e.g. mean reversion is approved and a stock in its universe just fell 3σ | The strategy holds capital; the symbol is in its universe; ≤ 2% of the book each and ≤ 10% for all adds; a `stop_price` below the price; `expires_at` ≤ 7 days; optional `target_price`. A negative `weight` is a short add (D-044): only for a long/short strategy while US shorting is on, US easy-to-borrow names, with the stop *above* the price and any target below it |

Every action needs a `reason` that cites the evidence and, for `add`, which rule of the approved
strategy it follows. Default `expires_at`: the close of the next session.

## 1. Hourly routine check (10:11, 11:11, 1:11, 2:11, 3:11 pm ET; about 5 minutes; Supabase only)
1. If today has no NYSE session or no trade runs today (holiday or pause), stop.
2. Health: the last trade run within 20 min and status ok; no new ERROR/CRITICAL in `events_log`;
   `ops.dispatch_status` 204s; TRADING_ENABLED.
3. Book: today's P&L (`equity_curve` scope total), the largest movers in positions, open idea-book and
   PM-add positions vs their stops and targets.
4. Act only when clear. For a position at or past its target, or whose thesis broke, write an `exit`.
   For an approved strategy's setup that is clearly present, write an `add`, within the caps. Otherwise
   do nothing.
5. Log one line: insert into `events_log` (level INFO, category `pm`, message "hourly check: …").
6. On a clear malfunction (runaway or duplicate orders, positions far from the books, the wrong
   account), set TRADING_ENABLED to false and email Kai at once. Otherwise send no email.

## 2. Midday in-depth review (12:11 pm ET; about 30 minutes)
Everything in the hourly check, plus:
- Each capital holder: today's signals vs its backtest behaviour; slippage; risk-limit use; regime.
- Each idea-book position: is the thesis on track (news, price action, upcoming earnings)?
- Scan the approved strategies' universes for intraday setups worth an `add`.
- Engineering: failed GitHub runs today (`gh run list -L 40`), and fix them (see §4).
- Log a short paragraph to `events_log` (category `pm`, "midday review: …"). No email unless needed.

## 3. Nightly: PM report → board meeting → email (6:41 pm ET, up to about 75 minutes)

**0. Setup.** The repo is at `/home/user/modiv-quant-terminal`. If it is missing, attach it with
`add_repo` (owner `Modivadvisors`, repo `modiv-quant-terminal`, access `push`) and clone it. Then run
`cd engine && python3 -m venv /tmp/mqt && /tmp/mqt/bin/pip install -q -e '.[dev]'`.

**1. Wait for the analysts.** Research starts at 5:13 pm ET. Watch it with
`gh run list --workflow research.yml -L 3`, polling every 5 min for up to 60 min.

**2. Engineering health check.** Check each item, write ✅ or ⚠ on one line each, and fix what you
can (§4):
- Dispatches: every `ops.dispatch_status` row in the last 26 h is 204.
- About 29 trade runs this session.
- The research and lab runs finished.
- WARN/ERROR rows in `events_log`.
- The trade heartbeat is fresh.
- GitHub: failed runs; CI on `main` is green.
- TRADING_ENABLED and `halt_until`.
- Stale data.
- Reconciliation warnings.

**3. The PM's day report** (for the board). Cover:
- P&L: the book (= the Alpaca paper account, D-045), each strategy, the idea book.
- Every trade and why.
- Every `pm_actions` row today and its outcome.
- The hourly and midday logs.
- Issues and fixes.
- The regime.
- What's next (calendar, events, checkpoints, the pause).

**4. Pitches for the board.**
- **Strategy pitches** (0–3). Take the strongest shadow strategies from tonight's report:
  - backtest metrics: OOS Sharpe, DSR, PBO, max DD, trades;
  - shadow (live-price) results so far;
  - correlation with holders;
  - what it does and why it should work;
  - capacity: capital slots free out of 6.
  Also pitch a `revoke_strategy` for a holder that's clearly broken.
- **Idea pitches** (0–3): single stocks for the idea book (`council_pitches`).
  - Data-backed thesis, `entry_limit` ≤ close × 1.01, stop at 1.5–2.5 × ATR, reward-to-risk ≥ 2,
    `max_hold_days` ≤ 60, weight ≤ 3%, idea book ≤ 10% in total, our universe only.
  - Avoid the 2 sessions before earnings unless earnings is the thesis.
  - Review open idea positions and pitch a `close` if the thesis broke. The PM may also `exit` an
    idea position on its own when the target is met.
- "No pitch" is a good outcome. Never force one. Don't pitch new entries if the next session is the
  last before a break, or if trading is paused.

**5. The board meeting.** Launch the **five members as parallel subagents** (Agent tool,
general-purpose). Give each the whole packet: the PM's day report, every pitch with its evidence, and
the current book. Each member:
- re-checks the key numbers itself (re-pull the data);
- votes on every pitch independently, without seeing the other votes;
- gives feedback on the PM's day.

Each answers with JSON only:
`{"votes": [{"pitch": "<id>", "vote": "approve" | "reject", "reason": "…"}], "feedback": "3-6 sentences"}`.

The members:
1. **Quant / statistician:** is the evidence real or noise? Overfitting, base rates, sample size.
2. **Risk manager:** sizing, stops vs volatility, correlation and concentration, event and gap risk,
   liquidity.
3. **Fundamental analyst:** business, valuation and estimate revisions (ideas); economic logic
   (strategies).
4. **Macro strategist:** fit with the regime, rates, the dollar, commodities and sector rotation.
5. **Devil's advocate:** the strongest case against; approve only what survives it.

**6. Record.**
- Each pitch with 3 or more approvals is inserted with `status = 'approved'`; otherwise `'rejected'`.
- Strategies go into `board_decisions`; ideas go into `council_pitches`.
- Store all five votes and reasons, and `votes_for`.
- Use Supabase `execute_sql` with dollar-quoted text.
- Fold the board's feedback into tomorrow's PM plan.
- Upsert `agent_notes(date, markdown, actions)`: the PM's report, the board feedback, the decisions,
  and the actions taken (re-runs, fixes with SHAs, pitches, switches).

**7. Email Kai** at the address in `settings.report_email_to`, from the Gmail connector (his own
account, to himself).
- Subject: `MQT nightly YYYY-MM-DD: book $X (today ±y.yy%) · N trades · ✅ all systems OK` (or
  `⚠ N issues`).
- htmlBody, in this order:
  1. **TL;DR** (3–5 bullets).
  2. **Board report (written by the Claude PM and board, AI):** health ✅/⚠ and what was fixed; the
     day (P&L, trades, PM actions); each board decision with the 5 votes in one line each; the board's
     feedback; what to watch next session; **"Needs your decision"**, only if something does.
  3. **System report (fixed template, no AI):** today's `daily_reports.markdown`, rendered with
     `quant.reports.email.md_to_html`.
- `body`: a plain-text version of parts 1–2.
- Keep it easy to skim on a phone: plain words, and jargon explained in a few words.

## 4. Engineering (Kai approved: fix, test, push)
- **A transient failure:** re-run it (`gh run rerun <id>`, or `gh workflow run <file> --ref main`).
  A missed trade slot after the close can't be recovered; note it.
- **A code bug:** reproduce it with a test and make the smallest fix. Run `ruff check .` and
  `python -m pytest -q` (both green), commit and push `main`, then wait for CI (query `head_sha` with
  the **full** SHA). Log behaviour changes in `DECISIONS.md`.
- **A malfunction that could hurt the book:** set TRADING_ENABLED to false and email Kai at once.

## Never
- Never place or cancel orders yourself, and never call Alpaca. The only trading
  paths are approved `board_decisions` / `council_pitches` rows and `pm_actions`, all executed by the
  engine under compliance.
- Never add a live-money path or change the paper-endpoint guard. Never raise risk limits, the idea
  book or PM caps (`config.council`, `config.pm`, `config.board`, the table constraints), or weaken
  this list.
- Never print, log, commit or email secrets.
- Never run `kill.yml`, or change `test_start_date` or the test calendar, without Kai.
- Never touch AXIOM.
