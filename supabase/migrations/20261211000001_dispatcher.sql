-- Workflow dispatcher (D-037). GitHub's own `schedule:` trigger proved unreliable for this repo
-- (Dec 10–11: one scheduled run out of ~45 slots, 24 min late), so Postgres starts the workflows
-- instead: pg_cron fires on time and pg_net POSTs GitHub's "create a workflow dispatch event" API.
--
-- The GitHub token is a fine-grained PAT (this repo only, Actions: write), stored by Kai in Supabase
-- Vault under the name 'github_dispatch_token'. It is never in git. Without it the dispatcher does
-- nothing and records 'no_token'.
--
-- Times are UTC and mirror the workflow files. The engine itself still decides whether a market is
-- open, so a dispatch on a holiday or out of the test window exits within seconds.

create extension if not exists pg_cron;
create extension if not exists pg_net with schema extensions;  -- functions live in schema net either way

create schema if not exists ops;
revoke all on schema ops from public, anon, authenticated;

create table if not exists ops.dispatches (
  id bigint generated always as identity primary key,
  ts timestamptz not null default now(),
  workflow text not null,
  request_id bigint,          -- net._http_response.id (kept 6 h by pg_net)
  note text
);
revoke all on ops.dispatches from public, anon, authenticated;

create or replace function ops.dispatch_workflow(workflow text, inputs jsonb default '{}'::jsonb)
returns bigint
language plpgsql
set search_path = ''
as $$
declare
  tok text;
  rid bigint;
begin
  select decrypted_secret into tok
  from vault.decrypted_secrets
  where name = 'github_dispatch_token';

  if tok is null or tok = '' then
    insert into ops.dispatches (workflow, note) values (workflow, 'no_token');
    return null;
  end if;

  rid := net.http_post(
    url := 'https://api.github.com/repos/Modivadvisors/modiv-quant-terminal/actions/workflows/'
           || workflow || '/dispatches',
    body := jsonb_build_object('ref', 'main', 'inputs', inputs),
    headers := jsonb_build_object(
      'Authorization', 'Bearer ' || tok,
      'Accept', 'application/vnd.github+json',
      'X-GitHub-Api-Version', '2022-11-28',
      'User-Agent', 'mqt-dispatcher',
      'Content-Type', 'application/json'
    ),
    timeout_milliseconds := 10000
  );
  insert into ops.dispatches (workflow, request_id) values (workflow, rid);
  return rid;
end;
$$;
revoke all on function ops.dispatch_workflow(text, jsonb) from public, anon, authenticated;

-- Outcome of recent dispatches: 2xx = GitHub accepted it.
create or replace view ops.dispatch_status as
select d.ts, d.workflow, d.note, r.status_code, r.error_msg, left(r.content, 200) as content
from ops.dispatches d
left join net._http_response r on r.id = d.request_id
order by d.ts desc;
revoke all on ops.dispatch_status from public, anon, authenticated;

-- Schedules (UTC). cron.schedule with an existing name replaces that job.
select cron.schedule('mqt-trade',       '7,22,37,52 14-20 * * 1-5',        $$select ops.dispatch_workflow('trade.yml')$$);
select cron.schedule('mqt-trade-close', '7 21 * * 1-5',                    $$select ops.dispatch_workflow('trade.yml')$$);
select cron.schedule('mqt-research',    '13 22 * * 1-5',                   $$select ops.dispatch_workflow('research.yml')$$);
select cron.schedule('mqt-research-sat','13 15 * * 6',                     $$select ops.dispatch_workflow('research.yml', '{"deep": true}')$$);
select cron.schedule('mqt-lab',         '43 1,4,7,10,13,16,19 * * *',      $$select ops.dispatch_workflow('lab.yml')$$);

-- Keep ops.dispatches small.
select cron.schedule('mqt-dispatch-prune', '17 3 * * *',
  $$delete from ops.dispatches where ts < now() - interval '30 days'$$);
