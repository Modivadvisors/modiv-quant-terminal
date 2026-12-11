-- D-033 lifecycle statuses (probation, cut, retired) were never added to the original check, so the
-- first nightly review that retired or cut a strategy failed (research run Dec 11, D-038). 'demoted'
-- stays allowed for older rows.
alter table public.strategy_status drop constraint if exists strategy_status_status_check;
alter table public.strategy_status add constraint strategy_status_status_check
  check (status in ('candidate', 'shadow', 'probation', 'live', 'cut', 'retired', 'demoted'));
