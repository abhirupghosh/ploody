# Basic suite: 28/46 exact; local imports supported

The checker cleared the 20-case experiment threshold. It is **not ready to replace
mypy**. The 46 cases are one upstream basic test file, not a random sample. All
six separate renamed, type-swapped clean/error controls passed. No speedup or
memory-saving ratio is justified on the project.

## Reproduce offline

After `make build`, from the source root, CPython 3.12, standard library only:

    python3.12 harness/score.py ./check --seed 3778c234 > replay.json
    cmp score.json replay.json

Omit the seed for new control names. The harness README explains the optional
one-time setup for regenerating the pinned fixtures, rerunning the performance
tests and probing coverage. Start those commands in harness/ and pass ../check.

## What counted

Every point requires exact ordered fixture text (Python 3.9 target) and CLI text,
including codes and columns (3.12), exit status and a positive support marker.
The frozen inputs omit expected-output comments. The checker uses built-in rules
for primitives and typing, not the harness’s typeshed fixtures. Local project
stubs are checked. Unrecognized syntax and unverified cache
behavior receive zero. No oracle or case names go into the executable.

The first 22 cases pass, including assignment, call and return errors. The six
other matches cover a bare return with Any, shadowing, a typed global in a loop,
a function signature comment, returning Any as object with --warn-return-any,
and ordered assignment diagnostics across three files.
The three clean cases are the empty module and the two Any returns. Source review
confirmed the parser checks guards and function bodies, resolves simple type
comments and validates the dynamic-return exceptions. A traced demo opened
only the loader cache, libc and input file, and spawned no subprocess.
Of 18 misses, 17 return unsupported. The remaining cache case matches the
text but earns no credit because no cache metadata is verified.
See score.json for each verdict, actual output and the control seed.

## Timings (original single-file pilot)

All cells show **median / p95**. Wall time includes CLI startup, shutdown and
instrumentation. CPU and memory accounting details are in harness/README.md.
Shared Linux VM, pinned to one logical CPU per run, compiled mypy 1.20.2.

### Full project: reference only

113 explicit roots, 101,193 lines, existing diagnostics retained. Changing
argmap.py:180 adds one diagnostic; reverting clears it. Fresh-cache results
verified the primed-cache edit/revert diagnostics. The Blood run rejected the
first full invocation, so the harness stopped measuring it. Probed separately,
112 roots were unsupported. Only the comment-only mypy/__init__.py was accepted.

| Tool · phase | Runs | Wall ms | CPU ms | Peak RSS MiB |
|---|---:|---:|---:|---:|
| mypy · cold | 10 | 4541.58 / 4946.92 | 4540.57 / 4938.98 | 250.87 / 251.18 |
| mypy · edit | 30 | 634.87 / 926.43 | 634.64 / 926.11 | 114.20 / 114.34 |
| mypy · revert | 30 | 626.73 / 877.71 | 626.21 / 876.82 | 114.28 / 114.33 |

repository.json contains the final run; coverage.json lists every probe.
reference-preview.json is the independent earlier mypy baseline with a preview
binary that also rejected the workload. These historical timings are for
the pilot, not a fresh build. Local candidate paths have been made relative.

### Five-line single-file check: matched outputs, no cache

The final binary matched all 70 trials. Both tools checked the same source and
produced the expected clean/error/clean sequence. This mostly measures launch
overhead and very different setup work. It does not measure incremental checking.
Raw results: paired.json. README.md describes a second, synthetic 1,005-line
experiment; it uses different dependency pins and a different cache protocol.

| Tool · phase | Runs | Wall ms | CPU ms | Peak RSS MiB |
|---|---:|---:|---:|---:|
| blood · cold | 10 | 2.12 / 4.22 | 1.85 / 2.20 | 1.62 / 1.62 |
| blood · edit | 30 | 1.98 / 4.07 | 1.75 / 2.18 | 1.62 / 1.62 |
| blood · revert | 30 | 2.12 / 4.25 | 1.94 / 2.28 | 1.62 / 1.62 |
| mypy · cold | 10 | 577.54 / 654.18 | 576.95 / 652.11 | 85.58 / 85.66 |
| mypy · edit | 30 | 570.77 / 794.11 | 570.19 / 793.88 | 85.54 / 85.66 |
| mypy · revert | 30 | 571.64 / 695.57 | 571.37 / 693.13 | 85.54 / 85.66 |
