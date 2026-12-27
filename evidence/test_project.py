import json
from pathlib import Path
import tempfile
import unittest

import project


class ReplayTests(unittest.TestCase):
    def test_initializer_only_is_not_project_support(self):
        here = Path(__file__).parent
        prior = json.loads((here / "revised.json").read_text())
        replay = json.loads((here / "d3f709d.json").read_text())
        self.assertEqual(replay["revision"], "d3f709dfe292903816f377b8727d62c28dddd23a")
        self.assertNotIn("pairs", replay)
        self.assertNotIn("median_p95", replay)
        for key in ("files", "versions", "refs"):
            self.assertEqual(replay[key], prior[key])
        initializer = "src/packaging/__init__.py"
        for phase in project.PHASES:
            expected = prior["checks"][phase]
            expected["supported"] = [initializer]
            expected["probes"][initializer] = [0, "", "SUPPORTED\n"]
            expected["isolated_mypy"] = {initializer: [0, "", ""]}
            self.assertEqual(replay["checks"][phase], expected)

    def test_per_file_order_status_and_stderr_are_required(self):
        error = "a:1:2: error: x  [assignment]\n"
        note = "a:1:2: note: y\n"
        other = "b:3:4: error: z  [name-defined]\n"
        fresh = [1, error + note + other, ""]
        project.verify([1, other + error + note, ""], fresh, "cross-file")
        for result in ([1, note + error + other, ""], [0, fresh[1], ""],
                       [1, fresh[1], "UNSUPPORTED\n"], [1, error + other, ""]):
            with self.assertRaises(RuntimeError):
                project.verify(result, fresh, "changed")

    def test_edit_and_revert_have_distinct_mtimes(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            times = []
            for phase, index in project.PHASES.items():
                project.write(work, {"a": bytes([index]), "b": b""}, phase)
                self.assertEqual((work / "a").read_bytes(), bytes([index]))
                times.append((work / "a").stat().st_mtime)
                self.assertEqual((work / "b").stat().st_mtime, times[0])
            self.assertEqual(len(set(times)), 3)

    def test_same_line_different_rule_is_not_a_match(self):
        result = [1, "src/packaging/metadata.py:437:13: error[invalid-argument-type] x\n", ""]
        overlap = project.semantic_overlap(result, False)
        self.assertFalse(overlap["shared"])
        self.assertEqual(len(overlap["only_ty"]), 1)
        self.assertIn("get_payload overload", overlap["only_mypy"])

    def test_nearest_rank(self):
        pairs = [{"edit": {"mypy": {"wall_ms": n}}} for n in range(30, 0, -1)]
        self.assertEqual(project.summary(pairs)["edit"]["mypy"]["wall_ms"], [15, 29])

    def test_published_evidence(self):
        here = Path(__file__).parent
        data = json.loads((here / "project.json").read_text())
        baseline = json.loads((here / "raw.json").read_text())
        self.assertEqual(data["refs"], baseline["refs"])
        self.assertEqual(len(data["files"]), 16)
        self.assertEqual(data["median_p95"], project.summary(data["pairs"]))
        self.assertEqual(len(data["pairs"]), 30)
        for phase, index in project.PHASES.items():
            check = data["checks"][phase]
            project.verify(check["mypy"], baseline["oracle"][index], phase)
            self.assertEqual(check["overlap"], project.semantic_overlap(check["ty"], index))
            self.assertEqual(len(check["overlap"]["shared"]), [3, 1][index])
            self.assertEqual(check["ploody"], [3, "", "UNSUPPORTED\n"])
            self.assertFalse(check["supported"])
            for pair in data["pairs"]:
                self.assertEqual(set(pair[phase]), {"mypy", "dmypy"})
                for metrics in pair[phase].values():
                    self.assertGreater(min(metrics.values()), 0)

    def test_revised_checkout_is_untimed_and_retains_all_misses(self):
        here = Path(__file__).parent
        original = json.loads((here / "project.json").read_text())
        revised = json.loads((here / "revised.json").read_text())
        self.assertEqual(revised["revision"], "f3c7c170dbc9f0565b1d3baada9802f381de4337")
        self.assertNotIn("pairs", revised)
        self.assertNotIn("median_p95", revised)
        for key in ("files", "versions", "refs"):
            self.assertEqual(revised[key], original[key])
        for phase in project.PHASES:
            result = revised["checks"][phase]
            self.assertEqual(result.pop("probes"), {
                path: [3, "", "UNSUPPORTED\n"] for path in original["files"]
            })
            self.assertEqual(result, original["checks"][phase])
