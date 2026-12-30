# Full fixture accounting, not full compatibility

This is an open development corpus, not a blind test, a project benchmark or a
reason to replace mypy. The denominator is **all 8,022** TypeCheckSuite nodes
at [mypy 145a062](https://github.com/python/mypy/tree/145a062651b5f9996b75ef32b7040bd2e885ed82).
A fixture match says nothing about the compiled CLI with real typeshed, and
matching a clean or empty file is much weaker evidence than finding an error.

## Main and integrated candidate

[ploody d4ef76c](https://github.com/abhirupghosh/ploody/tree/d4ef76c772aaac2bb2e068ca8fc265d3fa5a3219),
Blood 0.0.23 generic release, Clang 18.1.8, Ubuntu 22.04 x86-64,
case-sensitive filesystem. The [combined checker 565710b](https://github.com/abhirupghosh/ploody/commit/565710bc13cef73b9cd28698b57e762dd9398258) was built and scored separately with identical inputs and settings.

| Native fixture result | Main | Combined | Revised |
| --- | ---: | ---: | ---: |
| Exact / all | 62/8,022 (0.77%) | 103/8,022 (1.28%) | 114/8,022 (1.42%) |
| Executed / all | 5,264/8,022 (65.62%) | 5,264/8,022 (65.62%) | 5,264/8,022 (65.62%) |
| Exact with errors / notes only / empty | 48 / 0 / 14 | 74 / 7 / 22 | 82 / 8 / 24 |
| Supported but mismatched | 4 | 19 | 0 |
| Explicitly unsupported | 5,198 | 5,142 | 5,150 |
| Unadapted | 2,727 | 2,727 | 2,727 |
| Upstream skip / xfail | 24 / 7 | 24 / 7 | 24 / 7 |
| Crash / timeout / oracle failure / xpass | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |

**Six combined results returned success despite upstream errors**: four
re-export cases, an invalid `__all__` declaration and a private qualified
reference. Five others reported errors where upstream had none; eight
returned errors with different diagnostics. Main's four mismatches were
all extra errors. Of previously unsupported cases, 38 became exact and
18 became mismatches. Three previous mismatches became exact.

The [revised checker f3c7c17](https://github.com/abhirupghosh/ploody/commit/f3c7c170dbc9f0565b1d3baada9802f381de4337) changed only those 19 mismatches: 11 now match and eight explicitly return unsupported. Neither candidate lost any earlier exact matches. Zero remaining mismatches does not mean full support.

Both oracle runs passed 7,991 tests. The adapter excluded 2,159 cases
for options, 447 for incremental/cache requirements, 57 for external
stubs, 42 for artifacts/internal assertions and 22 for module roots
(first applicable reason). Neither exclusions nor unsupported invocations
are successes. These are output matches, not proof of internal equivalence.

[Main totals by test file](baseline/summary.json) ·
[Main evidence](baseline/nodes.json.gz) · [Combined totals](combined/summary.json) · [Combined evidence](combined/nodes.json.gz)
· [Revised totals](revised/summary.json) · [Revised evidence](revised/nodes.json.gz)
· [Upstream license](../MYPY-LICENSE)

The existing 27/46 basic result is separate: **both** the unit fixture and
compiled mypy 1.20.2 CLI on a 3.12 host. The original pilot cases regenerated
unchanged, and all six randomized controls passed with both the published
seed and a fresh seed (806698ef). Combined scored 28/46 in the same pilot and passed both sets of controls. Do not add the pilot or any branch totals
to the fixture count. [Selected examples](examples.txt) are regression
checks for coverage of imports, parsing, reveals and inference, not an
allowlist or a separate denominator. Main matched one of these 32 cases, combined matched all 32 in fixture mode. The scorer never reads that list.

## Inspect and repeat without mypy

From the repository root, use CPython 3.12 and the [normal build](../../README.md).
For the exact baseline build, use a separate worktree at the revision above.
Native replay needs Linux user namespaces, bubblewrap (tested 0.6.1) and glibc.
Use only a trusted, audited Blood build. Never run the fixture programs.

```sh
s=harness/suite
python3.12 -m unittest discover -s "$s"
python3.12 "$s/audit.py" "$s/baseline" --case check-inference.test::testUnusedTargetLocal
git worktree add --detach ../ploody-baseline d4ef76c772aaac2bb2e068ca8fc265d3fa5a3219
make -C ../ploody-baseline test
python3.12 "$s/audit.py" "$s/baseline" --binary ../ploody-baseline/check
git worktree add --detach ../ploody-combined 565710bc13cef73b9cd28698b57e762dd9398258
make -C ../ploody-combined test
python3.12 "$s/audit.py" "$s/combined" --binary ../ploody-combined/check
git worktree add --detach ../ploody-revised f3c7c170dbc9f0565b1d3baada9802f381de4337
make -C ../ploody-revised test
python3.12 "$s/audit.py" "$s/revised" --binary ../ploody-revised/check
```

The archive is gzipped JSON. `rows` maps complete pytest IDs to outcomes.
Each executed row has an input tree referencing SHA-256 keys in `blobs`,
flags, the expected streams and exit, and the actual response. Decode
strings with UTF-8 and surrogateescape to recover bytes. The audit repeats
**all** published invocations and fails on any change, not just a worse
total. It does not revalidate the oracle. For unexecuted plugin rows only,
the checkout prefix in published expectations is displayed as `<mypy>`.

## Regenerate independently

Use a fresh checkout and an empty environment for test settings (no
PYTEST_ADDOPTS, TEST_NATIVE_PARSER, MYPY_TEST_PREFIX or PYTHONPATH).
The Linux wheel lock pins the upstream test requirements by hash, not the
compiled CLI. Use uv (tested 0.12.23), git and CPython 3.14.8. Allow a few
hundred MB for the two intermediate JSON files. Keep them outside both repos.

```sh
s="$PWD/harness/suite"
out=$(mktemp -d)
git init "$out/mypy"
(
  set -e
  cd "$out/mypy"
  git fetch --depth=1 https://github.com/python/mypy.git 145a062651b5f9996b75ef32b7040bd2e885ed82
  git checkout FETCH_HEAD
  uv venv --python 3.14.8
  uv pip sync --require-hashes --only-binary=:all: "$s/linux.lock"
  for phase in original sanitized; do
    PYTHONHASHSEED=0 .venv/bin/python "$s/oracle.py" "$phase" "$out/$phase.json"
  done
)
python3.12 "$s/replay.py" ../ploody-baseline/check "$out/original.json" "$out/sanitized.json" "$out/result"
diff -u "$s/baseline/summary.json" "$out/result/summary.json"
```

To measure another build use the same two oracle files, a different binary
and a **new** output directory. Build and gzip hashes may vary with toolchain;
compare decoded rows as well. For the separate pilot use [its setup](../README.md)
and run `python3.12 harness/score.py ../ploody-baseline/check --seed 806698ef`.

## Accounting rules

* Collect all mypy/test nodes twice. Run only TypeCheckSuite, with pytest
  defaults overridden to use no xdist, no mypy workers, the Python parser
  and the target selected by each fixture (normally 3.9, not the host).
  Reject missing, duplicate or substituted IDs. The other 4,476 IDs are in
  `other`: suite-level triage into public probe candidates and internals,
  not a claim of individual contract equivalence. None earn points.
* Observe upstream's actual runner, including resolved options, sources,
  stub paths, configs, files, edits/deletes, each run, expected artifacts
  and cache assertions. Inspect the intermediate JSON for these details.
  Re-run after blanking answer comments with spaces at their original
  positions. Preserve type comments and directives. Both runs must pass;
  differing ordered diagnostics, steps, roots or options disqualify a case.
  Only random pytest directory prefixes in metadata are disregarded.
* The current adapter requires a single default main module and default
  fixture options, optionally --warn-return-any. Map main to main.py;
  keep auxiliary files under tmp/ and default fixture stubs under stubs/.
  No flattening. Non-default roots, configurations, external stubs,
  residual answers, report/internal assertions and incremental/cache
  cases are unadapted. No credit for final output alone. The Blood checker
  models some primitives directly; staging stubs does not prove it reads
  them or implements their semantics.
* Each native run has a new read-only tree and isolated network namespace.
  Only the binary, loader, libc and inputs are mounted. No Python, labels,
  oracle or fallback. Compare ordered UTF-8 stdout including notes and LF,
  exact SUPPORTED plus LF on stderr, and exit 0 (clean/notes), 1 (errors)
  or 2 (upstream blocker). Explicit unsupported requires exit 3, empty
  stdout and UNSUPPORTED plus LF. Wrong markers, partial output or wrong
  exits mismatch. Signals and five-second timeouts are separate outcomes.
  Negative controls reject silent success on a missing import or a skipped
  error. Infrastructure failures abort; no missing result is a pass.

## Separate unreachable-warning supplement

This does **not** revise any score above. On [0dc7fb1](https://github.com/abhirupghosh/ploody/commit/0dc7fb1f59cf4098a2fa7fae77ce697b67dcf393)
(Blood 0.0.23 generic release, Clang 18.1.8, Ubuntu 22.04 x86-64),
**7 of 263** previously unadapted nodes matched, all with errors. Of the
240 native executions, 233 explicitly refused and none mismatched, crashed
or timed out. The other 23 get no credit: 19 target Python 3.10 rather than
the fixture mode's 3.9 and four require an external typeshed stub. Neither
dropping the stub nor ignoring the target would be an equivalent replay.

[Summary](unreachable/summary.json) · [Per-ID evidence](unreachable/nodes.json.gz)

Use the two full captures from **Regenerate independently** above, before
running any baseline comparison. Use a fresh output directory. To repeat
only the native side against published inputs, run the last command alone.

```sh
python3.12 "$s/unreachable.py" ./check "$out/original.json" "$out/sanitized.json" "$out/warnings"
python3.12 -m unittest discover -s "$s"
python3.12 "$s/audit.py" "$s/unreachable" --binary ./check
```

Both captures must select the same pinned set of full pytest IDs by the
sole `# flags: --warn-unreachable` directive. Every ID must be an option
exclusion in the revised archive, disjoint from all 5,264 frozen executions.
All are single-step: extra or missing steps invalidate the replay. Check
both passing mypy runs against each other, raw ordered diagnostics against
fixture expectations, and expected streams and status against frozen evidence.
Only the normal answer-blanked files go to the isolated checker, with
`--fixture --warn-unreachable`. The adapter pins the sorted IDs and the
executed input manifest (full options and file hashes by ID) as SHA-256 of
`json.dumps(value, sort_keys=True).encode()`, not the checker answers.
