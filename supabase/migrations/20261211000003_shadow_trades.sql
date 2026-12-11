-- Shadow strategies' simulated fills (D-040). Shadow books trade $0 on live prices; until now only their
-- running P&L was stored. The nightly report lists these trades next to the real orders.
create table if not exists public.shadow_trades (
  id bigint generated always as identity primary key,
  ts timestamptz not null,
  run_id text,
  strategy_id text not null,
  sleeve text not null,
  symbol text not null,
  qty numeric not null,          -- signed: + bought, - sold
  price numeric not null,        -- simulated fill price incl. modelled slippage, in the sleeve's currency
  currency text not null
);
create index if not exists shadow_trades_ts_idx on public.shadow_trades (ts);
alter table public.shadow_trades enable row level security;  -- service key only; no anon policies
