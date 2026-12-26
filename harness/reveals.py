"""Replay the supplemental mypy 1.20.2 cases without changing the basic score."""

import json
import sys
from pathlib import Path

from common import ROOT
from score import check


def replay(binary):
    # All ten TypeCheckSuite builds used the same three stubs as basic case 0.
    stubs = json.loads((ROOT / "cases.json").read_text())[0]["stubs"]
    cases = json.loads((ROOT / "reveals.json").read_text())
    return [check(binary, dict(c, flags=[], cache=False, stubs=stubs)) for c in cases]


if __name__ == "__main__":
    rows = replay(Path(sys.argv[1]).resolve())
    for row in rows:
        if not row["exact"]:
            print(json.dumps(row))
    passed = sum(row["exact"] for row in rows)
    print(f"{passed}/{len(rows)} supplemental cases exact in both modes")
    sys.exit(not (passed == len(rows) == 10))
