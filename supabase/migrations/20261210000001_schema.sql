-- MODIV QUANT TERMINAL: schema (SPEC §10).
-- timestamptz everywhere, numeric for money and prices, indexes on (symbol, ts), (strategy_id, ts), (run_id).
-- Row level security is enabled on every table with NO policies, and anon/authenticated have no grants:
-- only the service role (engine via GitHub Actions, dashboard server routes) can read or write.

-- ---- control ------------------------------------------------------------------------------------
create table if not exists public.settings (
  key        text primary key,
  value      jsonb,
  updated_at timestamptz not null default now()
);

create table if not exists public.runs (
  run_id        text primary key,
  type          text not null,                -- trade | research | kill | snapshot
  started_at    timestamptz,
  finished_at   timestamptz,
  status        text,                         -- running | ok | skipped | halted | error
  git_sha       text,
  minutes_used  numeric,
  error         text,
  dry           boolean not null default false,
  github_run_id text,
  summary       jsonb
);
create index if not exists runs_started_idx on public.runs (started_at desc);

create table if not exists public.events_log (
  id       bigint generated always as identity primary key,
  ts       timestamptz not null,
  run_id   text,
  level    text not null,                     -- DEBUG | INFO | WARN | ERROR | CRITICAL
  category text not null,
  message  text not null,
  payload  jsonb
);
create index if not exists events_log_ts_idx on public.events_log (ts desc);
create index if not exists events_log_run_idx on public.events_log (run_id);
create index if not exists events_log_level_idx on public.events_log (level, ts desc);

create table if not exists public.heartbeats (
  id        bigint generated always as identity primary key,
  ts        timestamptz not null,
  component text not null,
  run_id    text
);
create index if not exists heartbeats_comp_ts_idx on public.heartbeats (component, ts desc);

create table if not exists public.actions_usage (
  month        text primary key,              -- YYYY-MM
  minutes_used numeric not null default 0,
  projected    numeric,
  updated_at   timestamptz not null default now()
);

-- ---- reference and market data ------------------------------------------------------------------
create table if not exists public.instruments (
  symbol           text primary key,
  yahoo            text,
  name             text,
  exchange         text,
  currency         text,
  sector           text,
  asset_type       text,                      -- stock | etf
  market           text,                      -- US | CA
  grp              text,                      -- universe group (us_etf, ca_stock, ...)
  interlisted_pair text,
  active           boolean not null default true,
  updated_at       timestamptz not null default now()
);

create table if not exists public.market_snapshots (
  id         bigint generated always as identity primary key,
  ts         timestamptz not null,
  symbol     text not null,
  last       numeric,
  change_pct numeric,
  volume     numeric,
  source     text,
  quote_ts   timestamptz,
  delayed    boolean not null default false
);
create index if not exists market_snapshots_symbol_ts_idx on public.market_snapshots (symbol, ts desc);
create index if not exists market_snapshots_ts_idx on public.market_snapshots (ts desc);

create table if not exists public.macro_series (
  series_id text not null,
  date      date not null,
  value     numeric,
  source    text,
  primary key (series_id, date)
);

create table if not exists public.regime (
  ts         timestamptz primary key,
  label      text not null,                   -- RISK-ON | NEUTRAL | RISK-OFF
  components jsonb,
  run_id     text
);

-- ---- research -----------------------------------------------------------------------------------
create table if not exists public.strategies (
  strategy_id text primary key,
  family      text,
  name        text,
  params      jsonb,
  hypothesis  text,
  origin      text,                           -- base | optuna | genetic | walkforward | ml
  parent_id   text,
  spec        jsonb,                          -- what trade runs rebuild the strategy from
  universe    jsonb,
  timeframe   text,                           -- 1d | 15m
  execution   text,                           -- open | close | intraday
  rules       text,
  shadow_only boolean not null default false,
  metrics     jsonb,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz
);
create index if not exists strategies_family_idx on public.strategies (family);

