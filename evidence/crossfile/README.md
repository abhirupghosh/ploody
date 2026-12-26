# Development replay: Tomli-W 1.2.0

**Ploody does not detect this regression.** It gives no project result in any
state. This is an inspected development workload, not a blind evaluation,
a speed comparison, or a claim about general Python support.

Use the [build prerequisites](../../README.md), uv, Python 3.12 and network
access. From the repository root run:

```sh
make crossfile
```

The replay downloads checksum-pinned GitHub archives into temporary directories.
It doesn't execute the projects or their tests. A passing replay means the
observations match the [current evidence](raw-f732e8e.json), **including unsupported results**.
To inspect a different built binary without overwriting the evidence:

```sh
uv run --isolated --no-project --python 3.12 --with-requirements evidence/crossfile/requirements.txt \
  python evidence/crossfile/replay.py --checker /path/to/check --dump
```

## Change and outcome

[Tomli-W](https://github.com/hukkin/tomli-w/tree/a8f80172ba16fe694e37f6e07e6352ecee384c58)
is a released TOML writer ([MIT](https://github.com/hukkin/tomli-w/blob/a8f80172ba16fe694e37f6e07e6352ecee384c58/LICENSE)).
We inject a breaking keyword rename in the existing typed
[dumps function](https://github.com/hukkin/tomli-w/blob/a8f80172ba16fe694e37f6e07e6352ecee384c58/src/tomli_w/_writer.py#L56-L60):
`indent: int = 4` becomes `indent_width: int = 4`, updating the corresponding
Context argument too. This is **not** an upstream bug. The package re-export,
other functions and every caller stay untouched. Repair restores the original
bytes. The replay compares per-file SHA-256s and full outputs including notes.

| State | mypy 1.20.2 exit / errors | ploody project | Individual native probes supported |
| --- | --- | --- | --- |
| Original | 0 / 0 | 3 unsupported | 1/10 |
| Rename | 1 / 3 | 3 unsupported | 1/10 |
| Restore | 0 / 0 | 3 unsupported | 1/10 |

All three mypy errors are `Unexpected keyword argument "indent" for "dumps"`
(`call-arg`), at [test_style.py:280 and :293](https://github.com/hukkin/tomli-w/blob/a8f80172ba16fe694e37f6e07e6352ecee384c58/tests/test_style.py#L280-L293)
and [test_invalid.py:22](https://github.com/hukkin/tomli-w/blob/a8f80172ba16fe694e37f6e07e6352ecee384c58/tests/test_invalid.py#L22),
column 9. Only the empty tests/__init__.py passed individually: **0/9
nonempty files**. No native diagnostic or clean bill of health.

Each fresh process gets every sorted .py and .pyi path in the archive
(2 package, 7 test, 1 benchmark; no stubs). No files filtered out. We run
`check --cli` once with all paths, then separately with each path to explain
coverage. An individual probe may follow imports; it is not project coverage.
Mypy uses no project config or cache and enables `--check-untyped-defs`
because upstream test functions lack annotations. An initial environment
with only mypy had 10 dependency errors (pytest, tomli, pytomlpp, qtoml,
toml stubs, tomlkit). We installed the [pinned dependencies](requirements.txt)
rather than suppressing imports. No timing comparison is meaningful.

Identical evidence with native [main at d4ef76c](https://github.com/abhirupghosh/ploody/commit/d4ef76c772aaac2bb2e068ca8fc265d3fa5a3219)
and resolver candidates [a533a49](https://github.com/abhirupghosh/ploody/commit/a533a49dc27194c1bd6954a57d32f08aa81a34d2)
and [b19c92b](https://github.com/abhirupghosh/ploody/commit/b19c92b58684b816d20023583cd52806671f37d7).
The CLI reports only UNSUPPORTED, not the failing token. Blockers visible by
inspection include the tuple export in src/tomli_w/__init__.py:1,
the TYPE_CHECKING guard and nested imports in _writer.py:8–11, multiline
generic signatures with positional-only and keyword-only parameters at
:56–58, dictionary literals and assertions in test_style.py:7–9, and
keyword arguments at the call sites. Multiple import roots alone do not fix these.

### Integrated checker recheck

Built [565710b](https://github.com/abhirupghosh/ploody/commit/565710bc13cef73b9cd28698b57e762dd9398258)
with `make build` in a separate checkout and used the `--checker ... --dump`
command above. The new dump and the untouched [original evidence](raw.json)
both have SHA-256 `be53b29e7e0da08cc0eff55daa3b34095f1966d8d7056f200a2139b819b71fda`.
No changes to any of the three Tomli-W states or either starter probe, including
individual files, diagnostic text and exit codes. This compares observable
results, not where each checker stopped parsing.

The [revised checker f3c7c17](https://github.com/abhirupghosh/ploody/commit/f3c7c170dbc9f0565b1d3baada9802f381de4337)
was built and replayed separately using the same commands. Its complete dump
also matched both earlier dumps byte for byte (same SHA-256 above). Tomli-W
remained unsupported in all three states, with only the empty initializer
supported individually. The two starter results were unchanged too.

### Main after the checker integration

On [f732e8e](https://github.com/abhirupghosh/ploody/commit/f732e8ee33677570576a7632a705e73385b026c4)
all Tomli-W inputs, probes and diagnostics still match the [original dump](raw.json).
The [new dump](raw-f732e8e.json) differs only in the isolated add-number
initializer: exit 0, SUPPORTED instead of exit 3, UNSUPPORTED. The project
still returns no result. Compare with
`diff -u evidence/crossfile/{raw,raw-f732e8e}.json` in Bash.

## Selection log

We searched public MIT Python repositories for small calculators, typed
examples and packages with tests. Criteria: an existing annotated API used
from another file, a complete runnable reference check, and a genuine package
rather than a manufactured fixture. We looked at syntax before choosing;
this is a convenience sample. We retained both earlier starter probes
(unmodified only, no mypy or mutation claims). Both exit 3 as projects:

- [vkama/hello-world-python](https://github.com/vkama/hello-world-python/tree/0dfb7c5b9af72f14b3b31fe3c4591ab1cd4fcf9e):
  1/3 individually (empty initializer only); default argument, f-string,
  print, main guard and assertions.
- [ephsharp/add-number](https://github.com/ephsharp/add-number/tree/75f792effaedaa5f054a84f856755f29f3151838):
  0/4 originally, 1/4 on f732e8e (src/add_number/__init__.py only).
  The remaining files include arithmetic, sys.argv, try/except and fixture methods.

Other source screens, **not measured** (no checker run, not in denominators).
Links pin the inspected snapshots. Search-result titles alone were not screens.

| Snapshot | Reason not selected |
| --- | --- |
| [robotdad/python-template](https://github.com/robotdad/python-template/tree/9d1ab63bad1124c2c63bdd4526aafcd480d33561) | Starter with Pydantic models |
| [betuldanismaz/r-squared-calculator](https://github.com/betuldanismaz/r-squared-calculator/tree/82be03cc004ec66776fdc3c6fba46ab148aed155) | Single Python file |
| [S-aiueo32/ty-trial](https://github.com/S-aiueo32/ty-trial/tree/4cf69324738d483b9cc0205ec549caa78f70296d) | Intentional type errors |
| [camburn/PythonDevelopmentGuide](https://github.com/camburn/PythonDevelopmentGuide/tree/b0562787f654bf74a084ae42f77466790fe7bdbc) | Tutorial with instance methods |
| [Ralpberry-Labs/uv-python-tooling](https://github.com/Ralpberry-Labs/uv-python-tooling/tree/211a7953a0b9a737f3d8eb49b11ec094ea0265ee) | Tooling template, argparse CLI |
| [thatAxelGuy/python-uv-template](https://github.com/thatAxelGuy/python-uv-template/tree/406abbcb8ec9043ba0697b836883f6cb3775b88e) | Starter with parameterless entry point |
| [Tianbe/python-template](https://github.com/Tianbe/python-template/tree/54f1a499067c05e6d9d01ac122f514c3b7c31035) | Starter with logging and metadata lookup |
| [stalker200619/unit-converter](https://github.com/stalker200619/unit-converter/tree/8148d233169d125cfc6c60db2ae9c958cba08e6b) | Untyped conversion functions |
| [tasin-ishraq/calculator-python](https://github.com/tasin-ishraq/calculator-python/tree/ed6a7778fcb28b4ef6a1af103c3ae0d15557f74d) | Untyped arithmetic functions |
| [mmecius/calculator_tm](https://github.com/mmecius/calculator_tm/tree/bbb7e8659f689b2bb1346ee4a28271876e823703) | No suitable typed function identified in signature scan |
| [tahayparker/vibesum](https://github.com/tahayparker/vibesum/tree/4c49fb11ff8587682c54a3477318363c4b6971a4) | AI integration with external dependencies |
