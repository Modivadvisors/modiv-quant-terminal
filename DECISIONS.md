# DECISIONS.md

Deviations from `SPEC.md`, and choices the spec left open. Newest at the bottom.
Format: **D-NNN (date): decision.** Reason.

- **D-001 (2026-12-10): Repo named `modiv-quant-terminal`** (as SPEC §4.1/§6), not "Quant Project".
  Kai's chat said "Quant Project or something"; the spec name is more specific and matches the layout.
- **D-002 (2026-12-10): Repo created with the GitHub REST API** (`POST /user/repos`, private) instead of
  `gh repo create`, because GraphQL is unavailable from the Claude Code cloud session. Same result.
