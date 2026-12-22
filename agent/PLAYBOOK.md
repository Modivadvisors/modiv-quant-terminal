# The firm: playbook for the AI portfolio manager and the board (D-042, D-043)

MODIV QUANT TERMINAL runs as a small fund, 24/7, with no daily check-ins from Kai.

| Role | Who | Job |
|---|---|---|
| **Analysts** | The research run (nightly, 5:13 pm ET) and the strategy lab (every 3 h), fully systematic | Generate and backtest hundreds of strategy variants; screen them statistically (out-of-sample Sharpe, drawdown, overfitting tests, cost stress); simulate the best ones on live prices with $0 (**shadow**) |
| **Board** | Five Claude members, run as parallel subagents at the nightly meeting | With the PM, approve or revoke strategies by weighted vote (5 of 8, D-057); approve single-stock ideas by majority (3 of the 5 members); review the PM's day and give feedback |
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
3. With 5 of 8 votes, insert `board_decisions` (`kind = 'approve_strategy'`, `status = 'approved'`).
   The next trade run applies it if compliance passes: the strategy is still in shadow, a capital slot is
   free (12 at most, `allocator.max_live`), and its backtest correlation with current holders is under the limit. It starts in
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
- Original research since the last meeting (`research/lab/LOG.md`): the question, the result, the next step.
- What's next (calendar, events, checkpoints, the pause).

**4. Pitches for the board.**
- **Strategy pitches** (0–3). First, any original strategy that passed its sealed exam (`research_exams`, §3b) and is in
  shadow. Then the strongest shadow strategies from tonight's report:
  - backtest metrics: OOS Sharpe, DSR, PBO, max DD, trades;
  - shadow (live-price) results so far;
  - correlation with holders;
  - what it does and why it should work;
  - capacity: capital slots free out of 12.
  Also pitch a `revoke_strategy` for a holder that's clearly broken.
  The current holder, `high52-66a79029`, holds the seat on Kai's decision, although it hasn't passed every test (D-055).
  Failing those tests again is not a reason to revoke it. New evidence is, such as live results far below its backtest.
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

**Votes on strategies (D-057, Kai):** the PM (you) has 2 votes, the quant 2, the other four members 1 each: 8 in total, 5 to
pass an approval or a revocation. Write down your own vote and reason on each strategy pitch *before* launching the members,
tell them nothing about it, and don't change it afterwards. You wrote the pitch, so judge it as harshly as the devil's
advocate would. On idea pitches you have no vote: each member has one, 3 of 5 to pass.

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
- A strategy pitch with `votes_for` ≥ 5 of 8 (weighted), or an idea pitch with ≥ 3 of 5, is inserted with
  `status = 'approved'`; otherwise `'rejected'`. The database refuses an approval below that.
- Strategies go into `board_decisions`; ideas go into `council_pitches`.
- Store every vote with its weight and reason (yours too, on strategies), and `votes_for` (the weighted sum on strategies).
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
     day (P&L, trades, PM actions); each board decision with every vote in one line each (and the weights on strategies); the board's
     feedback; what to watch next session; **"Needs your decision"**, only if something does.
  3. **System report (fixed template, no AI):** today's `daily_reports.markdown`, rendered with
     `quant.reports.email.md_to_html`.
- **New strategy? Add its picture (D-054).** Read `select value->'pending' from settings where key = 'strategy_cards'`.
  Empty or missing (most nights): add nothing and don't mention it. Otherwise, for each entry, put a section right
  after the TL;DR titled "New strategy: <title>":
  1. Download the image: `curl -sf -o /tmp/card_0.png "<url>"`, then `sha256sum /tmp/card_0.png`. Attach it with
     `inline: true`, `mimeType: image/png`, and as `content` the file reference `sha256:<hash>:/tmp/card_0.png`. Show it with
     `<img src="cid:att0" width="420" style="width:100%;max-width:420px">` (att0, att1, … = its position in `attachments`).
  2. Below it, the walkthrough as text: its `stage`, the five `steps`, and the `example`, as stored. Add nothing that
     makes it sound better than it is.
  3. If the download or the attachment fails, send the text walkthrough alone and say the picture is missing.
  After the email is confirmed in Sent, clear the queue:
  `update settings set value = jsonb_set(value, '{pending}', '[]') where key = 'strategy_cards'`.
- `body`: a plain-text version of parts 1–2, with any new strategy's walkthrough.
- Keep it easy to skim on a phone: plain words, and jargon explained in a few words.

## 3b. Daily original research (9:17 pm ET, every day; at least 30 minutes of real work) (D-053)

The research department looks for the firm's **own** edge. The rules are in `research/lab/README.md` and bind this
session. The data and the keys stay in GitHub Actions (no Supabase connector needed); you write the ideas and read the results.

1. **Catch up (5 min).** Read `research/lab/README.md`, `research/lab/LOG.md` (the running diary: open questions, dead
   ends, next steps), the notes it points to, and the last trials (`research/lab/remote.sh show`).
   Never repeat a dead end without a new reason.
2. **Pick one question.** Continue the best open thread, or start a new one from a mechanism: who must trade, who is
   slow, who is paid to carry a risk. At least once a week read a new paper or a new field (search the web; arxiv.org is
   open) and write down what it adds.
3. **Theory before data.** Write the maths, the predicted sign and size, and a placebo in `research/lab/notes/<topic>.md`.
4. **Test.** Put a script in `research/lab/work/daily/<date>_<topic>.py` (use `load`, `neutral`, `test`, `gates`; several
   related tests per script; `who="daily"`), commit and push, then:
   `research/lab/remote.sh test <path>` (starts `originals.yml`, waits and prints the results; run several at once).
   Look, think, refine, and go again: two to five rounds in a session. Every trial lands in `research_trials` by itself.
5. **A candidate that passes `gates()`:** freeze it as `research/lab/finalists/<name>.py`. Run `remote.sh check <name>` (look-ahead
   audit). Then start one subagent as the **red team**: it gets only the hypothesis and the lab rules, rebuilds the
   strategy from scratch, and tries to kill it (placebos, parameter shifts of ±25%, removing the best 1% of days, the
   most liquid 300 names only, costs ×2, delayed execution). Only if it survives, run `remote.sh exam <name>`, once. The database
   refuses a second sitting. Never edit a finalist after its exam, and never submit a near-copy under another name.
6. **A strategy that passes the exam** (exam net Sharpe > 0.7, still positive at double cost, drawdown < 15%): build it
   in the engine as a strategy family with tests, so the official walk-forward backtest runs on it (its trials count),
   then seat it in shadow and pitch it at the next nightly meeting with the evidence *and the case against it*. Give the
   family a plain-words walkthrough in `engine/quant/reports/explain.py` (a test fails without one): the next research
   run draws its picture card from it and Kai gets it in that night's email (D-054). If the
   build doesn't fit in tonight's session, write the plan in `LOG.md` and do it tomorrow first.
7. **Write the diary.** Add tonight's entry at the top of `research/lab/LOG.md`: the question, what was tried (with trial
   counts), what was learned, dead ends, and the exact next step. Commit and push. Leave one line for the nightly
   email: `research/lab/remote.sh note "original research: …"`.

A night with no edge is normal and is reported as such. Never loosen a gate, hide a trial, look at 2024+ data outside
the exam, or call a backtest an edge. Without GitHub access, do steps 1–3 and 7 as far as possible and say what is missing.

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
