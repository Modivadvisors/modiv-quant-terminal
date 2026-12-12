-- D-044: PM 'add' rows may be short (negative weight) for a long/short strategy while US shorting is on.
-- The size cap is unchanged (|weight| ≤ 2% of the book); the engine checks the stop is on the losing side
-- (below the price for a long, above it for a short) and that the strategy may short.
alter table public.pm_actions drop constraint if exists pm_actions_weight_check;
alter table public.pm_actions add constraint pm_actions_weight_check
  check (weight is null or (weight <> 0 and abs(weight) <= 0.02));
