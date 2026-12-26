"""Offline container checks; VERIFY_MYPY=1 replays them against mypy 1.20.2."""

import os
import subprocess
import tempfile
import unittest
from itertools import product
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT

LITERALS = {"bool": "True", "int": "1", "float": "2.5", "str": "'x'", "None": "None"}
TYPES = (*LITERALS, "object")


def compatible(actual, expected):
    return (actual == expected or expected == "object"
            or actual == "bool" and expected == "int"
            or actual in ("bool", "int") and expected == "float")


class Containers(unittest.TestCase):
    def check(self, source, expected="", dependency=None):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "main.py").write_text(source)
            if dependency:
                Path(tmp, "api.py").write_text(dependency)

            def run(*args):
                proc = subprocess.run(
                    [*args, "main.py"], cwd=tmp, env=ENV,
                    capture_output=True, text=True, timeout=15,
                )
                return proc.returncode, proc.stdout, proc.stderr

            result = run(ROOT.parent / "check", "--cli")
            if expected is None:
                self.assertEqual(result, (3, "", "UNSUPPORTED\n"))
                return
            status = int(": error:" in expected)
            self.assertEqual(result, (status, expected, "SUPPORTED\n"))
            if os.getenv("VERIFY_MYPY") == "1":
                Path(tmp, "empty.ini").write_text("[mypy]\n")
                self.assertEqual(run(MYPY, *FLAGS), (status, expected, ""))

    def test_scalar_matrix(self):
        lines, errors = [], []
        for target in TYPES:
            line = f"items_{target}: list[{target}] = ["
            for i, (actual, literal) in enumerate(LITERALS.items()):
                if not compatible(actual, target):
                    errors.append(
                        f"main.py:{len(lines)+1}:{len(line)+1}: error: List item {i} "
                        f'has incompatible type "{actual}"; expected "{target}"  [list-item]\n'
                    )
                line += literal + ", "
            lines.append(line + "]")
        for key, value in product(TYPES, repeat=2):
            line = f"entries_{key}_{value}: dict[{key}, {value}] = {{"
            for i, (k, v) in enumerate(product(LITERALS, repeat=2)):
                if not compatible(k, key) or not compatible(v, value):
                    errors.append(
                        f"main.py:{len(lines)+1}:{len(line)+1}: error: Dict entry {i} "
                        f'has incompatible type "{k}": "{v}"; expected "{key}": "{value}"  [dict-item]\n'
                    )
                line += f"{LITERALS[k]}: {LITERALS[v]}, "
            lines.append(line + "}")
        self.check("\n".join(lines), "".join(errors))

    def test_context_and_locations(self):
        self.check(
            "from api import scores\n"
            "reveal_type(scores)\n"
            "def check() -> None:\n"
            "    xs: list[float] = []\n"
            "    xs = [1, True, 3.5, 'oops']\n"
            "    data: dict[str, int] = {\n"
            "        'ok': 2,\n"
            "        1: 'bad',\n"
            "        'bad':\n"
            "            None,  # type: ignore[dict-item]\n"
            "    }\n"
            "    reveal_type(xs)\n",
            'main.py:2:13: note: Revealed type is "dict[str, int]"\n'
            'main.py:5:25: error: List item 3 has incompatible type "str"; expected "float"  [list-item]\n'
            'main.py:8:9: error: Dict entry 1 has incompatible type "int": "str"; expected "str": "int"  [dict-item]\n'
            'main.py:12:17: note: Revealed type is "list[float]"\n',
            dependency="scores: dict[str, int] = {}\n",
        )

    def test_wrong_ignore_does_not_hide_items(self):
        self.check(
            "x: list[str] = [1, 2]  # type: ignore[assignment]\n",
            'main.py:1:17: error: List item 0 has incompatible type "int"; expected "str"  [list-item]\n'
            'main.py:1:17: note: Error code "list-item" not covered by "type: ignore" comment\n'
            'main.py:1:20: error: List item 1 has incompatible type "int"; expected "str"  [list-item]\n',
        )

    def test_clean(self):
        self.check(
            "xs: list[int] = [1, True,]\n"
            "ys: dict[str, float] = {'x': 1, 'y': 1.5}\n"
            "xs = ['bad']  # type: ignore[list-item]\n"
        )

    def test_unsupported_discards_pending_errors(self):
        for tail in (
            "x = [1]", "x = {}", "x: dict[int] = {}", "x: list[str, int] = []",
            "x: list[list[int]] = [[]]", "x: list[Missing] = []",
            "x: list[int] = [*xs]", "x: dict[str, int] = {**other}",
            "x: list[int] = [i for i in xs]", "x: list[int] = [1, bad()]",
            "x: list[int] = [1, {}]", "x: list[int] = {}", "x: list[int] = xs",
            "x: list[int] = [1]\nx.append('s')", "class list: pass\nx: list[int] = []",
            "dict = 1\nx: dict[str, int] = {}", "def f(int: str) -> None:\n    x: list[int] = []",
            "x: list[int] = [1, 'bad', *xs]  # type: ignore",
        ):
            with self.subTest(tail=tail):
                self.check("xs: list[str] = [1]\n" + tail, None)


if __name__ == "__main__":
    unittest.main()
