# Does the same caller break and recover?

**Development example, not a blind test.** This is one deliberately chosen
call in one revision, not general checker accuracy. HTTPX is not executed.
The synthetic signature edit tests static compatibility, not runtime behavior.

| Checker | Original | Required parameter | Default added | Misses | False alarms | Unsupported states |
| --- | --- | --- | --- | ---: | ---: | ---: |
| ploody resolver (a533a49) | unsupported | unsupported | unsupported | — | — | 3 |
| ploody integrated (565710b) | unsupported | unsupported | unsupported | — | — | 3 |
| ploody revised (f3c7c17) | unsupported | unsupported | unsupported | — | — | 3 |
| ploody main (d3f709d) | unsupported | unsupported | unsupported | — | — | 3 |
| mypy 1.20.2 | valid | detected | cleared | 0 | 0 | 0 |
| dmypy 1.20.2 | valid | detected | cleared | 0 | 0 | 0 |
| ty 1.5.0 | valid | detected | cleared | 0 | 0 | 0 |
| Pyright 1.1.414 | valid | detected | cleared | 0 | 0 | 0 |
| basedpyright 1.40.3 | valid | detected | cleared | 0 | 0 | 0 |
| Pyrefly 1.5.3 | valid | detected | cleared | 0 | 0 | 0 |

**Integrated recheck:** [separate results](integrated/results.json) and
[raw streams](integrated/raw.json) preserve the second run. The revised checker has
[its own results](revised/results.json) and [raw streams](revised/raw.json).
In both rechecks all nine
ploody probes and all reference diagnostics matched the resolver run.
Only the checkout ID and Pyright/basedpyright timing metadata changed.

**Post-update recheck:** [results](d3f709d/results.json) and
[raw streams](d3f709d/raw.json) for main at
`d3f709dfe292903816f377b8727d62c28dddd23a` (substitute this revision
in the reproduction command below). No changes in scores, diagnostic
counts or locations compared with the revised checker.

“Valid” and “cleared” refer **only** to the call, not a clean project.
Every participating reference still exited 1 after repair.
[Results](results.json) show total findings and changes in distinct
(file, line, rule, severity) locations vs original. Two new findings
outside the oracle persisted after repair:

* Warm dmypy added a `no-redef` error in unchanged `_client.py:298`
  that fresh mypy did not. This discrepancy is unadjudicated, not a pass.
* basedpyright warned that the new parameter is unused, as expected.

Other background findings include missing optional dependencies in mypy
and a return-type error at `_utils.py:88` in ty and Pyright.
[Raw evidence](raw.json) preserves [exit, stdout, stderr] per invocation
with the temporary checkout replaced by /HTTPX. Ploody probes use the
same format in results.json. Checker-provided timing metadata isn't scored.

**Oracle, not majority vote.** [HTTPX's unquote](https://github.com/encode/httpx/blob/26d48e0634e6ee9cdc0533996db289ce4b430177/httpx/_utils.py#L91)
originally accepts one string. The replay adds a second required parameter
`quote: str`, then gives it a default of `""`. These are synthetic edits,
not upstream revisions. The body stays intact. The
[DigestAuth caller](https://github.com/encode/httpx/blob/26d48e0634e6ee9cdc0533996db289ce4b430177/httpx/_auth.py#L240)
passes only `value` in every state; its file is checked byte-for-byte.
The [typing specification](https://github.com/python/typing/blob/8e4590e7487134ef2bc017906eb4afee26ae3602/docs/spec/callables.rst#L32-L37)
makes the presence of a default part of the signature. As illustrated by
[the one-argument call to a two-parameter callable](https://github.com/python/typing/blob/8e4590e7487134ef2bc017906eb4afee26ae3602/conformance/tests/callables_annotation.py#L22-L25),
only the middle state lacks a required argument.

**Scoring unit:** one error on the caller's line 240 in the broken state.
Map mypy/dmypy `call-arg`, ty/Pyrefly `missing-argument` and
Pyright/basedpyright `reportCallIssue` to that obligation. The broader
codes are specific enough here because there is one call on that line;
the raw messages also identify the omitted parameter. A missing match
is a miss. Wrong categories, duplicates and errors there in either valid
state are false alarms. Other lines, notes and warnings are not scored.
No wording match or checker consensus is required.

## Reproduce

Run `make httpx-replay` with the demo prerequisites, Python 3.12, uv,
Node.js (tested with 22.23.4) and network access. This checks the recorded
evidence offline, then runs the current checkout against the SHA-256
verified HTTPX archive and compares call-site scores, not background noise.
Set `HTTPX_RAW` to a new output path to save fresh streams.
To use the resolver candidate instead of the current checkout, run the
following. For the integrated recheck substitute
`565710bc13cef73b9cd28698b57e762dd9398258` or use
`f3c7c170dbc9f0565b1d3baada9802f381de4337` for the revised checker.
Choose a separate output path for each run:

```sh
git worktree add --detach .tools-resolver a533a49dc27194c1bd6954a57d32f08aa81a34d2
make -C .tools-resolver build
PLOODY_CHECK="$PWD/.tools-resolver/check" HTTPX_RAW="$PWD/repeat.json" make httpx-replay
git worktree remove .tools-resolver
```

The [runner](replay.py) passes the same two modules in the same directory
to each checker. It uses pinned Python packages including HTTPX core
dependencies, not all optional extras. mypy ignores project settings and
follows imports; dmypy starts cold and checks both edits in the same daemon.
Others run fresh processes. Pyrefly gets an empty config to avoid importing
mypy settings. Pyright and basedpyright use their own defaults.
Scopes, defaults and diagnostic counts are not interchangeable.

Ploody returned UNSUPPORTED (exit 3) for the joint CLI command and
each file separately. There is no project score. The original single-file
CLI also rejects multiple paths by design. A changed probe stops the
replay for review, not automatic credit. No speed comparison, held-out
result, mypy fixture credit or conformance suite credit is claimed.

Upstream notices: [HTTPX](../../licenses/HTTPX-LICENSE.md),
[python/typing](../../licenses/Typing-LICENSE.txt).
