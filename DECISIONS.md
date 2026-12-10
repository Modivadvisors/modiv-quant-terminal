# DECISIONS.md

Deviations from `SPEC.md`, and choices the spec left open. Newest at the bottom.
Format: **D-NNN (date): decision.** Reason.

- **D-001 (2026-12-10): Repo named `modiv-quant-terminal`** (as SPEC §4.1/§6), not "Quant Project".
  Kai's chat said "Quant Project or something"; the spec name is more specific and matches the layout.
- **D-002 (2026-12-10): Repo created with the GitHub REST API** (`POST /user/repos`, private) instead of
  `gh repo create`, because GraphQL is unavailable from the Claude Code cloud session. Same result.
- **D-003 (2026-12-10): Starting capital is $100,000 USD, not $10,000.** Kai's instruction. That is also
  Alpaca's default paper balance, so no reset is needed. The ±1% first-run equity check uses $100k.
  SPEC.md is left verbatim; `engine/config.yaml` (`capital.starting_usd`) is the source of truth.
  Side effects: whole-share sizing is much less lumpy, and the verdict's capacity section starts at $100k.
- **D-004 (2026-12-10): Supabase project `modiv-quant` was created through the Supabase connector**
  (ref `yjrjlzoaxiaxugpqlidv`, region ca-central-1, free plan).
- **D-005 (2026-12-10): GitHub Actions secrets must be entered by Kai in the GitHub UI.** The cloud
  session's proxy blocks the Actions secrets/variables API, and the Supabase connector can't read the
  service-role key. Everything else (reading runs, dispatching workflows) is driven from the session.
- **D-006 (2026-12-10): Vercel has no GitHub connection** (no Git namespaces on the account), so the
  dashboard is deployed from the session through the Vercel connector rather than by Git push.
  Kai can connect GitHub to Vercel later to get auto-deploys.
- **D-007 (2026-12-10): A dedicated cloud environment `modiv-quant-terminal`** allowlists FRED, Alpaca
  (paper + data), Yahoo Finance, BoC Valet and the Supabase project, so engine code can be tested
  against real data from Claude Code sessions.
