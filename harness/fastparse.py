"""Replay the frontend subset using the same two oracles as check-basic."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from common import ENV, ROOT
from freeze import capture, cli
from score import check


CASES = [
    "testFastParseInvalidTypeComment",
    "testFastParseFunctionAnnotationSyntaxError_no_native_parse",
    "testFastParseFunctionAnnotationSyntaxErrorSpaces_no_native_parse",
    "testFastParseInvalidFunctionAnnotation",
    "testFastParseTypeWithIgnore",
    "testFastParseVariableTypeWithIgnore",
    "testFastParseVariableTypeWithIgnoreNoSpace",
    "testFastParseVariableTypeWithIgnoreAndComment",
    "testFastParseVariableCommentThenIgnore",
    "testFasterParseTooManyArgumentsAnnotation",
    "testFastParserShowsMultipleErrors",
]


def replay(binary):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "cases.json"
        subprocess.run(
            [sys.executable, __file__, "collect", path],
            cwd=ROOT / "upstream",
            env={**ENV, "PYTHONPATH": str(ROOT / "upstream")},
            check=True,
        )
        cases = json.loads(path.read_text())
    for case in cases:
        case["cli"] = cli(case["files"], case["flags"])
    failures = []
    for case in cases:
        result = check(binary, case)
        if not result["exact"]:
            failures.append((result, case["fixture"], case["cli"]))
    if failures:
        raise SystemExit(json.dumps(failures, indent=2))
    print(f"{len(cases)} fastparse cases exact in both fixture and CLI modes")


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        prefix = "mypy/test/testcheck.py::TypeCheckSuite::check-fastparse.test::"
        capture([prefix + name for name in CASES])
    else:
        replay(Path(sys.argv[1]).resolve())
