# Launch holdout v1: Click

**Protocol, not results.** Can the frozen ploody release candidate check an
entire shipped package, reproduce mypy's findings across an update and its
reversal, and do so consistently? This is not a fastest-checker contest.

## Freeze before observing

1. Publish this revision and record its Git SHA. Keep Click out of training,
   examples, CI, trial runs and tuning. Preparing and hashing bytes is OK.
2. Wait for the release owner to supply a frozen candidate. Before **any**
   checker (including the reference) sees either tree, publish a run record:
   protocol SHA, clean candidate SHA, release build command, compiler version,
   binary hashes, installed tool locks with artifact hashes, host and runner
   revision, expanded commands and schedule. No pilot on these inputs.
3. Publish the first attempt even if broken. No replacements, tuning, selective
   retries or dropping a tool. Record deviations and prior exposure; contamination
   invalidates the independent claim. After opening, these cases are regression
   data. Corrections and reruns are separately labeled, never a new holdout.

## Selection and bytes

A deliberate convenience sample, not random or representative: Click is a
public typed CLI library with no required third-party runtime dependency on
Linux CPython 3.12. Take the consecutive 8.1.7 and 8.1.8 universal wheels,
not handpicked modules or synthetic edits. Packaging, HTTPX and mypy were
development workloads and do not count. Public source may be familiar to
tool authors; independence here means withheld from this development cycle.

Run `python3.12 holdout/prepare.py /tmp/click-v1` with a nonexistent destination.
[The preparer](prepare.py) pins PyPI URLs, wheel SHA-256 and the SHA-256 of
each sorted package manifest. Discard incomplete output on failure. Verify
inside each version directory with `sha256sum -c ../8.1.7.sha256` or its
8.1.8 counterpart. Do not install Click. The input is the entire `click/`
directory (16 Python files plus py.typed), not wheel metadata, upstream
tests or project configuration. Keep paths and bytes intact.

| State | Snapshot | Change from previous |
| --- | --- | --- |
| A | 8.1.7 | fresh copy |
| B | 8.1.8 | replace all 13 changed files |
| A′ | 8.1.7 | restore those same 13 files |

For each tool and cycle use a new working directory. Within a cycle keep
paths fixed, leave unchanged files alone, and give replacements strictly
increasing whole-second mtimes (wait outside timing). Verify exact path set
and hashes before each invocation. Abort on mismatch; never substitute files.

## Fixed matrix

Use one quiet Linux x86-64 host, CPython 3.12.16, Node 22.23.4. Install tools
outside the source tree in isolated environments. Use the compiled mypy
1.20.2 wheel with mypy-extensions 1.1.0, pathspec 1.2.0, typing-extensions
4.16.0 and librt 0.17.0; dmypy from that installation. Use PyPI wheels for
ty 1.5.0 and Pyrefly 1.5.3, separate npm installs for Pyright 1.1.414 and
basedpyright 1.40.3 (both expose a pyright binary; resolve absolute paths).
Use the supplied native release binary, no wrapper or fallback.

Run offline from the directory containing click/, no ancestor configs,
empty HOME and cache directories, no user site, no PYTHONPATH or activated
environment. Set LANG=C.UTF-8, PYTHONHASHSEED=0, PYTHONDONTWRITEBYTECODE=1,
NO_COLOR=1. PY is the absolute interpreter in a fresh pip-free CPython
venv with no installed packages. F expands to all 16 relative .py paths in
bytewise ascending order, one argument each. M expands to:

```text
--python-version 3.12 --python-executable PY --show-column-numbers --show-error-codes --no-error-summary --no-pretty --no-color-output
```

Use default rule sets and bundled stubs. No suppression, import skipping
flags, plugins, per-tool exclusions or strictness changes. Commands in
schedule order (symbols are argument substitutions, not shell variables):

```text
check --cli F
mypy M F
ty check --python PY --python-version 3.12 F
pyright --pythonpath PY --pythonversion 3.12 F
pyrefly check --python-interpreter-path PY --python-version 3.12 F
basedpyright --pythonpath PY --pythonversion 3.12 F
dmypy --status-file S run -- M F
```

S is a unique absolute status path per cycle. Prime dmypy on A, record
startup separately, then issue the same command for warm A, B and A′.
Verify the same live daemon PID and start time throughout; a restart is
not warm. Stop it after the cycle. If priming fails mark warm rows blocked.

The current ploody CLI accepts only one file. Keep its project refusal;
**also** run `check --cli path` once per file per state per cycle in sorted
order as a separate support census, after the project matrix. No concatenation,
summing probe times, treating probes as project checks or removing hard files.

## Measurement

- Record OS/kernel, CPU model, affinity, governor, RAM, resource limits and
  background load. Pin runner and descendants to the lowest allowed logical
  CPU. Run serially. No OS page-cache flush or unreported warmups.
- Ten cycles, numbered 0–9. Rotate the seven project rows left by cycle number
  modulo seven; each row completes A → B → A′ before the next. Fresh process,
  HOME and empty tool caches **per state** except dmypy, which keeps its
  environment and daemon for one cycle. Remove mypy's local cache between
  cold calls. Cold means process/cache cold, not disk cold.
- Time with monotonic nanoseconds immediately before spawning through exit
  and draining both streams, including startup and daemon IPC. Exclude
  setup, verification, edits and scoring. At 180 seconds per invocation
  terminate the process tree including any detached server. Record elapsed
  and timeout, not a successful 180 s sample. Continue independent rows.
- Publish all observations. Per tool, mode and state report n/10, median
  (mean of middle two) and min–max wall time only for ten consistent,
  completed checks. Keep daemon startup separate. No outlier trimming,
  pooled speedups, winners or rankings: equal paths or even identical
  diagnostics cannot establish equal analysis or import coverage.

## Scoring and disclosure

Publish raw stdout/stderr, exit or signal, wall time, cycle/order, state,
manifest, command, daemon identity where applicable and classification for
every slot, including startup and probes. List blocked slots and reasons.
Account for 210 project slots (30 warm), 10 primes and 480 probes. Show
per-state outcomes by tool, not just successes. Distinguish:

- Completed with or without diagnostics: documented normal exit and
  corresponding complete output. Keep errors, warnings and notes distinct.
  For ploody require SUPPORTED and matching exit 0/1 and diagnostics.
- Unsupported (including ploody exit 3), partial/skipped analysis, timeout,
  crash, malformed or contradictory output, setup/CLI error and not run
  are separate non-answers. Never convert silence on failure to clean.
  Report requested vs confirmed files, unresolved imports and unknown coverage.
- For each state show ploody probe support and exact matches out of **16**
  per cycle, plus unstable files. Project agreement is all-or-nothing per
  invocation, out of **10** per state. Failures stay in the denominator.
  Report inconsistent repeats and A vs A′ drift, including for dmypy.

Fresh mypy is the compatibility reference, not ground truth. Require all ten
cold reference runs for a state to complete and agree or mark that state's
agreement unavailable for everyone. Compare ploody and dmypy to that state:
same exit and ordered diagnostics within each file (relative path, line,
column, severity, code, message and notes, including duplicates). Normalize
only working-root prefixes, line endings and cross-file ordering; keep
daemon lifecycle notices separately. For probes compare only that file's
reference diagnostics and derive its expected exit from its errors. A
probe match says nothing about project support. Publish missing and extra
diagnostics and the A → B and B → A′ changes, including unexpected deltas.
For the other rule sets show native findings and changes side by side,
not a mypy accuracy score. No recall or correctness claim from counts.
