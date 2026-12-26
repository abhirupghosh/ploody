import json
import unittest
from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import patch

from bench import summary
from common import ROOT
from freeze import cli
from score import check, controls, evaluate, score

cases = json.loads((ROOT / "cases.json").read_text())


class Harness(unittest.TestCase):
    def test_corpus(self):
        self.assertEqual(len(cases), 46)
        self.assertEqual(sum(len(c["files"]) > 1 for c in cases), 9)
        self.assertEqual(sum(c["cache"] for c in cases), 2)
        for c in cases:
            for src in c["files"].values():
                self.assertNotRegex(src, r"# (E:|N:|Fail|flags:)")
        self.assertIn("# type: A", cases[6]["files"]["main.py"])
        self.assertEqual(cases[30]["cli"]["exit"], 2)

    def test_controls_vs_wheel(self):
        for c in controls({}, "a412"):
            self.assertEqual(cli(c["files"], []), c["cli"])

    def test_no_false_pass(self):
        self.assertEqual(score("/bin/true", "seed")["exact"], 0)
        for status, stdout, stderr in [
            (0, b"", b""),
            (1, b"", b"SUPPORTED\n"),
            (0, b"\n", b"SUPPORTED\n"),
            (0, b"", b"UNSUPPORTED\n"),
            (-11, b"", b"SUPPORTED\n"),
        ]:
            with patch(
                "score.subprocess.run",
                return_value=CompletedProcess([], status, stdout, stderr),
            ):
                self.assertFalse(check("candidate", cases[0])["exact"])
        with patch("score.subprocess.run", side_effect=TimeoutExpired("candidate", 5)):
            self.assertFalse(evaluate("candidate", cases[0], "cli")["match"])
        with patch(
            "score.subprocess.run",
            return_value=CompletedProcess([], 0, b"", b"SUPPORTED\n"),
        ):
            self.assertTrue(check("candidate", cases[0])["exact"])
            self.assertFalse(check("candidate", cases[32])["exact"])

    def test_stats(self):
        rows = [
            dict(tool="t", phase="p", wall_s=n, cpu_s=n, peak_rss_mib=n)
            for n in range(1, 31)
        ]
        self.assertEqual(summary(rows)["t.p"]["cpu_s"], {"median": 15.5, "p95": 29})


if __name__ == "__main__":
    unittest.main()
