# Tomli-W 1.2.0: matched function checking

**Ploody still gives no project result.** On [f504be5](https://github.com/abhirupghosh/ploody/commit/f504be54531eb6d5c5c29c82c055ae6aaa64ac92)
after #116, the project and isolated benchmark now stop at benchmark/run.py:4:1
(pathlib) in all three states. These six explanations are the only differences
from the pinned output below. The live command reports them; the strict
snapshot check intentionally fails on this build.

## Recorded result on 1517b0b

On merged main
[1517b0b](https://github.com/abhirupghosh/ploody/commit/1517b0b47736b605ae3516128fff09059bd2b9ef)
(including [#115](https://github.com/abhirupghosh/ploody/pull/115)), both tools
get `--check-untyped-defs`. The [historical replay](README.md) gives it only
to mypy. This matters because all three calls are in unannotated functions:
`test_array_indent_override` and `test_negative_indent`. Without the option,
ploody can refuse a body rather than silently skip it.

| State | mypy 1.20.2 exit / errors | ploody project | Native individual roots supported |
| --- | --- | --- | --- |
| Clean | 0 / 0 | 3 unsupported | 3/10 |
| Broken | 1 / 3 | 3 unsupported | 3/10 |
| Repaired | 0 / 0 | 3 unsupported | 3/10 |

- Mypy reports `Unexpected keyword argument "indent" for "dumps"` [call-arg]
  at tests/test_style.py:280:9 and :293:9 and tests/test_invalid.py:22:9.
  Each has a definition note naming tomli_w._writer. Repair restores the
  exact clean result.
- Ploody stops at benchmark/run.py:5:1 (timeit) in every project check.
  No partial diagnostics are published. The two caller files also fail
  individually: unsupported expression at test_style.py:7:28 and unsupported
  datetime import at test_invalid.py:1:1. None of the three calls is verified.
- Only `src/tomli_w/{__init__,_writer}.py` and the empty `tests/__init__.py`
  return 0 and SUPPORTED individually: **2/9 nonempty**, no nonempty test.
  The historical snapshot had 1/10 overall. Rerunning the historical
  Tomli-W settings on **this same binary** also supports 3/10 throughout:
  the coverage increase isn't attributable to the flag. Without it, the
  first refusal in test_style.py is instead an unchecked body at 7:5.

**Matching the flag does not match providers.** Mypy uses its bundled typeshed
and the [pinned installed packages and stubs](requirements.txt). Ploody sees
the same project files but does not discover site-packages automatically;
it uses local resolution and limited native models (including selected
datetime imports in the writer), not mypy's provider graph. No extra source
or dependency roots, substitute stubs, suppressed imports or edited callers.
Individual roots can follow imports; their results are not project coverage.

## Reproduce from the repository root

Use the [build prerequisites](../../README.md), uv, CPython 3.12 and network
access. For the exact checker revision, build 1517b0b in a separate checkout
and replace /path/to/1517b0b/check below with its absolute binary path.

```sh
make crossfile-matched
uv run --isolated --no-project --python 3.12 --with-requirements evidence/crossfile/requirements.txt \
  python evidence/crossfile/matched.py --checker /path/to/1517b0b/check --check-snapshot
python3.12 evidence/crossfile/test_matched.py  # offline argument test
```

The [runner](matched.py) reuses the checksum-verified archive, sorted ten
Python files, writer-only `dumps` rename (indent → indent_width), byte repair
and mypy invocation from [replay.py](replay.py). It runs only Tomli-W, not the
starter screens. Every native invocation uses
`--cli --check-untyped-defs --explain-unsupported`; explanations identify
the first refusal, not an exhaustive list of blockers.

Both commands using the archive check every manifest and full mypy result
against [historical evidence](raw-f732e8e.json). The make target uses `--dump`:
it prints current results, including native changes, without updating evidence.
For JSON alone, use the uv command with `--checker ./check --dump` instead
of the pinned checker and snapshot option. Invalid native exits or markers
fail either mode. Only `--check-snapshot` requires byte-for-byte agreement
with the [1517b0b dump](matched-1517b0b.json), including exits, stdout,
stderr, notes and refusal reasons. Agreement means reproduction, not parity.
For the same-build control use the historical guide's dump command and
inspect its Tomli-W entry. This is an inspected development example only,
not a score or performance comparison.
