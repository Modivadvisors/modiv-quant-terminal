-- Original-research lab (D-053): every test ever run, and one exam sitting per finalist.
-- Append-only: rows can be added, never changed or deleted. Server-side access only.
create table if not exists public.research_trials (
  id          bigint generated always as identity primary key,
  uid         text not null unique,             -- content hash, so a re-sync never double-counts
  at          timestamptz not null default now(),
  who         text not null,
  name        text not null,
  hypothesis  text,
  result      jsonb not null
);
create index if not exists research_trials_at on public.research_trials (at desc);

create table if not exists public.research_exams (
  name        text primary key,                 -- one sitting per finalist, enforced here
  sha         text not null,
  at          timestamptz not null default now(),
  hypothesis  text,
  result      jsonb not null
);

create or replace function public.research_append_only() returns trigger language plpgsql set search_path = '' as $$
begin
  raise exception 'the research ledger is append-only';
end $$;
drop trigger if exists research_trials_append_only on public.research_trials;
create trigger research_trials_append_only before update or delete on public.research_trials
  for each row execute function public.research_append_only();
drop trigger if exists research_exams_append_only on public.research_exams;
create trigger research_exams_append_only before update or delete on public.research_exams
  for each row execute function public.research_append_only();

alter table public.research_trials enable row level security;
alter table public.research_exams enable row level security;
revoke all on public.research_trials, public.research_exams from anon, authenticated;
