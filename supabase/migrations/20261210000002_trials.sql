-- D-033: every research/lab trial, rejected ones included (multiple-testing audit trail), and the
-- genome hashes the strategy lab uses to avoid re-testing the same variant.
create table if not exists public.trials (
  trial_no      integer primary key,
  run_id        text,
  created_at    timestamptz not null default now(),
  origin        text,                 -- base | optuna | walkforward | genetic | ...
  family        text,
  grp           text,                 -- scoreboard group (family, or gen:<primitive group>)
  genome_hash   text,                 -- md5 of the genome, generated variants only
  is_sharpe     double precision,
  accepted      boolean,
  reject_reason text
);
create index if not exists trials_genome_hash_idx on public.trials (genome_hash) where genome_hash is not null;
create index if not exists trials_run_idx on public.trials (run_id);

alter table public.trials enable row level security;
revoke all on table public.trials from anon, authenticated;
