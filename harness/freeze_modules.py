"""Regenerate the local-import checkpoint using setup.sh's pinned mypy checkout and wheel."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from common import ENV, ROOT
from freeze import clean, cli

NAMES = {
    "testAccessImportedDefinitions0",
    "testAccessImportedDefinitions1",
    "testAccessImportedDefinitions2",
    "testImportWithStub",
    "testImportWithStubIncompatibleType",
    "testAccessingUnknownModule",
    "testAccessingUnknownModule2",
    "testAccessingNameImportedFromUnknownModule",
    "testRelativeImports",
    "testRelativeImports2",
    "testEllipsisInitializerInStubFileWithType",
}


def capture(path):
    import pytest
    from mypy.test.testcheck import TypeCheckSuite

    cases = []
    original = TypeCheckSuite.run_case

    def record(self, case):
        original(self, case)
        files = {"main.py": clean("\n".join(case.input))}
        for filename, content in case.files:
            if filename.startswith("tmp/"):
                files[str(Path(filename).relative_to("tmp"))] = clean(content)
        cases.append(
            dict(
                name=case.name,
                files=files,
                fixture="".join(line + "\n" for line in case.output),
            )
        )

    class Selection:
        def pytest_collection_modifyitems(self, items):
            items[:] = [
                item
                for item in items
                if "check-modules.test" in item.nodeid and item.name in NAMES
            ]

    TypeCheckSuite.run_case = record
    status = pytest.main(
        ["--assert=plain", "-o", "addopts=", "-q", "mypy/test/testcheck.py"],
        plugins=[Selection()],
    )
    if status or {c["name"] for c in cases} != NAMES:
        raise RuntimeError("Incomplete upstream selection")
    path.write_text(json.dumps(cases))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        capture(Path(sys.argv[1]))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "modules.json"
            subprocess.run(
                [sys.executable, __file__, path],
                cwd=ROOT / "upstream",
                env={**ENV, "PYTHONPATH": str(ROOT / "upstream")},
                check=True,
            )
            cases = json.loads(path.read_text())
        for case in cases:
            case["cli"] = cli(case["files"], [])
        (ROOT / "modules.json").write_text(json.dumps(cases, indent=2) + "\n")
