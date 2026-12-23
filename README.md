# geminiweb2api read-only harness

Python 3.11+ standard library, Linux/WSL. The single runtime is `harness.py`.

```sh
python3 -I harness.py --worktree /path/to/approved/checkout --spec /path/to/task.md --model gemini-deeper-analysis --effort high --output /path/to/new/plan.md
python3 -I -m unittest discover -s tests
```

The harness only connects to fixed `127.0.0.1:18630` after local input validation. It reads the API key from the trusted config under the UID home directory at run time. The selected checkout must be authorized for upstream sharing. Output and JSONL log must be in an existing private directory outside that checkout; each output basename must be new. No tool writes to the checkout. Six tools are exposed: list, read, grep, git_status, git_diff, git_log.

Limits: 16 turns, 32 calls, 900 seconds, 128 KiB per POST, 1.25 MiB aggregate POST, 256 KiB response, 512 KiB file. Exit codes: 0 published; 2 input/config/I/O; 3 HTTP/protocol/model; 4 timeout/budget/stall/final; 5 safety; 130 interrupt. The JSONL contains event metadata only.

## Offline acceptance

The 2026-12-23 §8.1 suite passed **99/99 tests in three consecutive runs**. See [ASTRA-FIX-REPORT.md](../geminiweb2api-harness-work/ASTRA-FIX-REPORT.md) for the tested revision, per-finding evidence and limitations. The CLI does not run this gate automatically. Live Neon/Astra evaluation is still pending. Wait for owner authorization before running against the service.

Tests use disposable checkouts, synthetic credentials and fake HTTP. The slow-drip test uses an ephemeral local port. Bind-mount cases simulate mountinfo and directory identity at the OS boundary.

## Operating constraints

- Use absolute paths, a non-root UID and a stable, approved checkout. Root and output must stay on the mount covering /, with no nested mounts under the checkout. Concurrent hostile writers or remounts are outside the threat model.
- Git requires an independent checkout with an internal .git directory and supported local configuration. Redirects, unsupported helpers, unsafe metadata and unverifiable stores disable Git access. A partial status cannot establish a clean checkout.
- Deadlines apply to the session, each turn including retries, and individual tools. Git output is capped at 2 MiB per command. Context is reserved for pending tool results and the final reminder.
- Content screening is heuristic. Unlabelled, split or encoded secrets can evade detection. Use only material approved for upstream sharing.
- If stderr reports PUBLISHED, inspect the existing plan before retrying. An error after linking can leave a complete plan at the requested destination.
