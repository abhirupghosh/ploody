"""Offline checks for the packaging competitor replay."""
import json
from pathlib import Path
import unittest

from competitors import commands, result


class Comparison(unittest.TestCase):
    def test_pyright_coordinates_and_duplicates(self):
        diagnostic = {"file": "/work/src/packaging/metadata.py", "severity": "error",
                      "range": {"start": {"line": 224, "character": 23}},
                      "rule": "reportAssignmentType", "message": "payload"}
        data = {"summary": {"filesAnalyzed": 16, "warningCount": 0, "errorCount": 2},
                "generalDiagnostics": [diagnostic, diagnostic]}
        run = result(Path("/work"), "pyright", 1, json.dumps(data), "")
        self.assertEqual(run["errors"], [
            "src/packaging/metadata.py:225:24: [reportAssignmentType] payload"
        ] * 2)

    def test_pyrefly_modes_and_warning(self):
        args = dict(commands())
        self.assertNotIn("--preset", args["pyrefly"])
        self.assertEqual(args["pyrefly-default"][-3:-1], ["--preset", "default"])
        run = result(Path.cwd(), "pyrefly", 0, '{"errors":[{"severity":"warn"}]}',
                     "INFO 16 modules (72 dependent modules)")
        self.assertEqual(run["warnings"], 1)
        self.assertEqual(run["errors"], [])

    def test_incomplete_or_failed_checks_are_not_clean(self):
        for status, summary in [(0, ""), (0, "15 modules ("), (1, "16 modules ("),
                                (2, "16 modules (")]:
            with self.subTest(status=status, summary=summary), self.assertRaises(ValueError):
                result(Path.cwd(), "pyrefly", status, '{"errors":[]}', summary)

    def test_reviewed_evidence(self):
        evidence = json.loads(Path(__file__).with_name("competitors.json").read_text())
        reference = json.loads(Path(__file__).with_name("raw.json").read_text())
        self.assertEqual(evidence["refs"], reference["refs"])
        runs = evidence["runs"]
        self.assertEqual(runs["parent"], runs["revert"])
        for phase, counts in [("parent", [28, 38, 0, 16]), ("patch", [24, 34, 0, 12])]:
            for name, count in zip(dict(commands()), counts, strict=True):
                row = runs[phase][name]
                self.assertEqual(row["files"], 16)
                self.assertEqual(row["exit"], int(count > 0))
                self.assertEqual(row["error_count"], count)
                self.assertEqual(len(row["errors"]), count)
                metadata = [e for e in row["errors"] if "/metadata.py:" in e]
                if phase == "parent" and count:
                    for site in ("225:24:", "230:27:"):
                        self.assertTrue(any(site in e and "assign" in e.lower() for e in metadata))
                append_site = "437:13:" if phase == "parent" else "439:13:"
                self.assertEqual(any(append_site in e and "append" in e for e in metadata),
                                 bool(count) and (phase == "parent" or name == "basedpyright"))


if __name__ == "__main__":
    unittest.main()
