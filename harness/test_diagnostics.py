"""Bounded exhaustive check of diagnostic publication by the native binary."""

import itertools
import subprocess
import tempfile
import unittest
from pathlib import Path

from common import ENV, ROOT

STATEMENTS = {
    "note": "reveal_type(1)",
    "error": "x{i}: str = 1",
    # Rejected in Context.call, after earlier statements have been checked.
    "unsupported": "int(1)",
}


class Publication(unittest.TestCase):
    def test_sequences(self):
        for size in range(1, 4):
            for events in itertools.product(STATEMENTS, repeat=size):
                for mode in ("--cli", "--fixture"):
                    with self.subTest(events=events, mode=mode):
                        self.check_sequence(events, mode)
                if size > 1:
                    with self.subTest(events=events, layout="separate roots"):
                        self.check_sequence(events, "--cli", separate=True)

    def check_sequence(self, events, mode, separate=False):
        files = {}
        expected = []
        for i, event in enumerate(events, 1):
            name = f"m{i}.py" if separate else "main.py"
            files[name] = files.get(name, "") + STATEMENTS[event].format(i=i) + "\n"
            row = 1 if separate else i
            if event == "note":
                column = 13
                message = 'note: Revealed type is "Literal[1]?"'
            elif event == "error":
                column = 11
                message = (
                    "error: Incompatible types in assignment "
                    '(expression has type "int", variable has type "str")'
                )
                if mode == "--cli":
                    message += "  [assignment]"
            else:
                continue
            location = f"{name}:{row}:{column}" if mode == "--cli" else f"main:{row}"
            expected.append(f"{location}: {message}\n")

        with tempfile.TemporaryDirectory() as tmp:
            for name, source in files.items():
                (Path(tmp) / name).write_text(source)
            result = subprocess.run(
                [ROOT.parent / "check", mode, *files],
                cwd=tmp,
                env=ENV,
                capture_output=True,
                timeout=5,
            )
        if "unsupported" in events:
            outcome = (3, b"UNSUPPORTED\n", b"")
        else:
            outcome = (
                int("error" in events),
                b"SUPPORTED\n",
                "".join(expected).encode(),
            )
        self.assertEqual((result.returncode, result.stderr, result.stdout), outcome)


if __name__ == "__main__":
    unittest.main()
