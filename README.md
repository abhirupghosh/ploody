# ploody

ploody is an **experimental single-file Python type checker** written in
[Blood](https://github.com/anomalyco/blood). It reads Python source without
running it. Try it on small examples; keep mypy as your authority. Even a
supported result can be wrong. **Project checking is unsupported.**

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
See [manual build instructions](CONTRIBUTING.md#manual-build).
Once built, `./check` needs neither Python nor Blood nor network access.

## Read a result

Check **one** file at a time. Use `./check` in the source checkout or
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

The last example uses `list[int]` and indexing, outside the subset. An unreadable
file, unknown option or multiple paths can also give exit 3. Check your invocation
before reporting missing support. There is no syntax-error reporting mode.

## Reproduce the evidence

Run these independently from the source checkout root after `make demo` (not from the archive):

| Command | Additional requirements | What a successful run confirms |
| --- | --- | --- |
| `make test` | CPython 3.12 as `python3.12` | Blood checks, lint, unit and smoke tests, then the [frozen score](score.json): 27/46 exact matches and six separate controls |
| `make challenge` | [uv](https://docs.astral.sh/uv/) and network access | [PyPA packaging #853](https://github.com/pypa/packaging/pull/853): mypy errors go 5 → 1 → 5; ploody supports 0/16 files in every state |

These are **development examples, not blind tests** or estimates of Python
coverage. The 46 cases come from one basic mypy test file. All 19 misses
returned unsupported in both modes, including two unverified cache cases.
The challenge passes when it reproduces the [recorded unsupported
results](evidence/raw.json), not when ploody matches mypy.

Neither command measures speed. In the [mypy repository pilot](repository.json),
ploody rejected the whole project and [112 of 113 individual roots](coverage.json).
There is no ploody project timing to rank against mypy. See the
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

## What is checked

The lexer tracks indentation and byte positions. A declaration pass records base
classes, constructors and signatures, then a second pass checks expressions and
statements in module and function scopes. Rules include nominal single inheritance,
simple quoted references, simple variable and function type comments, positional
calls, limited literal inference, assignments and returns. The subset recognizes
the built-in nominal primitives directly, import typing and from typing import Any;
there is no general import resolution. A narrow set of non-narrowing guards is
accepted, not Python control-flow analysis. Unrecognized constructs abort the check
instead of emitting the diagnostics from a partially parsed file.

Do not rely on the marker as a proof of equivalence outside the measured cases.
The parser is not a syntax validator. It assumes ordinary ASCII names, spaces,
one statement per line, simple literals, and no unusual binding or shadowing.
It does not model general flow-sensitive narrowing, all redefinitions, the full
typing runtime or typeshed. There is no support for generics, overloaded or keyword
calls, most methods, plugins, caches, projects or arbitrary Python.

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

## License

ploody is available under the [MIT License](LICENSE).
The [mypy fixture license](harness/MYPY-LICENSE), [Blood MIT license](licenses/Blood-MIT.txt)
and [third-party notices](licenses/THIRD-PARTY-NOTICES.md) apply to their
respective upstream materials. Packaging source is fetched, not bundled.
