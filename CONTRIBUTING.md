# Contributing to ploody

Start with the [demo and CLI examples](README.md#try-it-from-source). Run the
commands below from the repository root. No benchmark is needed to report a bug.

## Report a small example

[Open an issue](https://github.com/abhirupghosh/ploody/issues/new) with a minimal
public `.py` file you can share. Include your `git rev-parse HEAD`, platform,
command, stdout, stderr and exit code. Explain what you expected. For a mypy
comparison, include its version, flags, configuration and output. Remove private
code, paths and data.

A useful first contribution is a pair of examples like [clean.py](examples/clean.py)
and [demo.py](examples/demo.py): change just one assignment or argument so one
version should pass and the other should fail. If a file returns `UNSUPPORTED`,
reduce it until you can point to the construct that triggers it.

## Test a checker change

Read the [checker dependency rules](README.md#changing-the-checker) before
introducing a new cross-file call. Run `make boundaries` to check the graph
without running the full suite.

1. Add a failing case in [checker/tests.blood](checker/tests.blood). For a
   diagnostic, assert the exact location, message, code and order. For a new
   rule, test both clean and invalid inputs and a nearby unsupported case.
2. Follow the input from [the CLI](checker/main.blood) through
   [project resolution](checker/project.blood), the
   [lexer](checker/lexer.blood), [declarations](checker/declarations.blood),
   [expressions](checker/expressions.blood) and [statements](checker/statements.blood).
   Reject unhandled constructs rather than skipping them or returning partial
   diagnostics. Don't call mypy from the checker or look up fixtures.
3. Run `make test` (on Ubuntu 24.04, add `sudo apt-get install python3.12`).
   For a CLI change, extend [smoke.sh](smoke.sh) to check both streams and
   the exit status. Run `make challenge` for changes affecting project probes.
4. In your PR, show the before/after behavior, commands run and remaining
   limitations. Explain any baseline differences; don't overwrite the evidence
   just to make a check pass.

## Inspect a score difference

After `make build`, this part works offline with CPython 3.12's standard library:

```sh
python3.12 harness/score.py ./check --seed 3778c234 > replay.json
cmp score.json replay.json
```

No output from `cmp` and exit 0 mean a byte-for-byte match. If it differs,
run `diff -u score.json replay.json` and find the affected case by name in
[harness/cases.json](harness/cases.json). The seed fixes the generated names
in six controls, separate from the 46 cases in one upstream basic test file.

An exact match requires a positive marker, the right exit status and ordered
output (including notes) in **both** modes: `--fixture` (line-only fixture format, Python 3.9
target) and `--cli` (columns and codes, 3.12 target). Unsupported inputs and
unverified cache cases earn no credit. See [checker options](README.md#checker-options)
for flags. The checker does not cache results.
See the [harness guide](harness/README.md) for fixture regeneration and the
separate benchmark protocols.

## Replay a real change

Packaging and HTTPX are development examples. Do not present either as a
blind evaluation. Keep unsupported cases and mismatches in the results,
document exclusions and share the commands and raw public inputs and outputs.
Never rank tools on timings for work they didn't both perform.

With [uv](https://docs.astral.sh/uv/) and network access, run `make challenge`.
It fetches two checksum-pinned packaging snapshots into a temporary directory
and compares the probes with the frozen pilot. **Expect a nonzero exit**
on this revision. Look for:

```text
parent: mypy 5 errors; ploody 1/16 files
parent: ploody differs from pilot; review probes:
```

The second line continues with the actual probes. The initializer now returns
`SUPPORTED` with exit 0, while the other 15 files and the combined invocation
return `UNSUPPORTED` with exit 3. This is a baseline difference, not a
successful replay. A download failure, changed mypy diagnostics or a different
probe mismatch needs separate investigation.

The command stops before patch and revert. To inspect the **recorded** parent
and patch diagnostics, see [the raw pilot](evidence/raw.json). Its reference
sequence was 5 → 1 → 5 errors across parent, patch and revert.

The reference is mypy 1.20.2 with Python 3.12 defaults, not project settings.
Four errors disappear in metadata; the missing `_manylinux` import remains.
Both revisions exit 1, so exit codes alone miss the change. The
[challenge](evidence/challenge.py) compares reference diagnostics in order
within each file and checks ploody's individual and multi-file probes against
[the recorded results](evidence/raw.json).

For a project-checking contribution, start with a regression test for the
first unsupported construct in metadata. A newly supported file changes the
baseline; review its diagnostics before crediting it. Project parity would
require matching status, locations, codes, messages and notes across all three
states, not just accepting more files. The [daemon timings](evidence/Replay.md)
compare mypy with dmypy, **not** ploody.

## Inspect the cross-file replay

With uv, Python 3.12 and network access, run `make crossfile`. On Tomli-W,
mypy reports 0 → 3 → 0 errors across the synthetic rename and repair. Ploody
returns exit 3 for the project throughout. The frozen baseline supported only
an empty initializer individually. On 1517b0b both package files also pass
individually, but ploody does **not** detect the regression. Run the separate
[`make crossfile-matched`](evidence/crossfile/MATCHED.md) to check untyped
bodies with both tools.

The command also compares two screening projects against the
[earlier evidence](evidence/crossfile/raw-f732e8e.json). Expect a diff and a
nonzero exit: both project invocations now exit 0, but the isolated test files
still return unsupported (2/3 files supported for hello-world-python and 3/4
for add-number). These screens have no mypy comparison. Inspect any other
differences separately. The [replay guide](evidence/crossfile/README.md)
shows how to dump current results without replacing the baseline.
