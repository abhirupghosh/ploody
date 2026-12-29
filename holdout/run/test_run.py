import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import runner
from plan import ROWS, schedule, snapshots
from score import classify, report, difference


def result(**kwargs):
    return dict(dict(exit=0, stdout="", stderr="", timeout=False, ns=100), **kwargs)


class TestRun(unittest.TestCase):
    def setUp(self):
        self.trees = snapshots(True)
        self.plan = schedule(self.trees)

    def test_layout(self):
        slots = self.plan["slots"]
        self.assertEqual(
            Counter(s["mode"] for s in slots),
            dict(cold=180, warm=30, prime=10, probe=480),
        )
        self.assertTrue(all(s["tool"] == "probe" for s in slots[220:]))
        self.assertEqual(len(set(s["home"] for s in slots)), 670)
        for i in range(10):
            order = list(
                dict.fromkeys(s["tool"] for s in slots[:220] if s["cycle"] == i)
            )
            self.assertEqual(order, ROWS[i % 7 :] + ROWS[: i % 7])
            self.assertEqual(
                self.plan["argv"][f"dmypy{i}"][5:], self.plan["argv"]["mypy"][1:]
            )

    def test_abort_on_tamper(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "src"
            runner.transition(root, None, self.trees["A"])
            expected = self.plan["manifests"]["A"]
            runner.verify(root, expected)
            (root / "demo/unit00.py").write_text("changed")
            with self.assertRaises(ValueError):
                runner.verify(root, expected)

    def test_lost_daemon(self):
        slots = [
            dict(s)
            for s in self.plan["slots"]
            if s["tool"] == "dmypy" and s["cycle"] == 0
        ]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(runner, "identity", side_effect=[[4, 55], [4, 56], [4, 56]]),
            patch.object(runner, "cleanup"),
            patch.object(
                runner, "invoke", return_value=result(stdout="Daemon started\n")
            ) as invoke,
            patch.object(runner.time, "sleep"),
        ):
            for s in slots:
                s["cwd"] = str(Path(directory) / "src")
                s["home"] = str(Path(directory) / "home")
            stream = io.StringIO()
            runner.run(dict(self.plan, slots=slots), self.trees, stream)
            self.assertEqual(invoke.call_count, 1)
            self.assertTrue(
                all(
                    "blocked" in json.loads(line)
                    for line in stream.getvalue().splitlines()[1:]
                )
            )

    def test_nonanswers(self):
        for status, r in [
            ("timeout", result(exit=-9, timeout=True)),
            ("crash", result(exit=-9)),
            ("unsupported", result(exit=3, stderr="UNSUPPORTED\n")),
            ("malformed", result(exit=1, stderr="SUPPORTED\n")),
            ("malformed", result()),
            ("partial/skipped", result(stderr="analysis skipped")),
            ("setup/CLI error", result(exit=2)),
            ("not run", dict(blocked="failed prime")),
        ]:
            self.assertEqual(classify(self.plan["slots"][0], r)["status"], status)

    def test_reference_gate(self):
        raw = [
            result(
                order=i,
                stderr="SUPPORTED\n" if s["tool"] in ("probe", "ploody") else "",
            )
            for i, s in enumerate(self.plan["slots"])
        ]
        raw[0].update(exit=3, stderr="UNSUPPORTED\n")
        first = report(self.plan, raw)
        self.assertEqual(first["summary"]["ploody"]["A"]["matches_out_of_10"], 9)
        self.assertNotIn("wall_ns", first["summary"]["ploody"]["A"])
        self.assertEqual(first["census"]["0"]["A"]["matches"], 16)
        raw[3].update(stdout="demo/unit00.py:1:2: note: extra\n")
        second = report(self.plan, raw)
        self.assertFalse(second["reference"]["A"])
        self.assertTrue(second["reference"]["B"])
        self.assertIsNone(second["census"]["0"]["A"]["matches"])
        self.assertNotIn("matches_out_of_10", second["summary"]["ploody"]["A"])

    def test_order_and_duplicates(self):
        a = "a.py:1:2: error: message  [name-defined]"
        b = "b.py:2:4: note: more"
        c = "a.py:1:3: note: detail"
        lines = classify(
            self.plan["slots"][3], result(exit=1, stdout="\r\n".join([b, a, c, a]))
        )["lines"]
        self.assertEqual(lines, [a, c, a, b])
        self.assertTrue(difference(lines, [a, a, c, b]))
        self.assertTrue(difference(lines, [a, c, b]))
