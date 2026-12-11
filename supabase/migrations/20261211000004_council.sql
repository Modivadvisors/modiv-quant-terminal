-- Claude council book (D-042). The nightly manager agent pitches discretionary paper trades; five council
-- members vote; approved pitches are executed by the deterministic trade engine, which re-checks every
-- limit below in code. These constraints are a second, independent guard.
create table if not exists public.council_pitches (
  id bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  meeting_date date not null,
  kind text not null default 'entry' check (kind in ('entry', 'close')),
  parent_id bigint references public.council_pitches(id),   -- for kind = 'close': the position to close
  symbol text not null,
  weight numeric check (weight is null or (weight > 0 and weight <= 0.03)),   -- fraction of the total book
  ref_price numeric,               -- price the pitch was written against (local currency)
  entry_limit numeric,             -- never pay more than this
  stop_price numeric,
  target_price numeric,
  max_hold_days int check (max_hold_days is null or max_hold_days between 1 and 60),
  thesis text not null,
  evidence jsonb,
  votes jsonb,                     -- {member: {vote: approve|reject, reason: text}}
  votes_for int check (votes_for between 0 and 5),
  status text not null check (status in ('approved','rejected','open','closing','closed','expired','invalid','cancelled')),
  status_reason text,
  opened_at timestamptz,
  entry_price numeric,
  shares numeric,
  closed_at timestamptz,
  exit_price numeric,
  pnl_usd numeric,
  updated_at timestamptz default now(),
  constraint council_approved_needs_majority check (status <> 'approved' or votes_for >= 3),
  constraint council_entry_fields check (kind <> 'entry' or (weight is not null and stop_price is not null
      and target_price is not null and max_hold_days is not null and stop_price < target_price))
);
create index if not exists council_pitches_status_idx on public.council_pitches (status);
alter table public.council_pitches enable row level security;   -- service key only; no anon policies

-- The manager agent's nightly notes (AI-written, kept apart from the template report).
create table if not exists public.agent_notes (
  date date primary key,
  markdown text not null,
  actions jsonb,
  created_at timestamptz not null default now()
);
alter table public.agent_notes enable row level security;
