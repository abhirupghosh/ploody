"""Scalar ordering and bounded suites; VERIFY_MYPY=1 compares with mypy 1.20.2."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT


HEADER = """def take(n: int) -> None: pass
def run(n: int, s: str) -> None:
"""
ARG = 'error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]\n'


class Ordering(unittest.TestCase):
    def check(self, source, expected="", *, reference=None):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "main.py").write_text(source)
            Path(tmp, "empty.ini").write_text("[mypy]\n")

            def run(*args):
                p = subprocess.run([*args, "main.py"], cwd=tmp, env=ENV,
                                   text=True, capture_output=True, timeout=15)
                return p.returncode, p.stdout, p.stderr

            result = run(ROOT.parent / "check", "--cli")
            if expected is None:
                self.assertEqual(result, (3, "", "UNSUPPORTED\n"))
            else:
                status = int(": error:" in expected)
                self.assertEqual(result, (status, expected, "SUPPORTED\n"))
                reference = expected
            if reference is not None and os.getenv("VERIFY_MYPY") == "1":
                self.assertEqual(run(MYPY, *FLAGS), (int(": error:" in reference), reference, ""))

    def test_scalars(self):
        self.check("""def less(n: int, f: float) -> bool: return n < f
def run(indent: int, s: str, b: bool) -> None:
    if indent < 0:
        pass
    if (s >= "a"):
        less(-1, 2.0)
    else:
        pass
    reveal_type(b <= indent)
    reveal_type(1.0 > b)
""", 'main.py:9:17: note: Revealed type is "bool"\n'
     'main.py:10:17: note: Revealed type is "bool"\n')

    def test_both_branches_and_dedent(self):
        for right in ("0", "s"):
            operator = ('main.py:3:12: error: Unsupported operand types for < '
                        '("int" and "str")  [operator]\n' if right == "s" else "")
            self.check(HEADER + f"""    if n < {right}:
        take("bad")
    else:
        take("also bad")
    take(s)
""", operator + "".join(f"main.py:{loc}: {ARG}" for loc in ("4:14", "6:14", "7:10")))

    def test_reverse_and_ignore(self):
        self.check(HEADER + """    if s >= -2:
        pass
    reveal_type(s <= 0)
    wrong = s > n  # type: ignore[operator]
""", 'main.py:3:13: error: Unsupported operand types for >= ("str" and "int")  [operator]\n'
     'main.py:5:17: note: Revealed type is "Any"\n'
     'main.py:5:22: error: Unsupported operand types for <= ("str" and "int")  [operator]\n')

    def test_checked_exits(self):
        self.check("""from typing import Final
class Size:
    def __init__(self, width: int):
        if width < 0:
            raise ValueError("negative")
        self.width: Final = width
def fail() -> int: raise RuntimeError
def choose(n: int) -> int:
    if n < 0:
        return 0
    else:
        raise TypeError(n, "invalid")
def stop(n: int) -> int:
    if n < 0:
        raise AssertionError()
    else:
        raise Exception
""")

    def test_raise_diagnostics_and_fallthrough(self):
        self.check("""def f(n: int) -> int:
    if n < 0:
        raise ValueError("bad", missing)
    else:
        return "wrong"
def g() -> int:
    raise None
def h(x: int) -> int:
    if x < 0:
        raise x
    return "bad"
def a() -> int: raise 42
def b() -> None: raise Exception
def c() -> None: raise missing
""", '''main.py:3:33: error: Name "missing" is not defined  [name-defined]
main.py:5:16: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:7:5: error: Exception must be derived from BaseException  [misc]
main.py:10:9: error: Exception must be derived from BaseException  [misc]
main.py:11:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:12:17: error: Exception must be derived from BaseException  [misc]
main.py:14:24: error: Name "missing" is not defined  [name-defined]
''')

    def test_reachability_boundaries(self):
        guard = "def f(n: int) -> int:\n    if n < 0:\n        raise ValueError\n"
        self.check(guard, None, reference="main.py:1:1: error: Missing return statement  [return]\n")
        self.check(guard + '    else:\n        return n\n    return "dead"\n', None, reference="")

    def test_uncertain_or_dead_paths_discard_errors(self):
        for source in (
            "def f() -> None: raise",
            "def f(e) -> None: raise e",
            "def f(ValueError: int) -> None: raise ValueError()",
            "ValueError = 1\ndef f() -> None: raise ValueError",
            "class ValueError: pass\ndef f() -> None: raise ValueError()",
            "def f() -> None: raise ValueError(unknown())",
            "def f() -> int:\n    raise ValueError\n    return 1",
            "def f(n: int) -> int:\n    if n < 0:\n        raise ValueError",
            "def f(n: int) -> int:\n    if n < 0:\n        raise ValueError\n        pass",
            "def f(n: int) -> int:\n    if n < 0:\n        raise ValueError\n"
            "    else:\n        return n\n    return 0",
        ):
            with self.subTest(source=source):
                self.check('bad: int = "bad"\n' + source + "\n", None)

    def test_no_partial_results(self):
        prefix = HEADER + "    if n < s:\n        take(s)\n"
        for tail in (
            "    else:\n        n = 2", "    else:\n        raise ValueError(s) from None",
            "    else:\n        return unknown()", "    else:\n        pass\n    else:\n        pass",
            "    elif n > 2:\n        pass", "        if n > 2:\n            pass",
            "    take(s)\n    else:\n        pass", "    else:", "    else:\n        int(1)",
        ):
            with self.subTest(tail=tail):
                self.check(prefix + tail + "\n", None)
        for guard in ("n", "n < 1 < 2", "n < 1 and s", "n is None", "None < n", "n <"):
            with self.subTest(guard=guard):
                self.check(HEADER + f"    if {guard}:\n        take(s)\n", None)
        for annotation in ("object", "int | str", "list[int]", "Any"):
            self.check(f"from typing import Any\ndef f(x: {annotation}) -> bool: return x < x\n", None)


if __name__ == "__main__":
    unittest.main()
