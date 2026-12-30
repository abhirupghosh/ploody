"""Separate --warn-unreachable replay; never rescore or update frozen rows."""

import argparse
import gzip
import json
import re
from pathlib import Path

import oracle
import replay

ROOT = Path(__file__).parent
FLAG = "--warn-unreachable"
DIRECTIVE = "# flags: " + FLAG
COHORT = "8d4b3222898e739f30562ab36f68d25991ab11b42371aa53ec8cb3dcfcb09569"
# Sorted ID -> [complete option snapshot, path -> sanitized file SHA256].
INPUTS = "5288a9375a530a647af4c12beb100a04fea68c3fdf2bcdd29da7cf350810c225"


def digest(value):
    return replay.sha(json.dumps(value, sort_keys=True).encode())


def cohort(rows, frozen):
    ids = sorted(
        k for k, v in rows.items() if DIRECTIVE in v.get("main", "").splitlines()
    )
    if len(ids) != 263 or digest(ids) != COHORT:
        raise ValueError("Unexpected warning cohort")
    for node in ids:
        ref = frozen[node]
        if (ref["status"], ref.get("reason")) != (
            "unadapted",
            "options",
        ) or "actual" in ref:
            raise ValueError(f"Not a frozen option exclusion: {node}")
    return ids


def prepare(before, after, ref, defaults, blobs):
    if before["status"] != "passed" or after["status"] != "passed":
        raise ValueError("Oracle did not pass twice")
    if after["main"] != oracle.clean(before["main"]) or after["files"] != {
        path: oracle.clean(text) for path, text in before["files"].items()
    }:
        raise ValueError("Source drift")
    if re.findall(r"^# flags.*$", after["main"], re.M) != [DIRECTIVE]:
        raise ValueError("Unexpected flags")

    # The complete pinned cohort is single-step. Never compare just the last
    # run, or let a later incremental case enter through a matching first run.
    for row in (before, after):
        if (
            len(row["runs"]) != 1
            or row["runs"][0]["operations"]
            or row["runs"][0]["step"] != 0
            or any(
                row[k]
                for k in (
                    "cache",
                    "artifacts",
                    "targets",
                    "stale",
                    "rechecked",
                    "deletes",
                )
            )
        ):
            raise ValueError("Incomplete step contract")
    old, run = before["runs"][0], after["runs"][0]
    for key in ("step", "sources", "options", "expected", "blocker", "diagnostics"):
        if old[key] != run[key]:
            raise ValueError(f"Oracle drift: {key}")
    # Checkout paths can differ; compare every resolved module's contents.
    if {k: oracle.clean(t) for k, (_, t) in old["stubs"].items()} != {
        k: t for k, (_, t) in run["stubs"].items()
    }:
        raise ValueError("Stub drift")
    expected = replay.expectation(old)
    if run["diagnostics"] != old["expected"] or [expected] != ref["expected"]:
        raise ValueError("Oracle output differs from frozen expectation")

    opts = run["options"]
    version = opts["python_version"]
    if version not in ([3, 9], [3, 10]) or opts != dict(
        defaults,
        warn_unreachable=True,
        python_version=version,
        python_executable=None,
        error_summary=True,
    ):
        raise ValueError("Unexpected mypy settings")
    info = dict(expected=[expected], options=opts, diagnostics=run["diagnostics"])
    adapted = replay.inputs(after, opts)
    if version != [3, 9]:
        return dict(info, status="unadapted", reason="python 3.10")
    if isinstance(adapted, str):
        return dict(info, status="unadapted", reason=adapted)
    files, flags = adapted
    if flags:
        raise ValueError("Unexpected additional flags")
    tree = {}
    for path, text in files.items():
        key = replay.sha(text.encode())
        blobs[key] = text
        tree[path] = key
    return dict(info, inputs=tree, flags=[FLAG])


def plan(original, sanitized):
    summary = json.loads((ROOT / "revised/summary.json").read_bytes())
    packed = (ROOT / "revised/nodes.json.gz").read_bytes()
    if replay.sha(packed) != summary["nodes_sha256"]:
        raise ValueError("Wrong frozen evidence")
    frozen = json.loads(gzip.decompress(packed))
    for capture in (original, sanitized):
        for field in ("dependencies", "requirements", "python"):
            if capture[field] != summary[field]:
                raise ValueError(f"Wrong oracle environment: {field}")
        if (
            capture["other"] != frozen["other"]
            or capture["rows"].keys() != frozen["rows"].keys()
        ):
            raise ValueError("Inventory drift")
    before, after = original["rows"], sanitized["rows"]
    ids = cohort(before, frozen["rows"])
    cohort(after, frozen["rows"])
    defaults = after[oracle.PREFIX + "check-basic.test::testEmptyFile"]["runs"][0][
        "options"
    ]
    rows, blobs = {}, {}
    for node in ids:
        try:
            rows[node] = prepare(
                before[node], after[node], frozen["rows"][node], defaults, blobs
            )
        except ValueError as exc:
            raise ValueError(f"{node}: {exc}") from exc
    manifest = {
        k: [v["options"], v["inputs"]] for k, v in rows.items() if "inputs" in v
    }
    if digest(manifest) != INPUTS:
        raise ValueError("Warning input or settings drift")
    return rows, blobs


def execute(binary, row, blobs):
    files = {p: blobs[key] for p, key in row["inputs"].items()}
    (expected,) = row["expected"]
    status, actual = replay.execute(
        binary, files, row["flags"], expected["stdout"], expected["exit"]
    )
    if (status == "exact") != (actual == expected):
        raise ValueError("Inconsistent checker classification")
    row.update(status=status, actual=actual)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "original", "sanitized", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    rows, blobs = plan(
        replay.load(args.original, "original"), replay.load(args.sanitized, "sanitized")
    )
    binary = args.binary.resolve()
    fingerprint = replay.sha(binary.read_bytes())
    controls = replay.controls(binary)
    for row in rows.values():
        if "inputs" in row:
            execute(binary, row, blobs)
    if replay.sha(binary.read_bytes()) != fingerprint:
        raise ValueError("Binary changed during replay")
    counts, reasons = replay.summarize(rows)
    packed = gzip.compress(
        json.dumps(dict(rows=rows, blobs=blobs), sort_keys=True).encode(), mtime=0
    )
    summary = dict(
        pin=oracle.PIN,
        binary=fingerprint,
        controls=controls,
        cohort=COHORT,
        inputs=INPUTS,
        totals=counts["all"],
        reasons=reasons,
        nodes_sha256=replay.sha(packed),
    )
    args.output.mkdir()
    (args.output / "nodes.json.gz").write_bytes(packed)
    (args.output / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n"
    )
    print(summary["totals"], dict(reasons))


if __name__ == "__main__":
    main()
