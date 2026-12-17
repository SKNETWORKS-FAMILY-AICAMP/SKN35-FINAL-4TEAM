# Role 4 connection fixes — 2026-12-17

## Review fixes and verification

- Runner expired submission (HTTP 410): archive the signed outbox as `*.expired.json` and exit with the rejection; a subsequent invocation can lease new work. Temporary errors retain the active outbox, and accepted replay behavior is unchanged. Two new regression cases reproduced the bug before the fix. User confirmed 21 Runner tests passed on native PowerShell.
- Local API diagnostic: apply the same exact-key echo check to local HTTP and external HTTPS before output/version enters the report. Eight new cases reproduced direct/nested value, nested field-name and version disclosure; all 82 combined API/Runner cases subsequently passed. The check is not a general secret scanner and does not detect transformed credentials.
- Report: group by required `.read` capabilities across services rather than GitHub only; derive candidate/source counts from graded trials in the selected grading run. Display source counts and the Runner measurement caveat via existing report `premises` (JSON and existing screen/PDF rendering). No schema or historic report rewrite. User confirmed 39 report/contract/DB tests passed; Ruff passed on changed report files.
- API diagnostic screen navigation: ran the existing isolated Playwright registration-to-diagnostic test on desktop Chrome and iPhone 13 emulation on this working copy. Both cases reported OK, including navigation, mocked report rendering and JSON download. No navigation bug reproduced; no frontend production change. The Playwright web-server teardown did not return after both cases completed; all three configured listen ports (13031, 18011, 18012) had closed, and the hung command was interrupted. Do not claim a clean suite exit or an eight-case rerun here.
- Team-provided `repro_connect_1217.py` executed against this working copy using its fake key and mocked responses: both issues reported fixed (exit 0); the Runner call sequence was submit then lease. No real key/model/DB or external call was used.

All fixes remain on the local working copy until the next commit/publish step. Test counts overlap; do not sum them as unique tests.
