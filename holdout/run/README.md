# Click v1 — pre-run record, 2026-12-26

**Proposed correction, not approval to open.** No checker has seen either
snapshot in this work. Preparation was limited to fetching, hashing, enumerating
paths and verifying the edit count. No source screening. No known earlier
checker exposure in this development cycle; the release owner must confirm
that before authorizing an independent run. These are public inputs.

## Decision required before any run

Keep the [original protocol](../README.md) at
`5e990df0289ec264da0c16abeba701102cc2fd48` intact. Its literal environment
could not be installed. On 2026-12-26 PyPI returned 404 for
[pathspec 1.2.0](https://pypi.org/pypi/pathspec/1.2.0/json); the index had
1.2.0rc1 but not the final. Independently, the librt 0.17.0 CPython 3.12
Linux wheel declares `Requires-Dist: mypy_extensions>=1.2.0`, conflicting
with 1.1.0. Do not bypass the resolver or treat an RC as the final.

Propose the already-used packaging replay environment for **both** mypy
modes, not a version selected from holdout performance:

| Wheel | Original | Proposed |
|---|---|---|
| mypy (compiled) | 1.20.2 | 1.20.2 |
| mypy-extensions | 1.1.0 | 1.1.0 |
| pathspec | 1.2.0 | 1.0.0 |
| librt | 0.17.0 | 0.8.0 |
| typing-extensions | 4.16.0 | 4.15.0 |

Also correct a premise, not the matrix: the supplied candidate accepts
multiple paths. It iterates them in check_project, and reported diagnostics
from multiple unrelated synthetic files. Keep every actual project outcome
(including any refusal) **and** every individual probe. Neither acceptance
nor silence certifies complete coverage. No other version, rule or workload
change. No rankings. If this amendment is declined, stop; any alternative
requires a new published pre-run record.

## What is frozen

- [record.json](record.json) binds the schedule, host, runner Git revision,
  protocol files, installer, scorer, tool installation and [build provenance](provenance.json).
  The release build details come from the supplied validation log and candidate
  Makefile. Archive SHA-256, embedded revision and extracted executable
  SHA-256 were checked locally. No release bytes are included.
- [plan.json](plan.json) is the exact pre-expanded argv dictionary and
  zero-based execution order; join each slot's command key to argv, state
  to manifests, and use cwd and home literally. Environment is the listed
  map plus HOME=home, XDG_CACHE_HOME=home/cache and
  MYPY_CACHE_DIR=home/cache/mypy. Stop commands are maintenance after warm
  A′, not observations. The 220 project/startup slots precede 480 probes.
- [Wheel SHA-256s](wheels.sha256) include ty 1.5.0 and Pyrefly 1.5.3.
  Separate npm locks pin [Pyright](pyright/package-lock.json) 1.1.414 and
  [basedpyright](basedpyright/package-lock.json) 1.40.3 by tarball URL and
  SHA-512; optional Darwin fsevents is not installed on Linux. The installed
  digest covers sorted absolute paths, file hashes and symlink targets under
  the tool root (including the wheelhouse). CPython, Node and the mounted
  SQLite library have separate executable/library hashes.
- Use the same quiet VM and pinned Ubuntu container; the host's glibc 2.35
  cannot load this binary (GLIBC_ABI_DT_RELR). No loader shim. Load averages
  are recorded again, not expected to be constant. Check quietness before
  opening; the VM cannot establish physical CPU exclusivity.

## Reproduce without opening

Run from this directory in a clean checkout, with the frozen pyenv CPython
at the path below, Node and npm on PATH, a trusted private archive outside
the checkout, and Docker. Use fresh destinations, never overwrite an attempt.
Only installation and the protocol preparer need the network; pre-pull the
image in provenance.json. The scripts do not install the workload.

```sh
P=/home/ubuntu/.pyenv/versions/3.12.16/bin/python3
./install.sh /absolute/private/ploody-linux-x86_64.tar.gz
"$P" -m unittest discover -s ..
"$P" -m unittest discover -s .
./sandbox.sh synthetic /tmp/synthetic-proof
"$P" score.py /tmp/synthetic-proof > /tmp/synthetic-proof/report.json
"$P" ../prepare.py /tmp/click-v1
./sandbox.sh freeze /tmp/bytes-only
cmp plan.json /tmp/bytes-only/plan.json
```

Synthetic mode never mounts the inputs. It uses a generated demo package
with 16 files and a marker, changing 13 integer assignments to strings
and restoring them. It also exercises a short timeout with a detached
child. Freeze mode only verifies bytes and generates a plan; compare records
excluding load. For exact replay use the published Git checkout, not a
squash that changes the recorded runner revision.

## Only after separate written approval and publication

The launch interface is `./sandbox.sh approved-run ABSOLUTE_NEW_OUTPUT REVIEWED_RECORD_SHA256`.
The checksum is an integrity interlock, **not authorization**. Verify the
published commit and record out of band. Any mismatch requires stopping,
not editing the record. Never mount the workload for a rehearsal. Run once;
retain the output and outer console on failure. The isolated runner is PID 1
and cleans up even detached children. Cold caches are unique; mypy's is
removed after each call. Warm rows require the prime's live PID and Linux
start ticks; failures do not become cold replacements.

Run `score.py OUTPUT` with the same Python after the attempt. Publish the
record, plan, raw.jsonl (order joins to plan; UTF-8 with surrogateescape,
negative exits are signals), per-cycle stop logs, report, deviations and
any interruption reason. Do not publish the private package or working trees.
A missing suffix is not run. Review raw streams for skips, unresolved imports,
unknown formats and coverage before making any claim. Diagnostic paths
confirm findings only, never a count of files fully analyzed. Native output
is retained by line, not translated to mypy. For compatible rows a diagnostic
is the full rendered line, preserving codes, messages, notes and duplicates
within each file. Differences are ordered edits; unstable repeats suppress
timings, and one failed or inconsistent cold reference removes agreement
for that state. Wall arrays are min, median, max in ns. No probe times are
aggregated. Once opened, publish even broken attempts; corrections are
regression runs, not new holdouts.

## Verification evidence

[Full synthetic rehearsal summary](synthetic.json): all 700 slots recorded,
ten distinct daemon lifetimes, no warm restarts, ten clean stops. The
standalone timeout test killed a detached child. Pyrefly reported zero
errors even on synthetic B under its default preset; no flags were changed.
This is plumbing evidence, not evidence of equal work. The summary hashes
bind the separately supplied synthetic logs and report. Six runner/reducer
tests and the two original preparer tests passed offline; pip check passed
in all four venvs.