create table if not exists public.backtests (
  backtest_id      text primary key,          -- {strategy_id}-{date}
  strategy_id      text not null,
  run_id           text,
  trial_no         integer,
  period           text,
  metrics          jsonb,
  oos_sharpe       numeric,
  dsr              numeric,
  pbo              numeric,
  max_dd           numeric,
  trades           integer,
  fragile          boolean,
  passed           boolean,
  rejection_reason text,
  origin           text,
  created_at       timestamptz not null default now()
);
create index if not exists backtests_strategy_idx on public.backtests (strategy_id, created_at desc);
create index if not exists backtests_run_idx on public.backtests (run_id);

create table if not exists public.backtest_equity (
  id            bigint generated always as identity primary key,
  backtest_id   text not null,
  strategy_id   text not null,
  ts            timestamptz not null,
  equity        numeric,
  equity_stress numeric
);
create index if not exists backtest_equity_strategy_ts_idx on public.backtest_equity (strategy_id, ts);

create table if not exists public.backtest_trades (
  id          bigint generated always as identity primary key,
  backtest_id text not null,
  strategy_id text not null,
  symbol      text,
  entry       timestamptz,
  exit        timestamptz,
  entry_px    numeric,
  exit_px     numeric,
  ret         numeric,
  bars        integer
);
create index if not exists backtest_trades_strategy_idx on public.backtest_trades (strategy_id, entry);

create table if not exists public.strategy_status (
  strategy_id text primary key,
  status      text not null check (status in ('candidate', 'shadow', 'live', 'demoted')),
  since       timestamptz,
  reason      text,
  previous    text
);

-- ---- trading ------------------------------------------------------------------------------------
create table if not exists public.signals (
  id            bigint generated always as identity primary key,
  ts            timestamptz not null,
  run_id        text,
  strategy_id   text not null,
  symbol        text not null,
  value         numeric,
  target_weight numeric,
  status        text                          -- live | shadow at signal time
);
create index if not exists signals_strategy_ts_idx on public.signals (strategy_id, ts desc);
create index if not exists signals_symbol_ts_idx on public.signals (symbol, ts desc);
create index if not exists signals_run_idx on public.signals (run_id);

create table if not exists public.orders (
  client_order_id  text primary key,          -- {run_id}-{strategy}-{symbol}-{side}
  run_id           text,
  broker           text not null check (broker in ('alpaca', 'tsx_sim')),
  symbol           text not null,
  side             text not null check (side in ('buy', 'sell')),
  qty              numeric not null,
  type             text,
  limit_price      numeric,
  tif              text,
  status           text,
  submitted_at     timestamptz,
  parts            jsonb,                     -- strategy → signed share delta
  strategy_tag     text,
  last_price       numeric,
  broker_order_id  text,
  error            text,
  filled_qty       numeric default 0,
  filled_avg_price numeric,
  allocated        jsonb,                     -- strategy → shares received so far
  notes            jsonb,
  delayed          boolean
);
create index if not exists orders_symbol_ts_idx on public.orders (symbol, submitted_at desc);
create index if not exists orders_run_idx on public.orders (run_id);
create index if not exists orders_broker_status_idx on public.orders (broker, status);

create table if not exists public.fills (
  id              bigint generated always as identity primary key,
  client_order_id text not null,
  ts              timestamptz not null,
  qty             numeric not null,           -- signed: + buy, − sell
  price           numeric not null,
  fees            numeric default 0,
  slippage_bps    numeric,
  quote_ts        timestamptz,
  source          text,
  broker          text,
  symbol          text,
  run_id          text
);
create index if not exists fills_symbol_ts_idx on public.fills (symbol, ts desc);
create index if not exists fills_order_idx on public.fills (client_order_id);
create index if not exists fills_run_idx on public.fills (run_id);

