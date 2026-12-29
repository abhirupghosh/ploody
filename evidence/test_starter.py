"""Offline controls for paired starter timings."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from starter import latency, replay


class StarterTiming(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        for name in ("a.py", "b.py"):
            (self.root / name).touch()
        for _, _, path, before, _ in replay.EDITS:
            target = self.root / path
            target.parent.mkdir(parents=True)
            target.write_bytes(before)
        self.binaries = dict(base="old", candidate="new")
        self.clean = dict(exit=0, stdout="", stderr="SUPPORTED\n")
        original = dict(files=replay.manifest(self.root), project=self.clean)
        self.states = {"original": original}
        for broken, repaired, path, before, after in replay.EDITS:
            target = self.root / path
            target.write_bytes(after)
            self.states[broken] = dict(files=replay.manifest(self.root),
                                       project=dict(self.clean, exit=1, stdout=broken))
            target.write_bytes(before)
            self.states[repaired] = original

    def test_alternates_whole_projects_and_restores_inputs(self):
        calls = []

        def run(cmd, **kwargs):
            calls.append(cmd[0])
            state = list(self.states.values())[((len(calls) - 1) // 2) % 5]
            self.assertEqual(cmd[1:], ("--cli", *state["files"]))
            self.assertEqual(replay.manifest(kwargs["cwd"]), state["files"])
            result = state["project"]
            return subprocess.CompletedProcess(cmd, result["exit"], result["stdout"].encode(), b"SUPPORTED\n")

        with patch.object(subprocess, "run", run):
            samples = latency.compare(self.root, self.binaries, self.states, 2)
        self.assertEqual(calls, ["old", "new"] * 5 + ["new", "old"] * 5)
        self.assertEqual(list(samples), list(self.states))
        self.assertEqual(replay.manifest(self.root), self.states["original"]["files"])

    def test_no_timings_for_wrong_output_or_changed_input(self):
        for result in [(3, b"", b"UNSUPPORTED\n"), (1, b"", b"SUPPORTED\n"),
                       (0, b"extra", b"SUPPORTED\n"), (0, b"", b"")]:
            with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], *result)):
                with self.assertRaisesRegex(SystemExit, "mismatch"):
                    latency.compare(self.root, self.binaries, self.states, 2)
        (self.root / "a.py").write_text("changed")
        with self.assertRaisesRegex(SystemExit, "input changed"):
            latency.compare(self.root, self.binaries, self.states, 2)
