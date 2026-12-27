# Add-number: same edits, different diagnostics

**Untimed development replay only.** [PR 31 at 8178ce4](https://github.com/abhirupghosh/ploody/tree/8178ce4e848b773a3df1e90a3fdac2a7e3e7e525/evidence/starter)
already disclosed both edits and the ploody and mypy answers. The
[original selection log, other candidates and exclusions](https://github.com/abhirupghosh/ploody/blob/1c520dab82b771dbb43a95337a8a00c0dfd775e5/evidence/crossfile/README.md#selection-log)
stand: a convenience search of small MIT examples, syntax inspected before
selection. The starter first had 0/4 isolated files supported (no mutation
or mypy comparison then), later 1/4; neither produced a project answer.
See [the prior replay](README.md) for the intervening work. This is neither
a holdout nor independent benchmark evidence. No timing, ranking, scoring
change or replacement for Tomli-W.

## All four files together

Cells are **errors / process exit**. Warning counts are separate. Restores
are independent observations, not copies of the original results.

| CLI | Original | Caller | Restore | API | Restore | Warnings per run |
| --- | --- | --- | --- | --- | --- | --- |
| ploody 8178ce4 | 0/0 | 1/1 | 0/0 | 2/1 | 0/0 | 0 |
| mypy 1.20.2, nonincremental | 0/0 | 1/1 | 0/0 | 2/1 | 0/0 | 0 |
| warm dmypy 1.20.2 | 0/0 | 1/1 | 0/0 | 2/1 | 0/0 | 0 |
| ty 1.5.0 | 0/0 | 1/1 | 0/0 | 2/1 | 0/0 | 0 |
| Pyright 1.1.414 | 0/0 | 1/1 | 0/0 | 2/1 | 0/0 | 0 |
| basedpyright 1.40.3 | 0/1 | 1/1 | 0/1 | 2/1 | 0/1 | 8 |
| Pyrefly 1.5.3, no preset flag (basic) | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0 |
| Pyrefly 1.5.3, explicit default | 0/0 | 1/1 | 0/0 | 2/1 | 0/0 | 0 |

Manual comparison of [the full streams](comparison.json), not just counts:

- **Caller copy:** change only `add_numbers(2, 3)` to `add_numbers("2", 3)`.
  At `tests/test_main.py:7:24`, the first argument is a string, not a float.
- **Separate API copy:** narrow only `first: float` to `first: bool`.
  Neither call changes. At `src/add_number/main.py:20:26` the first argument
  is a float; at `tests/test_main.py:7:24` it is the integer 2. Both now
  require bool. The test SHA-256 is unchanged from the original.
- **Pyrefly basic misses all three.** It reports using basic without a
  Pyrefly config. Keep both modes as in the [earlier comparison](../Competitors.md);
  explicit default is not the automatic behavior here.
- All other rows identify those same arguments and expected types. Only
  warm dmypy reproduces cold mypy's complete streams and exits; ploody
  matches its stdout and exits with an extra `SUPPORTED` stderr marker.
  Both use mypy-style `arg-type`. ty uses `invalid-argument-type`, shows
  the definition and renders `float*`. Both Pyrights use `reportArgumentType`
  (basedpyright derives from Pyright); explicit-default Pyrefly uses
  `bad-argument-type`. These four render literal arguments more specifically
  than mypy's `str` and `int`.
- **Dynamic blind spot:** ploody checks argument expressions, not the
  existence or signatures of methods on unannotated pytest fixtures.
  basedpyright exits 1 even with warnings alone: unknown and missing types
  on each of `capsys` and `monkeypatch` (line 10), unknown `setattr` (11),
  `captured` and `readouterr` (15), and `out` (17). Silence elsewhere does
  not verify those operations.

## One explicit path at a time

The rest of the tree stays on disk. No extra roots, installation, stubs or
missing-import suppression. Tools can discover dependencies differently.

- `tests/test_main.py`: in **all five states** ploody gives no answer
  (exit 3, empty stdout; explanation at 3:1, cannot resolve `add_number.main`).
  Both mypy modes report `import-not-found` there plus a documentation note,
  not the argument error. ty, both Pyrights and explicit-default Pyrefly
  report the test argument in both edits; basedpyright retains its eight
  warnings throughout. Automatic Pyrefly reports nothing.
- `src/add_number/main.py`: only the API edit produces a diagnostic, the
  float argument above, except that automatic Pyrefly misses it.
- `src/add_number/__main__.py`: only ploody and both mypy modes surface
  that same imported `main.py` error on the API edit. No other diagnostics.
- `src/add_number/__init__.py`: no diagnostics throughout.

Thus ploody answers 3/4 individual requests, not four. Do not sum probes
or substitute them for the project. Both restores recover every hash and
result after accounting for temporary directories, including the warnings
and unresolved imports.

## Reproduce from the repo root

Linux x86-64 (tested Ubuntu 24.04), [build prerequisites](../../README.md),
uv 0.12.23, network access. Use the checker sources from **8178ce4**;
if they have since changed, build that revision in a separate worktree and
append `--checker /absolute/path/to/check` to the last command.

```sh
python3.12 evidence/starter/test_compare.py  # offline record checks
make build
out=$(mktemp -d)
uv run --python 3.12.13 evidence/starter/compare.py --out "$out/run.json"
```

[Runner and pinned distributions](compare.py) use the [original replay](replay.py)
for the archive pin, native checks, first unsupported explanations and
nonincremental project oracle. The full [upstream archive](https://github.com/ephsharp/add-number/tree/75f792effaedaa5f054a84f856755f29f3151838)
is checksum-verified before extraction; config is retained, project code
never executed. Each edit starts from a fresh copy. Sorted Python inputs
must match the [published per-state SHA-256 manifests](raw.json). All
tools target Python 3.12 where selectable. Both mypy modes check untyped
bodies with config disabled. Other CLIs use their own defaults except as
shown; this is not identical policy.

Each copy has five independent dmypy servers (one project, four individual).
Each starts and checks its original paths before any edit. The same server
checks those explicit paths again after editing and restoring, without
restarting. The caller track also supplies the warm original observation.
Other tools get fresh processes. This tests these specific transitions,
not general incremental correctness.

[Raw JSON](comparison.json) retains start, prime and stop under `daemons`;
each state's `project` and `individual` are ploody, `mypy` is cold project,
and `comparisons` holds remaining checks by scope. The runner saves a new
file before comparing exits and both text streams, replacing only the
temporary work prefix for comparison. Differences fail the replay rather
than updating any record.
