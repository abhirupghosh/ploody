"""Offline root resolution checks; opt in to mypy and its real typeshed."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from common import FLAGS, ROOT

COMPARE = os.environ.get("PLOODY_COMPARE_MYPY")


class Roots(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        for name in ("src", "site", "interfaces"):
            (self.cwd / name).mkdir()
        self.write("empty.ini", "[mypy]\n")
        self.args = ["--source-root", "src", "--dependency-root", "interfaces",
                     "--dependency-root", "site"]

    def write(self, name, content):
        path = self.cwd / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def check(self, source, output="", *, unsupported=False, oracle_code=None, oracle_clean=False):
        self.write("main.py", source)
        result = subprocess.run([ROOT.parent / "check", "--cli", *self.args, "main.py"],
                                cwd=self.cwd, capture_output=True, text=True, timeout=10)
        code = int(": error: " in output)
        self.assertEqual((result.returncode, result.stderr, result.stdout),
                         (3, "UNSUPPORTED\n", "") if unsupported else (code, "SUPPORTED\n", output))
        if COMPARE and (not unsupported or oracle_code or oracle_clean):
            env = dict(os.environ, MYPYPATH="src:interfaces",
                       PYTHONPATH=os.pathsep.join([str(self.cwd / "site"), os.getenv("PYTHONPATH", "")]))
            ref = subprocess.run([sys.executable, "-m", "mypy", *FLAGS, "--no-incremental", "main.py"],
                                 cwd=self.cwd, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(ref.stderr, "")
            if oracle_code:
                self.assertEqual(ref.returncode, 1)
                self.assertIn(f"[{oracle_code}]", ref.stdout)
            else:
                self.assertEqual((ref.returncode, ref.stdout), (code, output))

    def test_shadowing(self):
        self.write("interfaces/api.pyi", "def send(value: str) -> None: ...")
        source = "from api import send\nsend(1)"
        self.check(source, 'main.py:2:6: error: Argument 1 to "send" has incompatible type "int"; expected "str"  [arg-type]\n')
        self.write("src/api.py", "def send(value: int) -> None: pass")
        self.check(source)
        self.write("src/api.py", "int(1)")
        self.check(source, unsupported=True)

    def test_source_package(self):
        self.write("src/pkg/__init__.py", "from .lib import get")
        self.write("src/pkg/lib.py", "def get() -> str:\n    return 1")
        self.check("from pkg import get\nx: int = get()",
                   'src/pkg/lib.py:2:12: error: Incompatible return value type (got "int", expected "str")  [return-value]\n'
                   'main.py:2:10: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n')
        self.write("interfaces/pkg/__init__.pyi", "")
        self.write("interfaces/pkg/extra.pyi", "n: int")
        self.write("src/pkg/__init__.py", "")
        self.check("import pkg.extra", unsupported=True, oracle_clean=True)

    def test_marker(self):
        self.write("site/vendor/__init__.py", "def get() -> int: return 1")
        self.check("import vendor", unsupported=True, oracle_code="import-untyped")
        self.write("site/vendor/py.typed", "")
        self.check("import vendor\nx: int = vendor.get()")
        self.write("site/vendor/__init__.py", "int(1)")
        self.check("import vendor", unsupported=True)

    def test_unavailable(self):
        self.check("from decimal import Decimal", unsupported=True)
        self.check("import no_such_typed_module",
                   'main.py:1:1: error: Cannot find implementation or library stub for module named "no_such_typed_module"  [import-not-found]\n'
                   'main.py:1:1: note: See https://mypy.readthedocs.io/en/stable/running_mypy.html#missing-imports\n')
        self.args.extend(["--source-root", "absent"])
        self.check("x = 1", unsupported=True)

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_typeshed(self):
        import mypy
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        self.args.extend(["--dependency-root", stdlib])
        self.write("src/api.py", """from typing import TYPE_CHECKING
from datetime import date, datetime, time, timezone
if TYPE_CHECKING:
    from decimal import Decimal

def convert(value: datetime, amount: Decimal) -> date:
    return value
""")
        self.check("""from api import convert
from datetime import datetime as Stamp
from decimal import Decimal
def use(t: Stamp, d: Decimal) -> None:
    reveal_type(convert(t, d))
    convert(d, t)
""", 'main.py:5:17: note: Revealed type is "datetime.date"\n'
      'main.py:6:13: error: Argument 1 to "convert" has incompatible type "Decimal"; expected "datetime"  [arg-type]\n'
      'main.py:6:16: error: Argument 2 to "convert" has incompatible type "datetime"; expected "Decimal"  [arg-type]\n')
        for source in ("from datetime import date\ndate()", "from decimal import Decimal\nDecimal()",
                       "from datetime import nonexistent", "from datetime import timezone\nclass T(timezone): pass"):
            self.check(source, unsupported=True)
        self.write("src/decimal.py", "int(1)")
        self.check("from decimal import Decimal", unsupported=True)
        (self.cwd / "src/decimal.py").unlink()
        self.write("interfaces/decimal.pyi", (stdlib / "decimal.pyi").read_text() + "\n")
        self.check("from decimal import Decimal", unsupported=True)


if __name__ == "__main__":
    unittest.main()