create table if not exists public.trade_explanations (
  id                 bigint generated always as identity primary key,
  client_order_id    text not null,
  strategy_id        text,
  hypothesis         text,
  signal_snapshot    jsonb,
  regime             text,
  rationale_text     text,
  target_weight      numeric,
  expected_hold_days numeric,
  ts                 timestamptz
);
create index if not exists trade_explanations_order_idx on public.trade_explanations (client_order_id);
create index if not exists trade_explanations_strategy_ts_idx on public.trade_explanations (strategy_id, ts desc);

create table if not exists public.positions (
  id             bigint generated always as identity primary key,
  ts             timestamptz not null,
  sleeve         text not null,               -- US | CA
  symbol         text not null,
  qty            numeric,
  avg_cost       numeric,
  last           numeric,
  market_value   numeric,
  unrealized_pnl numeric,
  strategy_id    text,                        -- null = the real broker position
  shadow         boolean not null default false,
  currency       text
);
create index if not exists positions_ts_idx on public.positions (ts desc);
create index if not exists positions_symbol_ts_idx on public.positions (symbol, ts desc);
create index if not exists positions_strategy_ts_idx on public.positions (strategy_id, ts desc);

create table if not exists public.equity_curve (
  id         bigint generated always as identity primary key,
  ts         timestamptz not null,
  scope      text not null,                   -- total | us | ca | strategy:<id>
  equity_usd numeric,
  equity_cad numeric,
  cash       numeric,
  exposure   numeric,
  alloc_usd  numeric,                         -- strategy scopes: capital allocated this run
  usdcad     numeric
);
create index if not exists equity_curve_scope_ts_idx on public.equity_curve (scope, ts);

create table if not exists public.sleeve_transfers (
  id               bigint generated always as identity primary key,
  ts               timestamptz not null,
  direction        text,                      -- USD->CAD | CAD->USD
  usd              numeric not null,
  fx_rate          numeric not null,          -- USDCAD (CAD per USD)
  fx_cost          numeric not null,          -- USD
  cad              numeric not null,
  norbert_cost_usd numeric,
  reserved_after   numeric,
  fx_source        text,
  run_id           text
);

create table if not exists public.risk_metrics (
  id                bigint generated always as identity primary key,
  ts                timestamptz not null,
  var_95            numeric,
  cvar_95           numeric,
  vol_ann           numeric,
  beta_spy          numeric,
  beta_xiu          numeric,
  max_dd            numeric,
  gross_exposure    numeric,
  sector_exposure   jsonb,
  limit_utilization jsonb
);
create index if not exists risk_metrics_ts_idx on public.risk_metrics (ts desc);

-- engine state that must survive between Actions runs (D-020)
create table if not exists public.virtual_books (
  strategy_id text not null,
  sleeve      text not null,
  state       jsonb not null,
  updated_at  timestamptz,
  primary key (strategy_id, sleeve)
);

create table if not exists public.sim_orders (
  client_order_id text primary key,
  state           jsonb not null,
  status          text,
  updated_at      timestamptz
);

-- ---- reports ------------------------------------------------------------------------------------
create table if not exists public.daily_reports (
  date       date primary key,
  markdown   text,
  metrics    jsonb,
  created_at timestamptz not null default now()
);

create table if not exists public.final_report (
  date       date primary key,
  markdown   text,
  metrics    jsonb,
  created_at timestamptz not null default now()
);

-- ---- lock it down -------------------------------------------------------------------------------
do $$
declare t text;
begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on table public.%I from anon, authenticated', t);
  end loop;
end $$;
revoke all on all sequences in schema public from anon, authenticated;
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
alter default privileges in schema public revoke all on functions from anon, authenticated;

-- ---- seed ---------------------------------------------------------------------------------------
insert into public.settings (key, value) values
  ('TRADING_ENABLED', 'true'::jsonb),
  ('test_start_date', '"2026-12-14"'::jsonb),
  ('test_trading_days', '5'::jsonb),
  ('sleeve_targets', '{"US": 0.70, "CA": 0.30}'::jsonb)
on conflict (key) do nothing;
