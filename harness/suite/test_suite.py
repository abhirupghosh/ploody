import gzip
import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import oracle
import replay

ROOT = Path(__file__).parent


class Adapter(unittest.TestCase):
    def setUp(self):
        self.defaults = {"warn_return_any": False}
        self.run = dict(
            step=0,
            options=self.defaults,
            sources=[["__main__", "main"]],
            expected=[],
            diagnostics=[],
            blocker=False,
        )
        self.case = dict(
            main="pass",
            files={},
            runs=[self.run],
            cache=False,
            artifacts=[],
            targets={},
            stale={},
            rechecked={},
            deletes={},
            status="passed",
        )

    def test_clean(self):
        raw = (
            "# flags: --warn-return-any\nx = 1 # type: str # E:4: wrong # N: hint\n"
            'x = " # E: literal"  # W: caution\nx = None # type: ignore  # E: bad\n'
            "# This will actually reveal X\n1 +  # E: Invalid syntax"
        )
        result = oracle.clean(raw)
        self.assertEqual(
            list(map(len, raw.splitlines())), list(map(len, result.splitlines()))
        )
        self.assertEqual(
            [line.rstrip() for line in result.splitlines()],
            [
                "# flags: --warn-return-any",
                "x = 1 # type: str",
                'x = " # E: literal"',
                "x = None # type: ignore",
                "",
                "1 +",
            ],
        )

    def test_later_ignore_does_not_become_active(self):
        raw = "f  # E: deprecated  # type: ignore[deprecated]"
        cleaned = oracle.clean(raw)
        self.assertTrue(cleaned.startswith("f  # "))
        self.assertNotIn("# E:", cleaned)
        self.assertEqual(cleaned.index("# type:"), raw.index("# type:"))

    def test_tree(self):
        self.case["files"] = {
            "tmp/a/x.py": "one",
            "tmp/b/x.py": "two",
            "tmp/b.pyi": "stub",
        }
        self.run["stubs"] = {
            "b": ["/tmp/mypy-test-random/tmp/b.pyi", "stub"],
            "a.c": ["/repo/test-data/unit/lib-stub/a/c.pyi", "other"],
        }
        files, flags = replay.inputs(self.case, self.defaults)
        self.assertEqual(
            files, {**self.case["files"], "main.py": "pass", "stubs/a/c.pyi": "other"}
        )
        self.assertEqual(flags, [])

    def test_unadapted(self):
        for fields in [
            {"cache": True},
            {"artifacts": [["x", "report"]]},
            {"targets": {"1": []}},
            {"files": {"tmp/../oops.py": "pass"}},
            {"files": {"tmp/config.ini": "[mypy]"}},
            {"main": "pass # E: leaked"},
            {"runs": [self.run, self.run]},
            {"runs": [dict(self.run, step=1)]},
            {"runs": [dict(self.run, sources=[["m", "tmp/m.py"]])]},
            {
                "runs": [
                    dict(
                        self.run, options=dict(self.defaults, show_column_numbers=True)
                    )
                ]
            },
        ]:
            with self.subTest(fields=fields):
                row = dict(self.case, **fields)
                self.assertEqual(
                    replay.score(None, row, row, self.defaults, {})["status"],
                    "unadapted",
                )

    def test_oracle_outcomes(self):
        for state in ["skip", "xfail", "xpass", "oracle_failure"]:
            row = dict(self.case, status=state)
            self.assertEqual(
                replay.score(None, row, row, self.defaults, {})["status"], state
            )
        drift = dict(self.case, runs=[dict(self.run, diagnostics=["changed"])])
        self.assertEqual(
            replay.score(None, self.case, drift, self.defaults, {})["status"],
            "oracle_failure",
        )

    def test_exit(self):
        for blocker, severity, code in [
            (True, "error", 2),
            (False, "error", 1),
            (False, "note", 0),
        ]:
            expected = replay.expectation(
                dict(blocker=blocker, expected=[f"main:3: {severity}: message"])
            )
            self.assertEqual(expected["exit"], code)

    @patch("replay.subprocess.run")
    def test_contract(self, run):
        lines = b"main:2: error: bad\nmain:2: note: hint\n"
        marker = b"SUPPORTED\n"

        def status():
            return replay.execute(
                "/checker", {"main.py": "pass"}, [], lines.decode(), 1
            )[0]

        for code, out, err, outcome in [
            (1, lines, marker, "exact"),
            (0, lines, marker, "mismatch"),
            (1, lines, b"", "mismatch"),
            (1, lines.rstrip(), marker, "mismatch"),
            (1, lines.splitlines(True)[0], marker, "mismatch"),
            (1, lines + b"\xff", marker, "mismatch"),
            (3, b"", b"UNSUPPORTED\n", "unsupported"),
            (3, lines, b"UNSUPPORTED\n", "mismatch"),
            (-11, b"", b"", "crash"),
        ]:
            run.return_value = subprocess.CompletedProcess([], code, out, err)
            self.assertEqual(status(), outcome)
        run.side_effect = subprocess.TimeoutExpired("check", 5)
        self.assertEqual(status(), "timeout")

    @patch(
        "replay.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, b"", b"SUPPORTED\n"),
    )
    def test_clean_lie(self, run):
        with self.assertRaises(ValueError):
            replay.controls("/checker")


class Baseline(unittest.TestCase):
    def test_audit(self):
        before = self.check_archive(ROOT / "baseline")
        for candidate in ("combined", "revised"):
            after = self.check_archive(ROOT / candidate)
            # Compare inputs and expectations even for failed invocations.
            for node, row in before.items():
                for key in ("expected", "inputs", "flags", "upstream", "sanitized"):
                    self.assertEqual(row.get(key), after[node].get(key), node)

    def check_archive(self, base):
        summary = json.loads((base / "summary.json").read_bytes())
        packed = (base / "nodes.json.gz").read_bytes()
        self.assertEqual(replay.sha(packed), summary["nodes_sha256"])
        report = json.loads(gzip.decompress(packed))
        for key, text in report["blobs"].items():
            self.assertEqual(replay.sha(text.encode()), key)
        rows = report["rows"]
        self.assertEqual(len(rows), 8022)
        self.assertEqual(len(report["other"]), 4476)
        ids = sorted([*rows, *report["other"]])
        self.assertEqual(replay.sha(("\n".join(ids) + "\n").encode()), replay.NODE_HASH)
        counts, reasons = replay.summarize(rows)
        self.assertEqual(counts.pop("all"), summary["totals"])
        self.assertEqual(counts, summary["features"])
        self.assertEqual(reasons, summary["reasons"])
        for node, row in rows.items():
            self.assertIn(row["status"], replay.OUTCOMES)
            if "actual" in row:
                self.assertIn("main.py", row["inputs"])
                self.assertTrue(
                    all(k in report["blobs"] for k in row["inputs"].values())
                )
            if row["status"] == "exact":
                self.assertEqual(row["upstream"], "passed", node)
                self.assertEqual(row["sanitized"], "passed", node)
                self.assertEqual([row["actual"]], row["expected"], node)
                self.assertEqual(row["actual"]["stderr"], "SUPPORTED\n", node)
        examples = (ROOT / "examples.txt").read_text().splitlines()
        self.assertEqual(len(set(examples)), 32)
        for name in examples:
            self.assertIn("actual", rows[oracle.PREFIX + name], name)
        return rows
