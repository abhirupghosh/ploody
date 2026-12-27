# Packaging #853: four fewer errors does not mean the same four

**Development example, not a blind test.** We knew [mypy’s results](raw.json)
before this comparison. Pyright, basedpyright and explicitly configured
Pyrefly each report four fewer errors after the edit, just like mypy.
Only **two** of mypy’s five parent problems clearly match across those
runs. Unconfigured Pyrefly reports none. These are differences from a
reference, not false-positive labels or an accuracy ranking.

| CLI (Python 3.12 target) | Parent errors | Patch | Revert | Warnings per state | Exit each time |
|---|---:|---:|---:|---:|---:|
| mypy 1.20.2 (existing reference) | 5 | 1 | 5 | — | 1 |
| Pyright 1.1.414 | 28 | 24 | 28 | 0 | 1 |
| basedpyright 1.40.3 | 38 | 34 | 38 | 293 | 1 |
| Pyrefly 1.5.3, no preset flag | 0 | 0 | 0 | 0 | 0 |
| Pyrefly 1.5.3, `--preset default` | 16 | 12 | 16 | 5 | 1 |

All competitor runs report 16 files/modules. The two Pyrefly invocations
are separate observations, not interchangeable defaults. We added the
explicit preset after seeing the unconfigured result. Both report 5 → 6 → 5
suppressed diagnostics, not included in errors. basedpyright is based on
Pyright 1.1.414, not an independent vote on correctness.

## What matched?

This is a manual review of the [full error messages](competitors.json),
not a match by line number or change in totals. Lines refer to the parent
and revert in `src/packaging/metadata.py` unless otherwise noted.
Unconfigured Pyrefly misses all five reference findings; below, Pyrefly
means the explicit preset.

| mypy finding | What the other tools reported |
|---|---|
| Payload assigned to `str`, 225 | Same assignment and target type in all three. Different union rendering and diagnostic codes. |
| Payload assigned to `bytes`, 230 | Same problem in all three. Both assignment errors disappear with the patch’s new type assertions. |
| `ExceptionGroup` redefined, 31 | None reports redefinition. Both Pyrights flag a related incompatible assignment at 28; basedpyright also flags a missing super call at 41. Pyrefly flags a constructor argument at 779. These disappear with the version guard; they are not just rewordings. |
| No matching `get_payload` overload, 437 | All three object to passing the **result** to `append`, not to the overload. The patch adds `# type: ignore[call-overload]`, not a type fix. Pyright and Pyrefly stop reporting the argument; basedpyright still reports it at 439. |
| Missing `_manylinux` import, `_manylinux.py:188` | None reports mypy’s missing module in any state. basedpyright flags an implicit relative import at the same site. Both Pyrights report four unknown attributes downstream. Pyrefly reports neither. |

The import is mypy’s only remaining error on the patch, so none matches
that state. Extras include marker attribute errors and possibly unbound
names. Warnings are separate from errors. **No speed comparison:** none
does equivalent diagnostic work, and [ploody’s unsupported files](Replay.md)
are not successful checks. This says nothing about unseen projects.

## Reproduce

Linux x86-64, curl, uv (tested with 0.12.23), Node.js 22.23.4 and network
access. From the repository root:

```sh
python3.12 evidence/test_competitors.py  # offline
out=$(mktemp -d)
uv run --python 3.12.13 evidence/competitors.py --raw-dir "$out/raw" > "$out/results.json"
diff -u evidence/competitors.json "$out/results.json"
```

The [script](competitors.py) pins the Python distributions and uses the
[challenge downloader](challenge.py) to verify both [public snapshots](Replay.md).
It copies only the source package, not upstream tooling or config. In one
temporary tree it checks the parent, replaces metadata, tags and version
with the [patch](https://github.com/pypa/packaging/pull/853), then restores
the parent files and runs again. Every check is a new process on
`src/packaging`. No upstream Python is executed.

The optional new raw directory gets each command, exit, stdout and stderr
(including local paths and tool timings; inspect before sharing). The
checked-in JSON keeps every error message, rule and one-based start,
sorted by relative path and location, plus status and counts. It excludes
warning text, end ranges and volatile process details. A different revert,
incomplete file count or inconsistent exit fails the replay. Use the diff
to check for other changes; do not silently refresh the baseline.
