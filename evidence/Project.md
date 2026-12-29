# Packaging #853: did each checker see the edit?

**Development example, not a blind test.** We knew the expected changes
before writing the benchmark. ploody still cannot check this project.
These results say nothing about speed or accuracy on unseen projects.

The [public patch](https://github.com/pypa/packaging/pull/853) changes
metadata, tags and version. The benchmark copies only the package from the
two checksum-pinned [pilot revisions](Replay.md), not the tooling changes.
All checks target the same 16 Python files on Linux with Python 3.12 defaults.
The compiled mypy 1.20.2 wheel corresponds to
[145a062](https://github.com/python/mypy/commit/145a062651b5f9996b75ef32b7040bd2e885ed82).

| Checker | Parent | Patch | Revert | Comparison |
|---|---:|---:|---:|---|
| mypy and dmypy | 5 | 1 | 5 | Exact errors and notes per file |
| ty 0.0.32 | 7 | 4 | 7 | 3, 1, 3 shared issues |
| ploody | unsupported | unsupported | unsupported | 0/16 individual files; project exits 3 |

**Why ty has no timing row.** Compare issues, not messages. At the parent
and revert, both tools flag the missing `_manylinux` import and the two
payload assignments. Only mypy reports the `ExceptionGroup` redefinition
and the `get_payload` overload failure. On the very same line (437), ty
objects to the argument passed to `list.append` instead. That finding
persists at line 439 after the patch, which suppresses mypy's overload
error. ty also flags deletion of a TypedDict key, an `ExceptionGroup`
constructor argument (before and after revert only), and `platform.ios_ver`.
The missing import is the only shared finding on the patch. These are
reviewed differences for this replay, not a classification of false positives.
Neither ty nor ploody produces equivalent results; neither earns speed credit.

## Equivalent work

dmypy had lower wall time in 12/30 cold pairs, 30/30 edits and 30/30
reverts. Its resident server alone had higher peak RSS than the CLI.
Each cell below is median / p95, nearest rank (15th and 29th of 30).

| State | Tool | Wall ms | CPU ms | CLI or server peak KiB | Client peak KiB |
|---|---|---:|---:|---:|---:|
| Cold | mypy | 1376 / 1935 | 1370 / 1920 | 105600 / 105752 | — |
| Cold | dmypy | 1396 / 1836 | 1380 / 1810 | 108352 / 108448 | 32836 / 32964 |
| Edit | mypy | 332 / 444 | 320 / 430 | 85076 / 85096 | — |
| Edit | dmypy | 213 / 326 | 200 / 310 | 110300 / 110380 | 32836 / 32840 |
| Revert | mypy | 332 / 555 | 320 / 540 | 85324 / 85344 | — |
| Revert | dmypy | 198 / 307 | 190 / 300 | 112096 / 112204 | 32836 / 32840 |

See [raw pairs and diagnostics](project.json). Each of 30 trials starts
in a new directory with empty checker caches and a new foreground daemon.
Cold includes daemon startup and its first client check, **not** eviction
of OS page caches. Edit and revert reuse that trial's caches and server.
Only changed files are rewritten, with distinct integer timestamps, outside
the timer. The first checker alternates by trial, starting with dmypy.
All processes inherit affinity to one logical CPU on a shared VM.

Before timing, uncached mypy must reproduce the frozen diagnostics in all
three states. Each measured result must match its fresh state, including
exit status, stderr and ordered lines within files (not global file order).
ty and ploody also run untimed at each step against their own fresh results.
No samples are printed on a mismatch. A changed ploody project support
marker requires review before enabling timing. The file list and supported
subset in the JSON cover every probe: a file outside the subset must return
exit 3, empty stdout and `UNSUPPORTED` on stderr. See also the
[pilot per-file outputs](raw.json), verified separately by `make challenge`.

Wall time includes GNU time and CLI/client launch through exit. CPU is user
plus system time (GNU time for CLI/client plus Linux /proc server tick deltas;
roughly 10 ms resolution). Memory is process peak RSS: GNU time for CLI and
client, Linux VmHWM for the resident server **since startup**, not incremental
allocation. Client and server peaks are separate, not a simultaneous total.

## Repeat

From the repository root with the demo prerequisites, GNU time, Linux /proc
and uv:

```sh
make build
uv run --no-project --python 3.12 --with mypy==1.20.2 --with mypy-extensions==1.1.0 \
  --with pathspec==1.0.0 --with librt==0.8.0 --with typing-extensions==4.15.0 \
  --with ty==0.0.32 python evidence/project.py > repeat.json
```

Append `--pairs 2` after the script name for a smoke run. The offline
regression tests run under `make test`.

## Revised checker: diagnostics only

The [revised checker](https://github.com/abhirupghosh/ploody/commit/f3c7c170dbc9f0565b1d3baada9802f381de4337)
accepts multiple roots, but still returned exit 3 and `UNSUPPORTED` for
all 16 files individually and for the explicit 16-file project on parent,
patch and revert. [Separate raw evidence](revised.json) includes every
probe and fresh mypy and ty diagnostics, unchanged from the original run.
No timings were collected for this follow-up.

Build a fresh detached checkout, then run the same pinned uv command as
above with `--diagnostics-only ../ploody-revised` after the script name,
redirecting to `repeat.json`:

```sh
git worktree add --detach ../ploody-revised f3c7c170dbc9f0565b1d3baada9802f381de4337
make -C ../ploody-revised build
```
