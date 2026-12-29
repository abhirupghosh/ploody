---
name: verify-diagnostics
description: Recheck diagnostic publication when changing Blood failure propagation, report buffering, rendering or exit status.
---

From the repo root with the README build prerequisites and CPython 3.12:

```sh
make build && python3.12 harness/test_diagnostics.py
```

An agent must not mistake a partial check for a complete one. Any unsupported
statement requires exit 3, exactly `UNSUPPORTED\n` on stderr by default and empty
stdout. With `--explain-unsupported`, expect exactly one additional stderr line
for the first failure, never a partial diagnostic.
Otherwise expect `SUPPORTED\n`, all diagnostics in order and exit 1 for errors
or 0 for notes alone.

The test runs the native binary for all 39 nonempty sequences of up to three
statements drawn from a reveal, a bad assignment and an unsupported call.
It checks both single-file modes and repeats lengths two and three as separate
CLI roots (114 runs per flag setting). This exhausts that grammar, not all Python programs,
import graphs, I/O failures or longer sequences.

Last checked against f3c7c17 under `checker/`:

- `statements.blood` (`check_body`) processes the statements in order.
  In `expressions.blood`, `Context.call` rejects `int(1)` during body checking,
  not before the preceding diagnostics accumulate.
- `project.blood` (`Project.visit`, `check_project`) retains reports and
  accumulates errors across roots before rendering.
- `main.blood` (`run`, `main`) publishes only a successful project.

Read the first failing subtest's events and layout. For example, a note in
one root followed by unsupported input in another must discard the first
report. Compare the actual (exit, stderr, stdout) with the contract above.
If a representative becomes supported, replace it with a genuine late failure
and check its prefix still emits diagnostics. Do not bless a leak or false
success. After changes, review those paths and rerun before advancing the
reference commit. To test sensitivity in a scratch checkout, switch the
unsupported exit to 0, confirm the test fails, then restore and rebuild.
