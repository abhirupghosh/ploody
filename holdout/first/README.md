# Click v1: first attempt, 2026-12-26 UTC

**The frozen ploody candidate could not check Click.** It returned exit 3
(`UNSUPPORTED`, empty stdout) for every project and every individual probe.
It therefore supplied no diagnosis of the update or its reversal. This is
not a clean result and there is no ploody speed comparison.

## What changed

A = 8.1.7, B = 8.1.8, A′ = restored 8.1.7. Each cell describes one
invocation, identical across all ten cycles after working-root normalization.
E = errors, W = warnings. Native rules differ; counts do not measure accuracy.

| Project or startup | A | B | A′ | Completed per state under frozen scorer |
|---|---:|---:|---:|---:|
| ploody | unsupported | unsupported | unsupported | 0/10 |
| mypy, cold reference | 1 E | clean | 1 E | 10/10 |
| ty | 9 E, 23 W | 11 E, 22 W | 9 E, 23 W | 10/10 |
| Pyright | 13 E, 7 W | 12 E, 7 W | 13 E, 7 W | 10/10 |
| Pyrefly¹ | 0 E, 66 suppressed | 0 E, 68 suppressed | 0 E, 66 suppressed | 0/10 |
| basedpyright¹ | 96 E, 1648 W | 95 E, 1662 W | 96 E, 1648 W | 0/10 |
| dmypy, warm | 1 E | clean | 1 E | 10/10 |
| dmypy, prime only | 1 E | — | — | 10/10 on A |

¹ **Frozen scorer limitations, not crashes.** All 30 Pyrefly calls exited
0. Their stderr included a parenthesized suppression count not accepted by
the frozen parser. All 30 basedpyright calls exited 1. Its native summary
includes file-level import-cycle errors without line/column (10 → 9 → 10);
the parser counted only located errors (86 throughout). The table transcribes
their native summaries separately. The original report retains all 60
`malformed` classifications, without timing summaries or rescoring.

### Compatibility and stability

Cold mypy agreed with itself 10/10 in each state. Its entire A finding,
removed in B and restored exactly in A′, was:

```text
click/core.py:1607:20: error: Incompatible return value type (got "_Wrapped[[VarArg(Any), KwArg(Any)], Any, [VarArg(Any), KwArg(Any)], Any]", expected "F")  [return-value]
```

- Warm dmypy matched exit and ordered diagnostics 10/10 in each state,
  including both changes. No missing, extra or unexpected diagnostics.
  Each cycle kept one PID and start time from prime through A′; all ten stopped.
- ploody project agreement: **0/10 in each state**. Probes: **0/16
  supported, 0/16 exact** in every cycle and state, no unstable files.
  All 480 were non-answers, including probes whose reference had no errors.
  No comparable diagnostic set exists to score as missing or extra.
- Raw review found no inconsistent repeats or A vs A′ drift for any tool,
  including the two rejected formats, after separating daemon startup
  and normalizing the working root. No blocked slots, timeouts or signals.
  All 210 project calls (30 warm), 10 primes and 480 probes are retained.

### Coverage

Every project requested the same 16 paths. In every state, mypy and dmypy
named one path with a finding on A/A′ and none on B. Diagnostic locations
named 8 paths for ty, 10 for Pyright and 16 for basedpyright. These counts
come from the raw locations, **not** the reducer's incomplete ty path
extraction. Pyrefly and ploody named no diagnostic paths. A path with a
finding is not evidence of full analysis. Other file and import coverage
is unknown.

Pyright reported missing module source for colorama once and
typing_extensions six times per invocation. basedpyright reported those
as errors plus a missing importlib_metadata import. The target Python
environment was intentionally empty. Do not infer equivalent import
resolution or suppression behavior from other tools' silence.

### Wall time, milliseconds

Median [min–max], ten consistent completions per cell, rounded to 0.01 ms.
These include startup or daemon IPC, not edits, verification or scoring.
Rows perform different work. No pooled speedups, probe totals or rankings.

| Mode | A | B | A′ |
|---|---:|---:|---:|
| mypy cold | 1932.97 [1467.43–3249.06] | 1725.20 [1523.08–3589.06] | 1694.58 [1529.70–2157.19] |
| ty | 172.91 [166.85–228.06] | 198.84 [163.59–230.24] | 229.78 [182.30–308.20] |
| Pyright | 6071.51 [5918.75–8961.05] | 6509.63 [5867.25–7636.43] | 5961.73 [5510.94–6768.70] |
| dmypy warm | 137.92 [105.12–246.81] | 547.32 [480.45–960.05] | 740.87 [623.97–1336.76] |
| dmypy prime | 1997.68 [1821.77–3788.16] | — | — |

## Provenance and exposure

One offline attempt, 23:09:35–23:19:14 UTC. The [original protocol](../README.md)
and owner-approved [replay correction](../run/README.md) were followed
using the published [freeze](https://github.com/abhirupghosh/ploody/tree/a8f0126530b95858406a4caf9e6b6d7a976013d2/holdout/run)
and candidate `9b39b80c560ff47a40077a8365dbd9d585f4fc90`, not a newer
development build. The [pre-run record](../run/record.json) SHA-256 was
`5990941d5fb1943a9b2633e5b2ba6458b978581f410dc14818f07d9e347954d6`.
The clean checkout, private archive and executable, installed tree,
source hashes, host and byte-for-byte plan matched before opening;
load was remeasured as specified. No further changes, retries or exclusions.

Before opening, the coordinating agent attested to no known checker
exposure to either snapshot during development, only manifest verification
and unrelated synthetic tests. **Knowledge-based, not an independent audit.**
Afterward it reported that separate development setup installed Click 8.5.1
transitively and removed it before builds or checks, not either holdout
version. No known holdout exposure from that installation. This deliberate
sample is now regression data; no future rerun is a fresh holdout.

## Audit without running a checker

[Record](record.json) · [exact plan](../run/plan.json) · [console](console.txt) ·
[daemon stops](stops.jsonl) · [raw JSONL](raw.jsonl.gz) · [unchanged scorer report](report.json.gz)

Join raw and report answers to plan slots by zero-based order, then command
to argv and state to manifests. Raw streams include every native finding,
even when rejected by the scorer. For example, cycle 0 orders 12–14 are
Pyrefly and 15–17 basedpyright. Compare adjacent orders within each triplet
for the full native A → B and B → A′ changes. The report also contains
per-cycle ordered changes for accepted outputs.

```sh
# From holdout/first, with CPython 3.12.16
sha256sum -c SHA256SUMS
d=$(mktemp -d)
cp ../run/plan.json "$d/"
gzip -dc raw.jsonl.gz > "$d/raw.jsonl"
gzip -dc report.json.gz > "$d/report.json"
python3.12 ../run/score.py "$d" | cmp - "$d/report.json"
```
