# Sol repair report — round 3, 2026-12-23

## Gate status

**FAIL / incomplete.** The current offline suite passed three consecutive runs of **50/50** (0.959, 1.446, 1.291 s). This is not the full §8.1 acceptance matrix. No real service call or Neon/Astra measurement was made.

Round 3 first added `tests/test_round3.py`; the initial run had 10 failures and one error. Runtime changes then made those regressions green. `tests/test_session.py` and `tests/test_acceptance.py` now provide explicit `index: 0` in their fake choices. The deletion expectation in `tests/test_round2.py` follows the updated `Y=D` status.

| Finding | Current status | Evidence / remaining gap |
|---|---|---|
| B1 | Open | `output_dir` checks ancestor fds and walks parents by inode; bind alias to a descendant and mount-source identity still need a full fixture. |
| B2 | Open | Empty/malformed mountinfo fails closed, ambiguous `//` root rejected, root fd retained through session. Component mount and bind alias matrix still incomplete. |
| B3 | Open | Backup, env/config, service account names blocked by `test_names_and_content`; Git subject and full Unicode matrix remain. |
| B4 | Open | JSON `api_keys`, short Bearer, whitespace quoted value and short-read regression pass. Deleted Git blob and every channel still need tests. |
| B5 | Open | Recursive logical JSON key scan and key propagation into dispatch added; full raw/decoded retry and output channels remain untested. |
| B6 | Open | Git metadata walk now fails on error, special file and hardlink; index config nlink checked. Promisor and fd cwd evidence incomplete. |
| B7 | Open | Shared observer and full §8.1 matrix have not been built. |
| H1 | Closed for tested case | `test_home_fixture` mocks pwd to a private fixture. System-owned ancestors and sticky `/tmp` accepted while private leaf policy remains. |
| H2 | Open | Per-turn retry deadline and child group after leader exit are not fixed. |
| H3 | Open | Grep counts files and declared bytes before reading; NUL/partial and status scan cap remain. |
| H4 | Open | Context reservation and forced final below 8 KiB remain. |
| H5 | Open | `test_git_metadata_redirect_and_deletion` now expects `Y=D`; unrelated binary path and full diff state matrix remain. |
| H6 | Open | SIGTERM between link and callback remains. |
| H7 | Open | Strict integer index and stop tool-call shape tested; direct nested grep fd error fixed. Full envelope matrix remains. |
| H8 | Open | Scheme regex bounded and anchored; benchmark plus full positive DSN matrix remain. |
| M1 | Closed | Existing cursor regression passes. |
| M2 | Open | Fingerprint uses actual record path, line and text; cycle/overlap matrix remains. |
| M3 | Closed for tested case | Distinct headings and JSON call marker blocked by `test_envelope_final_and_grep`. |
| M4 | Open | Raw wire byte/status and complete audit fields remain. |
| M5 | Open | `LINE_TOO_LONG` still lacks line number. |
| L1 | Closed | Scorecard from round 2. |
| L2 | Closed | README now describes current timer, Git behavior and incomplete gate. |

The harness remains unsuitable for the real service. Tests use temporary fixtures and fake keys; no actual config, cookie or secret was read. No file under `~/gemini-web2api` was changed, no request was sent to port 18630, and the bridge repository was not committed.
