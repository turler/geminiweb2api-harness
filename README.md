# geminiweb2api read-only harness

Python 3.11+ standard library, Linux/WSL. The single runtime is `harness.py`.

```sh
python3 -I harness.py --worktree /path/to/approved/checkout --spec /path/to/task.md --model gemini-deeper-analysis --effort high --output /path/to/new/plan.md
python3 -I -m unittest discover -s tests
```

The harness only connects to fixed `127.0.0.1:18630` after local input validation. It reads the API key from the trusted config under the UID home directory at run time. The selected checkout must be authorized for upstream sharing. Output and JSONL log must be in an existing private directory outside that checkout; each output basename must be new. No tool writes to the checkout. Six tools are exposed: list, read, grep, git_status, git_diff, git_log.

Limits: 16 turns, 32 calls, 900 seconds, 128 KiB per POST, 1.25 MiB aggregate POST, 256 KiB response, 512 KiB file. Exit codes: 0 published; 2 input/config/I/O; 3 HTTP/protocol/model; 4 timeout/budget/stall/final; 5 safety; 130 interrupt. The JSONL contains event metadata only.

## Dispatching implementation tasks

Use `--mode implement` for a unified diff. The system prompt requires a `read` of each existing edit target (`~`) in addition to the reference files listed in the task. Removed lines and context must match the checkout even when the task describes a different placeholder. These are model instructions. Check the paths against the allowlist and run `git apply --check` on the same checkout before applying the diff.

For a self-contained edit, put `<!-- verified-excerpts -->` on the first line and one `Allowlist: ~relative/path.rs` line in the instructions. End the spec with one or more fenced excerpts. Each opening fence has three backticks followed by a language and a one-based inclusive range such as `rust L20-L35`. Put only whitespace between blocks. The harness screens the entire target locally and matches every excerpt exactly, including indentation and final LF, before contacting the service. A mismatch stops the session with `SPEC_INVALID`. Verified excerpts supply first-turn evidence and disable model tools for that session.

Plan turns and implementation turns before evidence have a 120 s limit. After a nonempty read or a Git diff hunk, an implementation turn may take up to 480 s for `gemini-deeper-analysis` with high effort and 240 s for other profiles, including retries and tools. The response determines whether the turn is final, so a further tool turn can also use that time. The 900 s session deadline still wins. A sent POST that times out may still be running upstream. Waiting longer avoids replaying it and potentially consuming quota twice. Only connection failures before sending and HTTP 429/503 can be retried, once per request and twice per session in total.

For a pool of three available accounts, schedule at most **three concurrent sessions** across dispatchers. Start with two for long high-effort diffs and queue the rest. This is a scheduling recommendation, not a measured capacity or an enforced limit. The harness cannot see account assignment or queue time. A timeout alone cannot establish pool contention. Use a fresh output name for each attempt, including after a timeout that left only a JSONL log.

## Offline acceptance

The 2026-12-23 §8.1 suite passed **99/99 tests in three consecutive runs**. See [ASTRA-FIX-REPORT.md](../geminiweb2api-harness-work/ASTRA-FIX-REPORT.md) for the tested revision, per-finding evidence and limitations. The CLI does not run this gate automatically. Live Neon/Astra evaluation is still pending. Wait for owner authorization before running against the service.

Tests use disposable checkouts, synthetic credentials and fake HTTP. The slow-drip test streams HTTP through an ephemeral loopback port or a local pipe if binding is denied. Bind-mount cases simulate mountinfo and directory identity at the OS boundary. In restricted sandboxes the fixtures model a root-owned `/tmp` on the root filesystem.

## Operating constraints

- Use absolute paths, a non-root UID and a stable, approved checkout. Root and output must stay on the mount covering /, with no nested mounts under the checkout. Concurrent hostile writers or remounts are outside the threat model.
- Git requires an independent checkout with an internal .git directory and supported local configuration. Redirects, unsupported helpers, unsafe metadata and unverifiable stores disable Git access. A partial status cannot establish a clean checkout.
- Deadlines apply to the session, each turn including retries, and individual tools. Git output is capped at 2 MiB per command. Context is reserved for pending tool results and the final reminder.
- Content screening is heuristic. Unlabelled, split or encoded secrets can evade detection. Use only material approved for upstream sharing.
- If stderr reports PUBLISHED, inspect the existing plan before retrying. An error after linking can leave a complete plan at the requested destination.
