"""Run from the pinned mypy checkout, once per phase, in fresh interpreters."""

import hashlib
import io
import tokenize
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PIN = "145a062651b5f9996b75ef32b7040bd2e885ed82"
PREFIX = "mypy/test/testcheck.py::TypeCheckSuite::"
SIZE = 8022


ANSWER = re.compile(
    r"(?:^|(?<= ))# +(?:[ENW]:(?:\d+:)? |Fail\b|This will actually reveal\b).*?(?= # |$)",
    re.M,
)


def clean(text):
    # Strip only comments, not marker-shaped strings. A tokenizer failure
    # leaves subsequent markers intact; replay refuses residual answers.
    if not ANSWER.search(text):
        return text
    lines = text.split("\n")
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type == tokenize.COMMENT:
                row, col = token.start
                line = lines[row - 1]
                comment = ANSWER.sub(lambda m: " " * len(m[0]), line[col:])
                # A second '#' must not become an active type directive.
                if comment.startswith(" ") and "#" in comment:
                    comment = "#" + comment[1:]
                lines[row - 1] = line[:col] + comment
    except (tokenize.TokenError, SyntaxError):
        pass
    return "\n".join(lines)


def encode(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=str)
    return str(value)


def inventory(items):
    public = {
        "testapi",
        "testcmdline",
        "test_config_parser",
        "testargs",
        "testdaemon",
        "testexportjson",
        "testpep561",
        "testreports",
        "teststubgen",
        "teststubtest",
        "testerrorstream",
        "testformatter",
        "test_find_sources",
        "testmodulefinder",
    }
    return {
        i.nodeid: "public-probe"
        if Path(i.nodeid.split("::")[0]).stem in public
        else "internal"
        for i in items
        if not i.nodeid.startswith(PREFIX)
    }


class Recorder:
    def __init__(self, sanitized):
        self.sanitized = sanitized
        self.rows = {}

    def pytest_collection_modifyitems(self, items):
        self.other = inventory(items)
        items[:] = [i for i in items if i.nodeid.startswith(PREFIX)]
        self.rows = {i.nodeid: {"runs": []} for i in items}
        if (
            len(items) != len(self.rows)
            or len(items) != SIZE
            or len(self.other) != 4476
        ):
            raise ValueError("Unexpected collection")

    def pytest_runtest_logreport(self, report):
        row = self.rows[report.nodeid]
        if report.failed:
            row.update(status="oracle_failure", reason=str(report.longrepr)[-1500:])
        elif hasattr(report, "wasxfail"):
            row["status"] = "xfail" if report.skipped else "xpass"
        elif report.skipped:
            row.update(status="skip", reason=str(report.longrepr))
        elif report.when == "call":
            row["status"] = "passed"

    def install(self):
        from mypy.test import data, testcheck

        parse = data.parse_test_case
        once = testcheck.TypeCheckSuite.run_case_once
        build = testcheck.build.build

        def prepare(case):
            parse(case)
            if self.sanitized:
                case.input = clean("\n".join(case.input)).split("\n")
                case.files = [(p, clean(s)) for p, s in case.files]
            self.rows[case.nodeid].update(
                main="\n".join(case.input),
                files=dict(case.files),
                cache=case.writescache,
                artifacts=case.output_files,
                targets=case.expected_fine_grained_targets,
                stale=case.expected_stale_modules,
                rechecked=case.expected_rechecked_modules,
                deletes=case.deleted_paths,
            )

        def record(suite, case, operations=None, incremental_step=0):
            run = dict(
                step=incremental_step,
                operations=[op._asdict() for op in operations or []],
            )
            self.rows[case.nodeid]["runs"].append(run)

            def observe(*args, **kwargs):
                run.update(
                    options=kwargs["options"].snapshot(),
                    sources=[(s.module, s.path) for s in kwargs["sources"]],
                )
                try:
                    result = build(*args, **kwargs)
                except testcheck.CompileError as exc:
                    run.update(blocker=True, diagnostics=exc.messages)
                    raise
                run.update(blocker=False, diagnostics=result.errors)
                run["stubs"] = {
                    name: [m.path, Path(m.path).read_text(encoding="utf8")]
                    for name, m in result.manager.modules.items()
                    if m.path.endswith(".pyi") and Path(m.path).is_file()
                }
                return result

            testcheck.build.build = observe
            try:
                once(suite, case, operations, incremental_step)
            finally:
                testcheck.build.build = build
                run["expected"] = (
                    case.output
                    if incremental_step < 2
                    else case.output2.get(incremental_step, [])
                )

        data.parse_test_case = prepare
        testcheck.TypeCheckSuite.run_case_once = record


def main():
    import pytest
    from importlib.metadata import distributions

    phase, output = sys.argv[1:]
    if phase not in ("original", "sanitized") or sys.version_info[:2] != (3, 14):
        raise ValueError("Use original or sanitized on Python 3.14")
    if subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip() != PIN:
        raise ValueError("Wrong checkout")
    if subprocess.check_output(["git", "status", "--porcelain"]):
        raise ValueError("Use a clean checkout")
    sys.path.insert(0, os.getcwd())
    rec = Recorder(phase == "sanitized")
    rec.install()
    code = pytest.main(
        ["--assert=plain", "-o", "addopts=", "-q", "mypy/test"], plugins=[rec]
    )
    if code not in (0, 1) or not all("status" in r for r in rec.rows.values()):
        raise RuntimeError("Incomplete pytest run")
    report = dict(
        phase=phase,
        pin=PIN,
        python=sys.version,
        other=rec.other,
        rows=rec.rows,
        requirements=hashlib.sha256(
            Path("test-requirements.txt").read_bytes()
        ).hexdigest(),
        dependencies={d.name: d.version for d in distributions()},
    )
    Path(output).write_text(json.dumps(report, default=encode))


if __name__ == "__main__":
    main()
