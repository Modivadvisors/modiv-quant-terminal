-- The firm (D-043): analysts (research + lab) find strategies, the board (five Claude members) approves
-- them, the portfolio manager (an AI agent plus the deterministic engine) runs them within compliance.

-- Board decisions on strategies. The engine applies an approval only if the strategy is still in shadow
-- (it passed the analysts' statistical screen), a capital slot is free and correlation limits hold.
create table if not exists public.board_decisions (
  id bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  meeting_date date not null,
  kind text not null check (kind in ('approve_strategy', 'revoke_strategy')),
  strategy_id text not null,
  pitch text not null,
  evidence jsonb,
  votes jsonb,
  votes_for int not null check (votes_for between 0 and 5),
  status text not null check (status in ('approved', 'rejected', 'applied', 'invalid')),
  status_reason text,
  applied_at timestamptz,
  constraint board_approved_needs_majority check (status not in ('approved', 'applied') or votes_for >= 3)
);
create index if not exists board_decisions_status_idx on public.board_decisions (status);
alter table public.board_decisions enable row level security;

-- Portfolio manager's intraday instructions, applied by the next trade run within compliance:
--   exit  sell (or cover) this strategy's position in the symbol and keep it flat until expires_at
--   skip  don't add to this strategy's position in the symbol until expires_at
--   add   an extra position inside an approved strategy's book (needs a stop); ends at the stop,
--         the target or expires_at, after which the strategy's own signal decides
create table if not exists public.pm_actions (
  id bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  strategy_id text not null,           -- a capital-holding strategy id, or 'council' (idea book)
  symbol text not null,
  action text not null check (action in ('exit', 'skip', 'add')),
  weight numeric check (weight is null or (weight > 0 and weight <= 0.02)),   -- 'add': fraction of the book
  stop_price numeric,
  target_price numeric,
  expires_at timestamptz not null,
  reason text not null,
  status text not null default 'active' check (status in ('active', 'done', 'expired', 'invalid')),
  status_reason text,
  updated_at timestamptz default now(),
  constraint pm_add_needs_stop check (action <> 'add' or (weight is not null and stop_price is not null))
);
create index if not exists pm_actions_status_idx on public.pm_actions (status);
alter table public.pm_actions enable row level security;
