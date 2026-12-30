"""Exception binding checks, optionally compared to pinned mypy."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT


class Handlers(unittest.TestCase):
    def check(self, source, expected=None, builtins=None):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "main.py").write_text(source)
            Path(tmp, "empty.ini").write_text("[mypy]\n")
            if builtins is not None:
                Path(tmp, "tmp").mkdir()
                Path(tmp, "tmp/builtins.pyi").write_text(builtins)

            def run(*args):
                p = subprocess.run([*args, "main.py"], cwd=tmp, env=ENV,
                                   text=True, capture_output=True, timeout=15)
                return p.returncode, p.stdout, p.stderr

            actual = run(ROOT.parent / "check", "--fixture" if builtins else "--cli")
            if expected is None:
                self.assertEqual(actual, (3, "", "UNSUPPORTED\n"))
                return
            status = int(bool(expected))
            self.assertEqual(actual, (status, expected, "SUPPORTED\n"))
            if builtins is None and os.getenv("VERIFY_MYPY") == "1":
                self.assertEqual(run(MYPY, *FLAGS), (status, expected, ""))

    def test_tuple_and_invalid_class(self):
        self.check("""class Parent(BaseException): pass
class Child(Parent): pass
class Peer(BaseException): pass
def check() -> None:
    try: pass
    except (Child, Parent) as first:
        narrow = first  # type: Child
    except (Peer, Child) as second:
        wide = second  # type: BaseException
        wrong = second  # type: Peer
    except object as other: pass
""", 'main.py:7:18: error: Incompatible types in assignment (expression has type "Parent", variable has type "Child")  [assignment]\n'
     'main.py:10:17: error: Incompatible types in assignment (expression has type "Peer | Child", variable has type "Peer")  [assignment]\n'
     'main.py:11:12: error: Exception type must be derived from BaseException (or be a tuple of exception classes)  [misc]\n')

    def test_grouped_class_and_tuple_spans(self):
        self.check("""try: pass
except (object) as single: pass
except (object,) as one: pass
except (object, BaseException) as pair: pass
except object as bare: pass
""", "".join(
            f"main.py:{row}:{column}: error: Exception type must be derived from "
            "BaseException (or be a tuple of exception classes)  [misc]\n"
            for row, column in enumerate((9, 8, 8, 8), 2)
        ))
        self.check("try: pass\nexcept (BaseException) as caught: pass", "")
        for nested in ("((object))", "((object,))", "(BaseException, (object,))"):
            self.check(f"try: pass\nexcept {nested} as caught: pass")

    def test_binding(self):
        source = """class Fault(BaseException): pass
try:
    pass
except Fault as caught:
    caught = Fault()
"""
        self.check(source, "")
        self.check(source + "    caught = object()\n",
                   'main.py:6:14: error: Incompatible types in assignment (expression has type "object", variable has type "Fault")  [assignment]\n')
        for tail in ["    copy = caught  # type: Fault", "caught = Fault()",
                     "except Fault as caught: pass", "finally: pass", "else: pass",
                     "    caught = unknown()", "    if caught: pass"]:
            with self.subTest(tail=tail):
                self.check(source + "    caught = object()\n" + tail)
        self.check(source.replace("    pass", "    value = Fault()"))
        self.check(source.replace("Fault as", "Unknown as"))
        self.check(source.replace(": pass", ":\n    def __init__(self, n: int) -> None: pass"))
        self.check("def test(BaseException: object) -> None:\n    try: pass\n    except BaseException as caught: pass")
        self.check("def test(caught: object) -> None:\n    try: pass\n    except BaseException as caught: pass")

    def test_provider_proof_before_publication(self):
        source = "try: pass\nexcept BaseException as problem:\n    problem = object()\n"
        prefix = "class object: pass\n"
        self.check(source, 'main:3: error: Incompatible types in assignment (expression has type "object", variable has type "BaseException")\n',
                   prefix + "class BaseException: pass")
        for suffix in ["", "BaseException = object", "class BaseException(Unknown): pass",
                       "class BaseException: pass\nBaseException = object",
                       "class BaseException:\n    def __init__(self, n: object) -> None: ..."]:
            with self.subTest(suffix=suffix):
                self.check(source, builtins=prefix + suffix)


if __name__ == "__main__":
    unittest.main()
