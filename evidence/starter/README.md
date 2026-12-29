# Additional development regression: add-number

This is the previously inspected [four-file starter](https://github.com/ephsharp/add-number/tree/75f792effaedaa5f054a84f856755f29f3151838)
from [PR 12](https://github.com/abhirupghosh/ploody/pull/12), **not a holdout**.
The [original selection log and exclusions](https://github.com/abhirupghosh/ploody/blob/1c520dab82b771dbb43a95337a8a00c0dfd775e5/evidence/crossfile/README.md#selection-log)
still apply. That screen had no mypy comparison or mutation for this starter.
Its original 0/4 isolated result and later 1/4 result were both unsupported
as projects. No other screens are being rescored. This does not replace the
Tomli-W keyword regression, measure speed or change benchmark totals.

## Unchanged project

All four `.py` files, including the tests and both package entry files, go
into one invocation in sorted path order, with no extra search paths.
[43e1629](https://github.com/abhirupghosh/ploody/commit/43e162917f032fe2afade35ae51336f07a95b9d2)
stopped at the module guard in `__main__.py:3:4`. Separately, the parser
stopped at `!` in `main.py:9:22`. Checking through those points required
the guard bodies, argv access and length test, early returns, conversions,
the exception path, numeric addition and output formatting. The fixture
parameters have no annotations, so method and attribute types are dynamic,
not verified against pytest. The functions have return annotations; their
bodies are checked even without a native untyped-body flag.

| Full project | Base native | New native | mypy 1.20.2 |
| --- | --- | --- | --- |
| Original | unsupported | exit 0, empty | exit 0, empty |
| Separate broken copy | unsupported | exit 1, below | exit 1, below |
| Restored caller | unsupported | exit 0, empty | exit 0, empty |
| Separate API change | unsupported | exit 1, two errors | exit 1, two errors |
| Restored API | unsupported | exit 0, empty | exit 0, empty |

Isolated probes in every state: 1/4 on base, 3/4 now. The remaining miss
is `tests/test_main.py` alone: without the package roots it cannot resolve
`add_number.main`. No isolated result is substituted for a project result.
[Base](base.json) and [current](raw.json) include every hash, exit, stream
and first unsupported explanation. Native stderr includes the status marker;
the comparison uses full diagnostic stdout and exit status.

## Synthetic caller edit

Only in a copy, change `add_numbers(2, 3)` to `add_numbers("2", 3)` in
the test. This is a synthetic caller error, not an upstream bug or a
declaration edit. Both checkers emit exactly:

```text
tests/test_main.py:7:24: error: Argument 1 to "add_numbers" has incompatible type "str"; expected "float"  [arg-type]
```

Restoring the bytes restores every recorded hash and result.

## Synthetic API edit, unchanged callers

In a fresh copy, narrow only the annotation of the first parameter of
`add_numbers` from `float` to `bool`. This keeps the arithmetic body valid
but invalidates both existing calls. It is not an upstream change. The
replay checks the full manifest against the original plus just that one
expected file hash. The test caller's SHA-256 remains
`f992033378a582f94e4cc6b9d405f4944284b9e6bead4740af6267d042f0ca8c`.
Neither call expression changes. These are **all** the diagnostics from
each whole-project check, not just the error in the unchanged test:

```text
src/add_number/main.py:20:26: error: Argument 1 to "add_numbers" has incompatible type "float"; expected "bool"  [arg-type]
tests/test_main.py:7:24: error: Argument 1 to "add_numbers" has incompatible type "int"; expected "bool"  [arg-type]
```

Undoing the annotation change restores every file hash and result,
including empty project diagnostics. These are independent cold invocations,
not evidence of incremental invalidation or editor behavior.

## Replay from the repository root

```sh
make build
uv run --isolated --no-project --python 3.12 --with mypy==1.20.2 --with mypy-extensions==1.1.0 --with pathspec==1.0.0 --with librt==0.8.0 --with typing-extensions==4.15.0 python evidence/starter/replay.py
```

The replay verifies the archive digest before extraction and does not run
downloaded project code. It uses the reference flags from PR 12, including
`--check-untyped-defs` and no incremental cache. To reproduce the baseline,
append `--checker /path/to/43e1629/check --dump` and compare with `base.json`.

## Compare two builds on the same development edits

Save a release build of the base revision outside the checkout, then build
the candidate with the same toolchain and flags. From the repository root:

```sh
uv run --isolated --no-project --python 3.12 --with mypy==1.20.2 --with mypy-extensions==1.1.0 --with pathspec==1.0.0 --with librt==0.8.0 --with typing-extensions==4.15.0 python evidence/starter/latency.py /path/to/base/check ./check --cycles 500 > paired-starter.json
```

The untimed preflight runs the existing replay with the candidate and mypy
and checks it against the recorded observations. Each cycle starts clean,
breaks and repairs the caller, then breaks and repairs the API. Both binaries
check all four files in one fresh CLI process per state. Run order reverses
each cycle. The wall clock covers subprocess launch through output capture
and exit, not file writes, hashes or result comparisons. Any input, diagnostic,
marker or exit mismatch aborts the comparison.

JSON includes binary hashes, all pairs in execution order, nearest-rank p50
and p95 in nanoseconds, and strict candidate wins per state. Expect warm OS
caches and host noise. This measures neither incremental editor latency nor
performance relative to mypy or other tools.
