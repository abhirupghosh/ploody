"""Development-only Tomli-W replay with untyped bodies enabled on both CLIs."""
import argparse
import difflib
import json
from pathlib import Path
import shlex
import tempfile

import replay

REPO = "hukkin/tomli-w"
EXPECTED = replay.HERE / "matched-1517b0b.json"


def adapter(work, checker):
    # Keep the historical runner, mutation and mypy command intact. Insert
    # native options after --cli for both project and single-root invocations.
    script = work / "matched-check"
    script.write_text(
        '#!/bin/sh\n'
        '[ "$1" = --cli ] || exit 2\n'
        'shift\n'
        f'exec {shlex.quote(str(checker))} --cli --check-untyped-defs --explain-unsupported "$@"\n'
    )
    script.chmod(0o700)
    return script


def compare(checker):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        root = replay.fetch(work, REPO)
        states = replay.replay(root, adapter(work, checker))

    historical = json.loads((replay.HERE / "raw-f732e8e.json").read_text())[REPO]
    revision, _ = replay.PROJECTS[REPO]
    if revision != historical["revision"]:
        raise SystemExit("Tomli-W revision changed")
    for phase, reference in historical["states"].items():
        for key in ("files", "mypy"):
            if states[phase][key] != reference[key]:
                raise SystemExit(f"{phase}: historical {key} changed: {states[phase][key]}")
    return {REPO: dict(revision=revision, states=states)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checker", type=Path, default=replay.HERE.parents[1] / "check")
    parser.add_argument("--dump", action="store_true", help="print rather than compare evidence")
    args = parser.parse_args()
    actual = json.dumps(compare(args.checker.resolve(strict=True)), indent=2) + "\n"
    if args.dump:
        print(actual, end="")
        return
    expected = EXPECTED.read_text()
    if expected != actual:
        print("".join(difflib.unified_diff(expected.splitlines(True), actual.splitlines(True))))
        raise SystemExit("Matched evidence changed; review coverage and diagnostics")


if __name__ == "__main__":
    main()
