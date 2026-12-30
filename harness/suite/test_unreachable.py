import gzip
import json
import subprocess
import unittest
from copy import deepcopy
from unittest.mock import patch

import oracle
import replay
import unreachable as adapter


class WarningAdapter(unittest.TestCase):
    def setUp(self):
        self.defaults = dict(
            warn_return_any=False, warn_unreachable=False, python_version=[3, 9]
        )
        run = dict(
            step=0,
            operations=[],
            sources=[["__main__", "main"]],
            options=dict(
                self.defaults,
                warn_unreachable=True,
                python_executable=None,
                error_summary=True,
            ),
            expected=["main:3: error: Statement is unreachable"],
            blocker=False,
            stubs={},
        )
        run["diagnostics"] = run["expected"].copy()
        main = (
            adapter.DIRECTIVE + "\nif False:\n    pass  # E: Statement is unreachable"
        )
        self.before = dict(
            main=main,
            files={},
            runs=[run],
            status="passed",
            cache=False,
            deletes=[],
            artifacts=[],
            targets={},
            stale={},
            rechecked={},
        )
        self.after = deepcopy(self.before)
        self.after["main"] = oracle.clean(main)
        self.ref = dict(expected=[replay.expectation(run)])
        self.blobs = {}

    def prepare(self):
        return adapter.prepare(
            self.before, self.after, self.ref, self.defaults, self.blobs
        )

    def test_only_cleaned_source_and_real_flag(self):
        row = self.prepare()
        self.assertEqual(row["flags"], ["--warn-unreachable"])
        self.assertEqual(self.blobs[row["inputs"]["main.py"]], self.after["main"])
        self.assertNotIn("# E:", self.after["main"])

    def test_fail_closed_on_drift(self):
        original = self.after
        for field, value in [
            ("step", 1),
            ("stubs", {"x": ["/external/x.pyi", ""]}),
            ("diagnostics", []),
            ("expected", []),
            ("blocker", True),
            ("operations", ["edit"]),
            ("sources", []),
            ("options", {}),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.after = deepcopy(original)
                self.after["runs"][0][field] = value
                self.prepare()
        for field, value in [
            ("status", "skip"),
            ("cache", True),
            ("deletes", ["tmp/x.py"]),
            ("main", "pass"),
            ("files", {"tmp/x.py": ""}),
            ("runs", []),
            ("runs", original["runs"] * 2),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.after = dict(original, **{field: value})
                self.prepare()

    def test_unrecognized_setting(self):
        for case in (self.before, self.after):
            case["runs"][0]["options"]["strict_optional"] = False
        with self.assertRaisesRegex(ValueError, "settings"):
            self.prepare()

    def test_matching_oracles_are_not_sufficient(self):
        for case in (self.before, self.after):
            case["runs"][0]["diagnostics"] = []
        with self.assertRaisesRegex(ValueError, "output"):
            self.prepare()
        for case in (self.before, self.after):
            case["runs"][0]["expected"] = []
        with self.assertRaisesRegex(ValueError, "output"):
            self.prepare()

    def test_unsupported_settings_are_not_approximated(self):
        for case in (self.before, self.after):
            case["runs"][0]["options"]["python_version"] = [3, 10]
        self.assertEqual(self.prepare()["reason"], "python 3.10")
        for case in (self.before, self.after):
            case["runs"][0]["options"]["python_version"] = [3, 9]
            case["runs"][0]["stubs"]["x"] = ["/external/x.pyi", ""]
        self.assertEqual(self.prepare()["reason"], "external stub")
        self.assertFalse(self.blobs)

    @patch("replay.subprocess.run")
    def test_full_native_contract(self, run):
        output = self.ref["expected"][0]["stdout"].encode()
        for code, stdout, stderr, status in [
            (1, output, b"SUPPORTED\n", "exact"),
            (0, output, b"SUPPORTED\n", "mismatch"),
            (1, output[:-1], b"SUPPORTED\n", "mismatch"),
            (1, output, b"", "mismatch"),
            (3, b"", b"UNSUPPORTED\n", "unsupported"),
            (-11, b"", b"", "crash"),
        ]:
            run.return_value = subprocess.CompletedProcess([], code, stdout, stderr)
            row = self.prepare()
            adapter.execute("/check", row, self.blobs)
            self.assertEqual(row["status"], status)


class Evidence(unittest.TestCase):
    def test_disjoint_complete_replay(self):
        root = adapter.ROOT / "unreachable"
        summary = json.loads((root / "summary.json").read_bytes())
        packed = (root / "nodes.json.gz").read_bytes()
        self.assertEqual(replay.sha(packed), summary["nodes_sha256"])
        report = json.loads(gzip.decompress(packed))
        frozen = json.loads(
            gzip.decompress((adapter.ROOT / "revised/nodes.json.gz").read_bytes())
        )["rows"]
        rows = report["rows"]
        self.assertEqual(len(rows), 263)
        self.assertEqual(adapter.digest(sorted(rows)), adapter.COHORT)
        candidates = dict.fromkeys(rows, {"main": adapter.DIRECTIVE})
        with self.assertRaisesRegex(ValueError, "cohort"):
            adapter.cohort(dict(candidates, extra={"main": adapter.DIRECTIVE}), frozen)
        node = next(iter(rows))
        with self.assertRaisesRegex(ValueError, "option exclusion"):
            adapter.cohort(candidates, {**frozen, node: {"status": "exact"}})
        counts, reasons = replay.summarize(rows)
        self.assertEqual(counts["all"], summary["totals"])
        self.assertEqual(reasons, {"external stub": 4, "python 3.10": 19})
        self.assertEqual(counts["all"]["executed"], 240)
        self.assertEqual(counts["all"]["exact"], 7)
        self.assertEqual(counts["all"]["unsupported"], 233)
        manifest = {}
        for node, row in rows.items():
            self.assertEqual(frozen[node]["status"], "unadapted")
            self.assertEqual(frozen[node]["reason"], "options")
            self.assertNotIn("actual", frozen[node])
            self.assertEqual(row["expected"], frozen[node]["expected"])
            (expected,) = row["expected"]
            self.assertEqual(
                expected["stdout"], "".join(d + "\n" for d in row["diagnostics"])
            )
            if row["status"] == "unadapted":
                self.assertNotIn("inputs", row)
                self.assertNotIn("actual", row)
                continue
            manifest[node] = [row["options"], row["inputs"]]
            self.assertEqual(row["flags"], ["--warn-unreachable"])
            for key in row["inputs"].values():
                self.assertEqual(replay.sha(report["blobs"][key].encode()), key)
            if row["status"] == "exact":
                self.assertEqual(row["actual"], expected)
            else:
                self.assertEqual(
                    row["actual"], dict(exit=3, stdout="", stderr="UNSUPPORTED\n")
                )
        self.assertEqual(adapter.digest(manifest), adapter.INPUTS)
