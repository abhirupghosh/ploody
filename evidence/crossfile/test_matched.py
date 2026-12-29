"""Offline command contract for the matched replay."""
from pathlib import Path
import tempfile
import unittest

import matched
import replay


class MatchedTest(unittest.TestCase):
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
