-- Strategy votes are weighted (D-057, Kai): PM 2, quant 2, the other four members 1 each; 5 of 8 to pass.
-- The idea book (council_pitches) keeps its one-member-one-vote rule, 3 of 5.
alter table public.board_decisions drop constraint if exists board_decisions_votes_for_check;
alter table public.board_decisions add constraint board_decisions_votes_for_check check (votes_for between 0 and 8);
alter table public.board_decisions drop constraint if exists board_approved_needs_majority;
alter table public.board_decisions add constraint board_approved_needs_majority
  check (status not in ('approved', 'applied') or votes_for >= 5);
