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
        first = None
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
                if first is None:
                    first = f"{name}:{row}:1: arguments to int() are unsupported"
                continue
            location = f"{name}:{row}:{column}" if mode == "--cli" else f"main:{row}"
            expected.append(f"{location}: {message}\n")

        # Independent CLI roots form one ready layer, unlike statements in a file.
        if separate:
            expected.reverse()
        if "unsupported" in events:
            outcome = (3, b"UNSUPPORTED\n", b"")
        else:
            outcome = (
                int("error" in events),
                b"SUPPORTED\n",
                "".join(expected).encode(),
            )
        self.check_modes(files, [mode], list(files), outcome, first)

    def check_modes(self, files, options, paths, outcome, first):
        with tempfile.TemporaryDirectory() as tmp:
            for name, source in files.items():
                (Path(tmp) / name).write_text(source)
            for flags in ([], ["--explain-unsupported"]):
                with self.subTest(flags=flags):
                    result = subprocess.run(
                        [ROOT.parent / "check", *options, *flags, *paths],
                        cwd=tmp,
                        env=ENV,
                        capture_output=True,
                        timeout=5,
                    )
                    code, stderr, stdout = outcome
                    if flags and first:
                        stderr += f"{first}\n".encode()
                    self.assertEqual(
                        (result.returncode, result.stderr, result.stdout),
                        (code, stderr, stdout),
                    )

    def test_unreachable_suites(self):
        source = """def choose(flag: bool) -> int:
    if False:
        pass
        reveal_type(flag)
    if True:
        reveal_type(flag)
    else:
        pass
    return 12
    assert False
    ...
    pass

def stop() -> int:
    assert False, "halt"
    42("oops")
    return 123

raise RuntimeError
z = 999
"""
        self.check_modes(
            {"main.py": source}, ["--fixture", "--warn-unreachable"], ["main.py"],
            (1, b"SUPPORTED\n",
             b"main:3: error: Statement is unreachable\n"
             b'main:6: note: Revealed type is "builtins.bool"\n'
             b"main:8: error: Statement is unreachable\n"
             b"main:11: error: Statement is unreachable\n"
             b"main:16: error: Statement is unreachable\n"
             b"main:20: error: Statement is unreachable\n"),
            None,
        )

    def test_inline_config_with_unreachable_warnings(self):
        flags = ["--fixture", "--warn-unreachable"]
        prefix = "# mypy: warn-unused-ignores, unknown-setting\nx = 1 # type: ignore\n"
        self.check_modes(
            {"main.py": prefix + "assert False\ny = 2 # type: ignore\nz = 3 # type: ignore\n"},
            flags, ["main.py"],
            (1, b"SUPPORTED\n",
             b"main:1: error: Unrecognized option: unknown_setting = True\n"
             b'main:2: error: Unused "type: ignore" comment\n'
             b'main:5: error: Unused "type: ignore" comment\n'),
            None,
        )
        self.check_modes(
            {"main.py": prefix + "if False:\n    x = 2\n"},
            flags, ["main.py"], (3, b"UNSUPPORTED\n", b""),
            "main.py:4:5: unsupported declaration",
        )

    def test_unreachable_boundaries(self):
        flags = ["--fixture", "--warn-unreachable"]
        refusal = (3, b"UNSUPPORTED\n", b"")
        prefix = "def f() -> int:\n    return 1\n    pass\n"
        for source, site in [
            (prefix + "    42 +\n", "4:5: unsupported unreachable statement"),
            (prefix + "    missing()\n", "4:5: unresolved call to missing"),
            ("if False:\n    x = 1\n", "2:5: unsupported declaration"),
            ("def f(x: int):\n    if x:\n        pass\n", "2:5: unsupported declaration"),
        ]:
            self.check_modes({"main.py": source}, flags, ["main.py"], refusal, "main.py:" + site)
        self.check_modes(
            {"main.py": prefix}, ["--fixture"], ["main.py"], refusal,
            "main.py:3:5: statement after terminating branch",
        )
        self.check_modes(
            {"main.py": "if False:\n    pass  # type: ignore[unreachable]\nelse:\n    pass\n"},
            flags, ["main.py"], (0, b"SUPPORTED\n", b""), None,
        )

    def test_source_sites(self):
        for source, site in [
            ("x = 1 | 2", "1:7: unexpected trailing tokens"),
            ("def f(x: list[list[int]]): pass", "1:19: unsupported function signature"),
            ("import os", "1:1: unsupported standard library import os"),
            ("x = [1]", "1:5: unsupported expression"),
            ("x = (\n    int(1)\n)", "2:5: arguments to int() are unsupported"),
            ("def f(x: Bad): pass", "1:1: unresolved parameter annotation"),
            # Scanning the whole file precedes body checking.
            ("int(1)\n@decorator", "2:1: unsupported token '@'"),
        ]:
            with self.subTest(source=source):
                self.check_modes(
                    {"main.py": source}, ["--cli", "--check-untyped-defs"],
                    ["main.py"], (3, b"UNSUPPORTED\n", b""), f"main.py:{site}",
                )

    def test_import_failure_discards_dependency_reports(self):
        # Dependencies are visited in reverse discovery order.
        self.check_modes(
            {"main.py": "import bad\nimport good\n",
             "good.py": "x: str = 1\nreveal_type(x)\n",
             "bad.py": "reveal_type(1)\nint(1)\n"},
            ["--cli"], ["main.py"], (3, b"UNSUPPORTED\n", b""),
            "bad.py:2:1: arguments to int() are unsupported",
        )

    def test_static_export_container_diagnostics_are_atomic(self):
        files = {
            "api.py": '__all__ = ["xs"]\nxs: list[int] = ["bad"]\n',
            "main.py": "from api import *\nreveal_type(xs)\n",
        }
        diagnostics = (
            b'api.py:2:18: error: List item 0 has incompatible type "str"; '
            b'expected "int"  [list-item]\n'
            b'main.py:2:13: note: Revealed type is "list[int]"\n'
        )
        self.check_modes(
            files, ["--cli"], ["main.py"], (1, b"SUPPORTED\n", diagnostics), None,
        )
        files["main.py"] += "int(1)\n"
        self.check_modes(
            files, ["--cli"], ["main.py"], (3, b"UNSUPPORTED\n", b""),
            "main.py:3:1: arguments to int() are unsupported",
        )

    def test_missing_source_has_no_invented_coordinates(self):
        self.check_modes(
            {}, ["--cli"], ["missing.py"], (3, b"UNSUPPORTED\n", b""),
            "missing.py: cannot read source",
        )


if __name__ == "__main__":
    unittest.main()
