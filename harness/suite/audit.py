"""Inspect one case, or replay every published invocation without mypy."""

import argparse
import gzip
import json
from pathlib import Path

from replay import PREFIX, execute, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--case", help="check-file.test::testName")
    group.add_argument("--binary", type=Path)
    args = parser.parse_args()
    packed = (args.report / "nodes.json.gz").read_bytes()
    summary = json.loads((args.report / "summary.json").read_bytes())
    if sha(packed) != summary["nodes_sha256"]:
        raise ValueError("Wrong evidence archive")
    data = json.loads(gzip.decompress(packed))
    rows = data["rows"]
    blobs = data["blobs"]

    def sources(row):
        return {name: blobs[key] for name, key in row.get("inputs", {}).items()}

    if args.case:
        row = rows[PREFIX + args.case]
        print(json.dumps(dict(row, inputs=sources(row)), indent=2))
        return
    binary = args.binary.resolve()
    changed = 0
    executed = 0
    for node, row in rows.items():
        if "actual" not in row:
            continue
        executed += 1
        (expected,) = row["expected"]
        status, actual = execute(
            binary, sources(row), row["flags"], expected["stdout"], expected["exit"]
        )
        if (status, actual) != (row["status"], row["actual"]):
            changed += 1
            print(json.dumps(dict(node=node, status=status, actual=actual)))
    print(f"{changed} changed of {executed} replays")
    if changed or executed != summary["totals"]["executed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
