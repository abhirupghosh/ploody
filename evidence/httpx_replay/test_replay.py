import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import replay


class ReplayTests(unittest.TestCase):
    def test_different_wording_and_codes(self):
        for tool, rule in replay.ARITY.items():
            row = (replay.CALLER, replay.LINE, rule, "error", "anything")
            self.assertEqual(replay.score(tool, "broken", [row])["hits"], 1)
            for phase in ("original", "repaired"):
                self.assertEqual(replay.score(tool, phase, [row])["false_alarms"], 1)
                self.assertEqual(replay.score(tool, phase, [])["false_alarms"], 0)

    def test_wrong_location_or_rule_and_duplicates(self):
        correct = (replay.CALLER, replay.LINE, "call-arg", "error", "")
        wrong = (replay.CALLER, replay.LINE, "assignment", "error", "")
        elsewhere = (replay.API, replay.LINE, "call-arg", "error", "")
        score = replay.score("mypy", "broken", [wrong, elsewhere])
        self.assertEqual((score["misses"], score["false_alarms"]), (1, 1))
        duplicate = replay.score("mypy", "broken", [correct, correct])
        self.assertEqual((duplicate["hits"], duplicate["false_alarms"]), (1, 1))

    def test_no_answer_is_not_clean_or_missed(self):
        self.assertEqual(replay.score("ty", "broken", [])["misses"], 1)
        with patch("replay.run", return_value=subprocess.CompletedProcess(
                [], 3, "", "UNSUPPORTED\n")):
            result = replay.probe(Path("."))
            self.assertTrue(result["unsupported"])
            self.assertIsNone(result["misses"])
            self.assertIsNone(result["false_alarms"])

    def test_failure_is_not_a_result(self):
        for status in (1, 2, -9):
            with self.assertRaises(RuntimeError):
                replay.diagnostics("mypy", subprocess.CompletedProcess(
                    [], status, "", ""), Path("."))

    def test_evidence_scores(self):
        for directory in (replay.HERE, replay.HERE / "integrated", replay.HERE / "revised"):
            with self.subTest(directory=directory):
                self.check_evidence(directory)

    def check_evidence(self, directory):
        report = json.loads((directory / "results.json").read_text())
        raw = json.loads((directory / "raw.json").read_text())
        for phase in replay.STATES:
            probes = report[phase]["ploody"]["probes"]
            self.assertEqual(len(probes), 3)
            for stream in probes.values():
                self.assertEqual(stream, [3, "", "UNSUPPORTED\n"])
            for tool in replay.ARITY:
                result = report[phase][tool]
                proc = subprocess.CompletedProcess([], *raw[phase][tool])
                rows = replay.diagnostics(tool, proc, Path("/HTTPX"))
                self.assertEqual(len(rows), result["findings"])
                self.assertEqual(proc.returncode, result["exit"])
                scores = replay.score(tool, phase, rows)
                self.assertEqual(scores, {k: result[k] for k in scores})
