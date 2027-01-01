# geminiweb2api read-only harness

Python 3.11+ standard library, Linux/WSL. The single runtime is `harness.py`.

```sh
python3 -I harness.py --worktree /path/to/approved/checkout --spec /path/to/task.md --model gemini-deeper-analysis --effort high --output /path/to/new/plan.md
python3 -I -m unittest discover -s tests
```

The harness only connects to fixed `127.0.0.1:18630` after local input validation. It reads the API key from the trusted config under the UID home directory at run time. The selected checkout must be authorized for upstream sharing. Output and JSONL log must be in an existing private directory outside that checkout; each output basename must be new. No tool writes to the checkout. Six tools are exposed: list, read, grep, git_status, git_diff, git_log.

Every mode shares 128 KiB per POST, 2 MiB aggregate POST, 256 KiB response and 512 KiB per file. Exit codes: 0 published; 2 input/config/I/O; 3 HTTP/protocol/model; 4 timeout/budget/stall/final; 5 safety; 130 interrupt. The JSONL contains event metadata only.

## Modes

`--mode` selects the output. Without it the harness writes a plan.

| | plan | implement | review | content |
|---|---:|---:|---:|---:|
| Tool turns | 16 | 16 | 16 | 12 |
| Calls | 32 | 32 | 32 | 24 |
| Session (s) | 900 | 1500 | 900 | 600 |
| Spec (bytes) | 32768 | 49152 | 65536 | 32768 |
| Final (bytes) | 49152 | 98304 | 49152 | 65536 |
| Turn that may be final, deep+high (s) | 240 | 480 | 240 | 240 |
| Turn that may be final, other (s) | 180 | 240 | 180 | 180 |
| File read required before final | yes | yes | yes | no |

Plan finals need a title and non-empty implementation, test and acceptance headings. Implement finals are a unified diff. Review and content finals only need to be non-empty, within size and not a tool-call echo; state any stricter format in the spec, and use a contract to enforce headings.

### Spec contract

Optional. It must start at the first byte of the spec:

```text
<!-- harness-contract
{"mode":"review","sections":["Kết luận","Phát hiện"],"max_bytes":16384}
-->
Task text...
```

| Field | Type | Meaning |
|---|---|---|
| `mode` | one of the four | Used when `--mode` is absent. A different `--mode` is `SPEC_INVALID` |
| `sections` | 1-12 strings, 80 characters each | Required headings with content; replaces the plan labels. Not allowed with implement |
| `max_bytes` | 1024 to the mode ceiling | Can only tighten |
| `evidence` | bool | Whether a file read is required. `false` is refused for implement |
| `tools` | `"auto"` or `"none"` | `none` sends one request without tools. Needs `context` when the mode requires evidence |
| `context` | 1-16 paths | Files the harness reads under the worktree, screens, and puts in the first request |

A `context` file that is missing, refused, or too large for one request is `SPEC_INVALID` before any HTTP. Nothing is truncated; the log gives only the position of the path.

Unknown fields, wrong types and duplicate keys are `SPEC_INVALID` before any HTTP. The block is removed before the spec is sent, so describe the headings in the task text too. A contract changes the output format only, never tools, secret screening or mode ceilings. `<!-- verified-excerpts -->` may follow the contract directly.

Content example, run with `--mode content`:

```text
Viết bài giới thiệu Helium, khoảng 300 từ, tiếng Việt, giọng thân thiện.
```

Review example:

```text
<!-- harness-contract
{"mode":"review","sections":["Kết luận","Phát hiện"]}
-->
Review src/audit.rs. Trả hai mục "## Kết luận" và "## Phát hiện".
```

## Recoverable errors

- Up to 8 calls of a batch run (32 are accepted, the model is told what did not run). Text next to calls is dropped; bad or repeated call IDs are replaced; arguments over 4096 bytes return `BAD_ARGS`.
- An unreadable response (shape, finish reason, call name) is retried with a fixed prompt, at most twice per session. A wrong model or invalid JSON stops at once.
- A rejected final is sent back with the reason, at most twice; an identical repeat stops the session.
- `DENIED` is counted per file and stops the session at six files. `BAD_ARGS` and `UNKNOWN_TOOL` stop it after five in a row or eight in total. Other tool errors do not count.

`--debug-raw` (off by default) writes the first rejected response to `<output>.raw.json`, mode 0600, only if it passes the secret screen. It contains model text; delete it after diagnosis. The log records `raw` as `SAVED` or `BLOCKED`.

## Fallback without tools

When the tool loop breaks (`PROTOCOL` after its repairs, `TOOL_ERRORS`, `STALLED`, `LIMIT`, `CONTEXT_LIMIT`, or HTTP 502 on a request with tools), the harness sends one new conversation without tools: the spec plus the evidence already read. When space runs out, `context` files are kept first, then the newest reads; the prompt states how many items were dropped and how many files were `DENIED`. It happens at most once, only with 60 s or more left, and, when the mode requires evidence, only if some was read and at least one item fits. It never follows `SENSITIVE_DATA`, `AUTH_FAILED`, a wrong model, `TIMEOUT`, 429/503 or `INVALID_FINAL`. If the model answers that turn with tool calls, the original error stands.

**A fallback result still exits 0 and may rest on partial evidence.** Check `fallback` in the `end` log event (`null` for a full run) before relying on the output, especially for reviews.

## Dispatching implementation tasks

Use `--mode implement` for a unified diff. The system prompt requires a `read` of each existing edit target (`~`) in addition to the reference files listed in the task. Removed lines and context must match the checkout even when the task describes a different placeholder. These are model instructions. Check the paths against the allowlist and run `git apply --check` on the same checkout before applying the diff.

