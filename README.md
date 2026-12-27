# ploody

**28/46 basic mypy cases and 11 selected module cases match exactly.
0/16 Python files supported in
[PyPA packaging #853](https://github.com/pypa/packaging/pull/853).**
These are specific workloads, not estimates of general Python coverage.

ploody is an **experimental Python type checker** written in
[Blood](https://github.com/anomalyco/blood). It reads Python source without
running it. Try it on small examples; keep mypy as your authority. Even a
supported result can be wrong. It follows some [imports](#import-roots),
but does not check arbitrary Python projects.

## Try a Linux archive

If you have a candidate and its checksum from a trusted source, on Linux
x86-64 with glibc 2.34+ run these commands from the directory containing
both files. Otherwise, [build from source](#try-it-from-source).

```sh
sha256sum -c ploody-linux-x86_64.tar.gz.sha256 &&
tar xzf ploody-linux-x86_64.tar.gz &&
cd ploody-linux-x86_64 &&
./ploody --cli examples/clean.py
```

Expect `SUPPORTED` and exit 0. See the [quick start](QUICKSTART.md) (README.md inside the archive) for
installation, intentional errors and unsupported input.

## Try it from source

On **Ubuntu 24.04 x86-64**, with network access:

```sh
sudo apt-get update
sudo apt-get install -y git build-essential clang curl ca-certificates
git clone https://github.com/abhirupghosh/ploody.git
cd ploody
make demo
```

The first build downloads Blood v0.0.23 into `.tools/` and checks the archive's
SHA-256. The demo should print `Clean, error and unsupported checks passed`,
then show [a short Python file](examples/demo.py) and **two intentional errors**.
Every Cat is an Animal, but not every Animal is a Cat. Line 7 assigns an Animal
to a Cat variable (`[assignment]`); line 8 passes one to `adopt` (`[arg-type]`).
`make demo` succeeds when the examples behave as expected.

For other Linux x86-64 setups, use glibc 2.34+, GNU Make, Clang 16+ as `clang`,
a C development environment, curl, tar, gzip, cmp and sha256sum.
See [manual build instructions](#manual-build).
Once built, `./check` needs neither Python nor Blood nor network access.

## Read a result

Pass one or more explicit `.py` or `.pyi` files to `--cli`. Use `./check` in the source checkout or
`./ploody` in the extracted archive. Diagnostics go to stdout
without a summary. Read the marker on stderr **and** the exit code: empty
stdout alone does not mean clean.

```sh
checker=./check  # use checker=./ploody inside the archive
for file in examples/clean.py examples/demo.py examples/unsupported.py; do
    echo "$file"
    status=0
    "$checker" --cli "$file" || status=$?
    echo "exit $status"
done
```

| Example | stderr | Exit | Meaning |
| --- | --- | ---: | --- |
| [clean.py](examples/clean.py) | `SUPPORTED` | 0 | No errors under ploody's rules |
| [demo.py](examples/demo.py) | `SUPPORTED` | 1 | Type errors; read stdout |
| [unsupported.py](examples/unsupported.py) | `UNSUPPORTED` | 3 | No result; check with mypy |

The last example fails on `items[0]`, not its `list[int]` annotation.
Try `"$checker" --cli --explain-unsupported examples/unsupported.py`
to see where checking stopped. An unreadable file, unknown option or conflicting
module paths can also give exit 3. Check your invocation
before reporting missing support. There is no syntax-error reporting mode.

**Exit 0 can include notes.** After setting `checker` above, try this in a
temporary directory:

```sh
work=$(mktemp -d)
printf 'x = None\nx = 1\nreveal_type(x)\n' > "$work/main.py"
"$checker" --cli "$work/main.py"
echo "exit $?"
```

Expect a note on line 3 (`Revealed type is "int"`), `SUPPORTED` and exit 0.
If any dependency is unsupported, the whole check returns exit 3 instead
of partial diagnostics. Don't count it as clean or as a type error.

## Reproduce the evidence

Run these independently from the source checkout root after `make demo` (not from the archive):

| Command | Additional requirements | What to expect |
| --- | --- | --- |
| `make test` | CPython 3.12 as `python3.12` | Blood checks, lint, unit and smoke tests, then the [frozen score](score.json): 28/46 exact matches and six separate controls |
| `make challenge` | [uv](https://docs.astral.sh/uv/) and network access | [PyPA packaging #853](https://github.com/pypa/packaging/pull/853): **expected nonzero exit** on the parent probe (1/16 vs frozen 0/16); see [why it stops](CONTRIBUTING.md#replay-a-real-change) |
| `make crossfile` | uv, CPython 3.12 and network access | [Tomli-W](evidence/crossfile/README.md) remains unsupported. **Expected nonzero exit** because two other [screening results changed](CONTRIBUTING.md#inspect-the-cross-file-replay). |

These are **development examples, not blind tests** or estimates of Python
coverage. The 46 cases come from one basic mypy test file. Of 18 misses,
17 returned unsupported in both modes. The remaining case matched the output
but earned no credit because cache metadata was not verified. Neither cache
case earns a point.

`make test` also replays [11 selected module cases](harness/modules.json) and
[10 supplemental inference and reveal cases](harness/reveals.json). These are
separate regression checks, not scores for entire upstream suites.
The packaging challenge is a comparison with the [frozen pilot](evidence/raw.json),
not a passing test for this revision. Only the initializer is supported
in isolation; the package as a whole still returns `UNSUPPORTED`.

For a broader view, see the [8,022-node fixture inventory](harness/suite/README.md).
It lists unsupported, unadapted and skipped cases alongside matches. Those
results are for the revisions named there, not a fresh score for this build,
and compare fixture output only, not CLI behavior.

None of these commands measures speed. In the **original single-file** [mypy repository pilot](repository.json),
ploody rejected the whole project and [112 of 113 individual roots](coverage.json).
That run cannot establish a project speedup. See the
[pilot results](RESULTS.md) for what the [five-line trials](paired.json) measure.

**Want to help?** [Contributing](CONTRIBUTING.md) shows how to inspect a
mismatch, report a public example or add a regression test.

## Rebuild a candidate

For an existing archive, check out the commit in its `REVISION` file.
Start with a clean Git checkout; tracked changes block packaging. With the source build
dependencies above plus Git, Bash, GNU coreutils, GNU tar and diffutils,
run `make test-package`. It builds committed HEAD twice in separate temporary
directories, downloads and verifies Blood each time, smoke-tests each extracted
installation and compares the archives byte for byte. Untracked files are
excluded. Use `make package` for a single build. Both write the tarball and
SHA-256 sidecar to `dist/`; neither publishes anything.

For matching bytes use the same host toolchain (tested on Ubuntu 24.04 with
Clang 18.1.3); system linker, libc and compression tool changes can affect
the digest. Run `make test` separately before handing off a new revision.

## Packaging reference: 5 → 1 → 5

The following table is historical. **`make challenge` stops on the first difference**
and does not reach patch or revert on this checker. With [uv](https://docs.astral.sh/uv/)
and network access, it downloads two checksum-pinned packaging snapshots into
a temporary directory. The full replay is designed to apply changes to
metadata, tags and version, then revert them.
The pinned mypy 1.20.2 reference uses Python 3.12 defaults, not project settings.

| State | mypy errors | ploody files supported |
| --- | ---: | ---: |
| Parent | 5 | 0/16 |
| Patch | 1 | 0/16 |
| Revert | 5 | 0/16 |

The command verifies today's baseline, **not parity**. Both revisions exit 1
in mypy. The four disappearing errors are in metadata; the missing
`_manylinux` import remains. See [diagnostics](evidence/raw.json) and
[replay notes](evidence/Replay.md). Daemon timings compare mypy with dmypy,
not ploody.

Start with a failing test for the first unsupported construct in metadata.
The goal is native project checks matching the reference in all three states,
including status, locations, codes, messages and notes in order within each
file. Do not skip imports, call mypy from the checker or count unsupported
as clean. The challenge flags changed probes for review; add a diagnostic
comparison before replacing the unsupported baseline.

## License

ploody is available under the [MIT License](LICENSE).
The [mypy fixture license](harness/MYPY-LICENSE), [Blood MIT license](licenses/Blood-MIT.txt)
and [third-party notices](licenses/THIRD-PARTY-NOTICES.md) apply to their
respective upstream materials. Packaging source is fetched, not bundled.

## Checker options

Use --fixture instead of --cli for the unit fixture's main module/line-only format.
Optional --warn-return-any and --cache-dir DIR precede the path. Cache paths are
accepted for harness compatibility only: every invocation checks from scratch.

## What is checked

The lexer joins parenthesized and backslash-continued lines while retaining
physical rows and one-based UTF-8 byte columns. It handles simple per-parameter
type comments, function signatures on the header or before the first body
statement, and bare or code-specific inline `# type: ignore`. An ignore can
suppress a diagnostic within its expression span, not an unsupported construct.
File-wide ignores, arbitrary type expressions and general syntax recovery are
not supported. See the [fastparse replay](harness/README.md) for the pinned subset.

A declaration pass records base
classes, constructors and signatures, then a second pass checks expressions and
statements in module and function scopes. Rules include nominal single inheritance,
simple quoted references, simple variable and function type comments, positional
calls, limited literal inference, assignments and returns. The subset recognizes
the built-in nominal primitives directly, import typing and from typing import Any;
it does not load typeshed. A narrow set of non-narrowing guards is
accepted, not Python control-flow analysis. Unrecognized constructs abort the check
instead of emitting the diagnostics from a partially parsed file.

Do not rely on the marker as a proof of equivalence outside the measured cases.
The parser is not a syntax validator. It assumes ordinary ASCII names, spaces,
one statement per logical line, simple literals, and no unusual binding or shadowing.
It does not model general flow-sensitive narrowing, all redefinitions, the full
typing runtime or typeshed. There is no support for generics, overloaded or keyword
calls, most methods, plugins, caches or arbitrary Python.

### Local imports

The checker follows top-level imports using each explicit file’s directory
in command-line order, walking up through regular packages with `__init__.py` or
`__init__.pyi`. It checks each dependency once before its importers. Package
initializers precede modules, and a local stub takes precedence over the
corresponding implementation. For example, `from .helpers import send as emit`
and `import pkg.helpers` make signatures available for calls like `emit(1)`
and `pkg.helpers.send(1)`. It never runs imported Python.

This is a local, acyclic subset: no site-packages, namespace packages, wildcard
imports or full stub export rules. Stub imports are private unless explicitly
re-exported with a same-name alias. Missing simple modules produce
`import-not-found` and a single help note. A dotted import with an unresolved
parent, an unmodeled standard library import, or a dependency available only
as an external fixture stub is unsupported rather than assumed missing.
Unsupported dependencies abort the whole check, with no
partial diagnostics.

## Manual build

Use [Blood v0.0.23](https://github.com/anomalyco/blood/releases/tag/v0.0.23)
with Clang 16+ (tested with Clang 18.1.8). Linux x86-64 compiler tarball SHA256:
22bc7b4896607dfc0d69dab91db54416b94367b81646e77d12054f682866ec9a.
Extract the toolchain intact and put its directory on PATH.

```sh
cd checker
export BLOOD_CPU=generic
blood check
blood test --release
blood lint
blood build --release -o ../check
cd ..
./smoke.sh
```

The source is in checker/. Blood's license and distribution notices are in
licenses/. The Python scripts are only for testing and measurement.

## Supplemental single-file measurements

To repeat: on Linux with GNU time and CPython 3.12, run
`python3 small_bench.py /absolute/path/to/compiled/mypy > repeat.json`
using the compiled mypy 1.20.2 wheel. The initial run used mypy-extensions 1.1.0,
pathspec 1.2.0, typing-extensions 4.16.0 and librt 0.17.0.

This generates one 1,005-line module (1,000 annotated calls), changes one argument
from Book to Shelf and reverts. The script pins both CLIs to one logical CPU,
alternates order, checks exact diagnostics and exit status every run, and verifies
both states again with fresh caches. It measures process startup through exit,
including GNU time overhead, with monotonic wall time and GNU time maximum RSS.
Percentiles use nearest rank. Both tools run as single processes. Only mypy caches.
See the [raw samples and summaries](small_bench.json).

This deliberately simple input exercises the **harness**, not equivalent amounts
of analysis. In particular, mypy loads stubs, runs a full frontend and maintains a
cache. Do not extrapolate timings or compute a repository speedup.
