# Blood × mypy — independent Linux x86-64 pilot harness

For the separate [8,022-node fixture inventory and native replay](suite/README.md), see the full-suite harness. It is not a CLI or performance score.

Use a trusted standalone binary, not a Python shim. Run `make build` in the parent directory first. The frozen score only needs CPython 3.12's standard library:

    python3.12 score.py /absolute/path/to/check > score.json

For the rest, use Linux x86-64 with uv, curl, sha256sum, GNU time and taskset. Start in a clean extraction; setup downloads [mypy 1.20.2](https://github.com/python/mypy/tree/145a062651b5f9996b75ef32b7040bd2e885ed82) and verifies its tarball, and installs the pinned environment. It needs network access once. Run from this directory, without -O. After setup:

    ./setup.sh
    .venv/bin/python -m unittest test_harness
    .venv/bin/python fastparse.py ../check
    .venv/bin/python freeze.py  # optional offline regeneration of cases.json
    .venv/bin/python coverage_check.py /absolute/path/to/check > coverage.json
    .venv/bin/python bench.py --small /absolute/path/to/check > small-run.json
    .venv/bin/python bench.py /absolute/path/to/check > repo-run.json

Omit the binary for reference-only bench runs. Use --cpu N to select an available logical CPU. Do not run multiple benchmarks concurrently for publication. The source data and bundled stubs are from mypy under MYPY-LICENSE. No project repository changes required.

The fastparse replay selects 11 single-file cases from the pinned
`check-fastparse.test` by exact pytest node ID. It collects upstream fixture
expectations and wheel diagnostics before running the binary, then compares
both modes with the same rules as the basic suite. This is a separate frontend
regression set, not a score for the entire upstream file. Run `make test` from
the repository root for offline continuation, ignore and rejection controls
once Blood is installed.

## Module checkpoint

Run `python3.12 test_modules.py` after building. This is a deliberately selected
set of 11 cases from [check-modules.test](https://github.com/python/mypy/blob/145a062651b5f9996b75ef32b7040bd2e885ed82/test-data/unit/check-modules.test),
not a score for the whole file. To regenerate `modules.json`, run
`./setup.sh` and then `.venv/bin/python freeze_modules.py` here. The generator
runs the selected upstream tests, retains their expected fixture output,
strips diagnostic comments from inputs, and captures CLI output independently
with the pinned wheel. See MYPY-LICENSE.

Each case must pass both modes, including exact bytes, status and support
marker. Fixture mode is also tested with auxiliary paths under `tmp/` instead
of beside the entry point. Separate controls exercise renamed packages, stub
precedence, aliases, type identity, imported bases, shared dependencies,
multiple roots and unsupported inputs.

## Checker contract

    check (--fixture|--cli) [--warn-return-any] [--cache-dir DIR] main.py
    check --cli --cache-dir DIR mypy/__init__.py ...    # all 113 sorted explicit roots

Relative real paths, cwd is the work tree. Only needed sources and fixture stubs (stubs/*.pyi) are materialized for scoring; no case labels or expected output. Imported auxiliary files are siblings. Fixture mode is upstream's Python 3.9 target, __main__, main:LINE: error: TEXT or tmp/a.py:LINE: error: TEXT, no codes/columns. CLI mode is the compiled wheel targeting 3.12, module main, main.py:LINE:COL: error: TEXT  [code] with two spaces before the bracket, no color, pretty output or summary. See common.py for the exact reference flags. CLI uses real typeshed, not fixture stubs. Ordered stdout includes notes; every nonempty diagnostic line ends in LF. Stderr must be exactly SUPPORTED followed by LF, or UNSUPPORTED followed by LF. Exit 0 clean/notes, 1 errors, 2 blocking syntax error, 3 unsupported. Never silently skip constructs, delegate or consult the reference.

## Supplemental reveal and inference checks

Run `python3.12 harness/reveals.py ./check` from the repository root. These ten
cases are separate from the frozen 46. Their source file and case name identify
the upstream test in mypy 1.20.2 (145a062651b5f9996b75ef32b7040bd2e885ed82).
They were captured with the same cleaning and TypeCheckSuite hooks as freeze.py,
selecting those exact pairs instead of check-basic, and the same compiled CLI
reference. All use the first basic case's stubs, no cache and no extra flags.
Replay checks ordered bytes, status and support marker in both modes.

## Interpretation

- freeze.py invokes the checkout's single-process TypeCheckSuite, default Python parser. It keeps runner expectations, including upstream's ordering for imported errors and cache checks; it replays the cleaned input after parsing flags. The wheel runs outside the checkout with an empty config. cases.json stores both results separately.
- score.py invokes each mode in a fresh directory, timeout 5 s. Exact bytes except absolute temporary roots. Six randomly renamed assignment/call/return clean and error controls are separate from 46; reproduce with --seed HEX. The automated gate requires 20 complete cases, all three error families and every control. Two cache cases score zero until a native metadata validator exists; merely creating files cannot earn points. Audit the checker for delegation, hidden skips, and unsupported semantics before accepting the automated result. The subprocess boundary is not a security sandbox.
- coverage_check.py probes support on the entire repository and each root separately. A support claim alone is not a pass. bench.py first obtains fresh oracle results for base/edit/revert. It rejects any missing or extra change, then compares every trial against these results. The repository uses 113 explicit roots, 101193 lines; argmap.py:180 changes False to "bad" and back. Both spellings have five bytes, so distinct second-resolution mtimes are essential. The original checkout is untouched. Expect pre-existing errors under the empty config.
- Ten cold CLI invocations, one unmeasured cache prime on the repository, then 30 edit/revert pairs. Tool order switches each round. The small workload uses five lines of nominal inheritance and a positional call, swapping Otter for Rock. It is fully uncached in every phase; it demonstrates startup plus diagnostics, not incremental performance. Candidate mismatches stop candidate timing and suppress its summary. No ratios are computed. Even an output match cannot prove equal scope, actual cache use or no delegation.
- Rows contain wall seconds from launch to exit, user+system CPU seconds via wait4 (including waited descendants), and peak RSS in MiB. GNU time captures process high-water RSS; simultaneous descendant RSS is sampled every ~5 ms, excluding the timing wrapper. Very short overlapping children can be missed, shared pages counted more than once. Launcher and instrumentation overhead matter for tiny binaries. Each fresh CLI is pinned to one CPU. Summaries are median and nearest-rank p95; these measure a shared VM, not dedicated hardware.
