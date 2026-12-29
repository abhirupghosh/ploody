"""Offline command contract for the matched replay."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
from unittest.mock import patch
import tempfile
import unittest

import matched
import replay


class MatchedTest(unittest.TestCase):
    def setUp(self):
        self.states = json.loads(matched.EXPECTED.read_text())[matched.REPO]["states"]

    def run_mode(self, mode):
        output = io.StringIO()
        with (patch.object(sys, "argv", ["matched.py", "--checker", __file__, mode]),
              patch.object(replay, "fetch"), patch.object(replay, "replay", return_value=self.states),
              redirect_stdout(output)):
            matched.main()
        return output.getvalue()

    def test_native_drift_is_visible_but_only_breaks_snapshot(self):
        self.run_mode("--check-snapshot")
        for state in self.states.values():
            state["project"]["stderr"] = "UNSUPPORTED\nnew reason\n"
        self.assertEqual(json.loads(self.run_mode("--dump"))[matched.REPO]["states"], self.states)
        with self.assertRaisesRegex(SystemExit, "Matched evidence changed"):
            self.run_mode("--check-snapshot")

    def test_live_rejects_input_note_and_process_failures(self):
        broken = self.states["broken"]
        for key, field in [("files", replay.WRITER), ("mypy", "stdout"), ("project", "exit")]:
            with self.subTest(key=key), patch.dict(broken[key]):
                if key == "mypy":
                    broken[key][field] = broken[key][field].replace(": note:", ": changed:")
                else:
                    broken[key][field] = -1 if key == "project" else "changed"
                with self.assertRaisesRegex(SystemExit, "historical|invalid native"):
                    self.run_mode("--dump")

    def test_project_and_individual_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            checker = work / "print checker's args"
            checker.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            checker.chmod(0o700)
            files = ["first.py", "second file.py"]
            for name in files:
                (work / name).touch()
            result = replay.measure(work, matched.adapter(work, checker), "screen")
            options = ["--cli", "--check-untyped-defs", "--explain-unsupported"]
            self.assertEqual(result["project"]["stdout"].splitlines(), options + files)
            for name in files:
                self.assertEqual(result["individual"][name]["stdout"].splitlines(),
                                 options + [name])


if __name__ == "__main__":
    unittest.main()
