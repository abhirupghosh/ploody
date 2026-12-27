# Faster Python edits: keep mypy running first

**Use dmypy for local edits; keep fresh mypy in CI.** On [PyPA packaging #853](https://github.com/pypa/packaging/pull/853), the daemon cut median edit latency by 92 ms (38%) and won all 30 edit pairs. This is a mypy improvement, **not a Blood speedup**. It measures a local replay, not production traffic.

| Warm check | Cached mypy CLI median / p95 | dmypy median / p95 | Daemon faster |
|---|---:|---:|---:|
| Apply patch | 244 / 278 ms | 152 / 179 ms | 30/30 |
| Revert patch | 241 / 297 ms | 155 / 293 ms | 26/30 |

Revert tail latency barely changed. Do not assume a daemon helps one-shot CI. For local use, run `dmypy run -- src/packaging` in the project's configured environment, repeat after edits and use `dmypy stop` when finished.

## What the tools saw

See the [Pyright, basedpyright and Pyrefly comparison](Competitors.md) for the same source edits without speed rankings.

Replayed the actual three source changes to metadata, tags and version between [parent](https://github.com/pypa/packaging/tree/d1a9f938343de11f7322151c1f6de25cbb61718b) and [fix](https://github.com/pypa/packaging/commit/4dc334c86d43f83371b194ca91618ed99e0e49ca). Checked the whole source package (16 Python files, 5,649 lines before). Kept settings fixed at Python 3.12 defaults rather than replaying tooling changes or the historical 3.8 configuration.

- Fresh mypy: **5 → 1 → 5 errors**. The patch removes an ExceptionGroup redefinition and two payload assignment errors, and explicitly suppresses one overload error. The remaining missing _manylinux import is normally ignored by the project's config. Both states exit 1, so checking only exit codes would miss the change.
- Blood: **0/16 supported** on each revision, including none of the three changed files. Both multi-file checks also exit 3 (UNSUPPORTED). No timings credited. The pilot accepts one file and only narrow typing imports; even the first line of metadata imports future annotations.
- All 120 warm checks matched the corresponding fresh run including exit status, stderr, columns, codes, messages and notes in order within each file. Cross-file order differed on daemon revert and was ignored. This is not byte-identical global ordering.

## Next ploody experiment

1. Report the first unsupported construct and line; count blockers on this corpus before choosing syntax work. Do not skip imports or treat unknown types as clean.
2. Target the metadata change as a regression test: resolve imports and stubs, model version guards, overloads, isinstance assertions and scoped ignores. Require the same diagnostic changes in both directions; retain mypy as the fallback.
3. Only then profile parsing vs checking. If repeat work dominates, retain parsed modules in a worker and invalidate dependents when exported types change. Compare against warm dmypy, not cold mypy. Require fresh-run parity on edits and reverts across more projects before claiming a gain.

## Reproduce

For diagnostics only, run `make challenge`. To repeat the full timing experiment,
use a disposable copy of ploody on Linux with no ambient mypy config or running
daemon. The script writes src/packaging and evidence/repeat.json. From its root:

    make build
    git clone --depth=60 --branch 24.2 https://github.com/pypa/packaging.git upstream
    uv venv --python 3.12
    uv pip install mypy==1.20.2 mypy-extensions==1.1.0 pathspec==1.0.0 librt==0.8.0 typing-extensions==4.15.0
    .venv/bin/python evidence/replay.py

CPython 3.12.13, compiled mypy, shared Linux VM, one logical CPU inherited by daemon. Separate caches, one untimed-for-summary initial check per mode, 30 apply/revert cycles, alternating tool order each cycle. File writes outside timer; distinct timestamps per revision. Wall clock includes process/client launch through exit, not daemon startup. Nearest-rank median and p95 (15th and 29th sorted samples). Raw JSON includes individual milliseconds, fresh diagnostics, Blood probes and binary digest. Not a general estimate across projects.