For a self-contained edit, put `<!-- verified-excerpts -->` on the first line and one `Allowlist: ~relative/path.rs` line in the instructions. End the spec with one or more fenced excerpts. Each opening fence has three backticks followed by a language and a one-based inclusive range such as `rust L20-L35`. Put only whitespace between blocks. The harness screens the entire target locally and matches every excerpt exactly, including indentation and final LF, before contacting the service. A mismatch stops the session with `SPEC_INVALID`. Verified excerpts supply first-turn evidence and disable model tools for that session.

Turns before evidence have a 120 s limit. After a nonempty read or a Git diff hunk (or from the first turn when the mode needs no evidence), a turn may take the mode limit from the table above, including retries and tools. The response determines whether the turn is final, so a further tool turn can also use that time. The session deadline of the mode still wins. Scripts that assumed 900 s for implement runs must raise their own timeout. A sent POST that times out may still be running upstream. Waiting longer avoids replaying it and potentially consuming quota twice. Only connection failures before sending and HTTP 429/503 can be retried, once per request and twice per session in total.

For a pool of three available accounts, schedule at most **three concurrent sessions** across dispatchers. Start with two for long high-effort diffs and queue the rest. This is a scheduling recommendation, not a measured capacity or an enforced limit. The harness cannot see account assignment or queue time. A timeout alone cannot establish pool contention. Use a fresh output name for each attempt, including after a timeout that left only a JSONL log.

## Offline acceptance

The 2026-12-23 §8.1 suite passed **99/99 tests in three consecutive runs**. See [ASTRA-FIX-REPORT.md](../geminiweb2api-harness-work/ASTRA-FIX-REPORT.md) for the tested revision, per-finding evidence and limitations. The CLI does not run this gate automatically. Live Neon/Astra evaluation is still pending. Wait for owner authorization before running against the service.

Tests use disposable checkouts, synthetic credentials and fake HTTP. Fixtures set `umask 0022` themselves, so the result does not depend on the calling shell. The harness still refuses group- or world-writable output and API configuration directories. The slow-drip test streams HTTP through an ephemeral loopback port or a local pipe if binding is denied. Bind-mount cases simulate mountinfo and directory identity at the OS boundary. In restricted sandboxes the fixtures model a root-owned `/tmp` on the root filesystem.

## Operating constraints

- Use absolute paths, a non-root UID and a stable, approved checkout. Root and output must stay on the mount covering /, with no nested mounts under the checkout. Concurrent hostile writers or remounts are outside the threat model.
- Git supports an internal `.git` directory or a registered linked worktree. The linked checkout's `.git` file must point to `<main>/.git/worktrees/<id>`. Its `commondir` must resolve to that same `<main>/.git` and its `gitdir` must point back to the checkout's `.git` file. Use a stable, approved shared repository. Git metadata must belong to the current UID and must never be writable by others. Group writes are allowed only when the metadata GID matches the process effective GID. All members of that group must be trusted.
- Local clones may share hardlinks for content-addressed loose objects and matching Git pack files (`.pack` and `.idx`) in the common object store. The same device, owner and write restrictions apply. Diffs read blobs by object ID through `git cat-file` and screen their contents for secrets. Other inspected Git files, including refs, config, the worktree index and registration files, must have a single link.
- Git validates the shared config, object store, refs and active worktree metadata before each read. It skips sibling worktrees, hooks and unrelated directory trees. Unsupported helpers, config includes, alternate object stores, shallow and partial clones disable Git access. A partial status cannot establish a clean checkout.
- A `GIT_UNAVAILABLE` tool result reports the failed check in `error.reason`. The possible values are `WORKTREE_LAYOUT` (directory or link validation), `METADATA_POLICY` (metadata inspection), `CONFIG_POLICY` (local config) and `GIT_READ` (command or output failure). Paths, config values and Git stderr stay private.
- Deadlines apply to the session, each turn including retries, and individual tools. Git output is capped at 2 MiB per command. Context is reserved for pending tool results and the final reminder.
- Labels such as `password`, `token` or `key` deny a whole file when a value may follow them. In source files (`.py .js .jsx .ts .tsx .go .rs .java .kt`) types, calls, variables, comparisons, placeholders, label-only strings, interface text and name-shaped `key` literals pass; other quoted literals, comments and split literals stay denied. Obvious fakes such as `"fake-token-123"` pass only in test paths. In a diff each hunk is judged alone, so a value may stay open where its hunk ends; Markdown and translation catalogs follow their own rules there too. Specs accept documented placeholders, `key: dotted.name`, `token => 401`, token counts and code in backticks or fences without literals. In test paths, words that call themselves a token (`"guest-ok-token"`) and one or two characters also pass, never for passwords. Config, data, shell, SQL, HTML and other prose keep the strict rule. The token-format, `Bearer`/`Basic`, DSN, private-key and session-key rules ignore the file type and see every request in full, so a file containing `Bearer ${token}` is still denied.
- Content screening is heuristic. Tokens split across lines or string concatenation are joined before matching, but split labels (`"tok" + "en=..."`), split prefixes, all-letter split tokens, base64 and unlabelled secrets can evade detection. In source files, a word-like literal can also pass as a name: `key: "dragon"`, or `password: get("dragon")`. A secret shaped like a field path ending in `.key` is allowed. Use only material approved for upstream sharing.
- If stderr reports PUBLISHED, inspect the existing plan before retrying. An error after linking can leave a complete plan at the requested destination.
