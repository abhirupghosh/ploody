"""Resolved declarations. Set MYPY_SOURCE to the suite pin for differential tests."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from common import ROOT

SOURCE = os.environ.get("MYPY_SOURCE")
PROGRAM = "from typing import Literal\nx: Literal[1] = 2\n"
ERROR = ('main:2: error: Incompatible types in assignment (expression has type '
         '"Literal[2]", variable has type "Literal[1]")\n')
API = """TypeVar = 0
Protocol = 0
Any = object()
Literal = 0
Final = 0
TYPE_CHECKING = 0
Callable = 0
Union = 0
Tuple = 0
Optional = 0
Value = TypeVar("Value", covariant=True)
class Reader(Protocol[Value]):
    def read(self) -> Value: ...
"""


class Interfaces(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.write("stubs/typing.pyi", API)

    def write(self, path, text):
        file = self.cwd / path
        file.parent.mkdir(exist_ok=True, parents=True)
        file.write_text(text)

    def check(self, src, output="", *, unknown=False, cli=False):
        self.write("main.py", src)
        run = subprocess.run([ROOT.parent / "check", "--cli" if cli else "--fixture", "main.py"],
                             cwd=self.cwd, text=True, capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stderr, run.stdout),
                         (3, "UNSUPPORTED\n", "") if unknown else
                         (int(": error:" in output), "SUPPORTED\n", output))

    def test_protocol_marker_does_not_prove_structural_semantics(self):
        for source in (
            "from typing import Protocol as Base\nclass P(Base):\n    x: int\n",
            "import typing as t\nclass P(t.Protocol):\n    x: int\n",
        ):
            with self.subTest(source=source):
                self.check(source, unknown=True)
                self.write("typing.pyi", API)
                self.check(source, unknown=True, cli=True)

    def test_required_exports(self):
        for name, src in (
            ("Literal", "from typing import Literal as L\nx: L[1] = 1"),
            ("Literal", "import typing as t\nx: t.Literal[1] = 1"),
            ("Callable", "import typing as t\nx: t.Callable[[], int]"),
            ("Union", "from typing import Union as U\nx: U[int, str]"),
            ("Optional", "import typing as t\nx: t.Optional[int]"),
            ("Final", "from typing import Final\nx: Final[int] = 1"),
            ("Any", "from typing import Any\nx: Any = 1"),
            ("TYPE_CHECKING", "from typing import TYPE_CHECKING as TC"),
            ("TYPE_CHECKING", "import typing as t\nif t.TYPE_CHECKING:\n    import dep"),
        ):
            self.write("tmp/dep.py", "x = 1")
            self.write("stubs/typing.pyi", API)
            self.check(src)
            for replacement in ("", f"{name} = 1", f"class {name}: pass",
                                f"{name} = 0\n{name} = 0", f"from other import {name}"):
                with self.subTest(src=src, replacement=replacement):
                    stub = "\n".join(replacement if line.startswith(name + " =") else line
                                     for line in API.splitlines())
                    self.write("stubs/typing.pyi", stub)
                    self.check(src, unknown=True)

    def test_qualified_source_getter_requires_marker(self):
        program = """import typing as t
class Box:
    @property
    def size(self) -> t.Optional[int]: return 1
box = Box()
reveal_type(box.size)
"""
        self.check(program, 'main:6: note: Revealed type is "builtins.int | None"\n')
        self.write("tmp/typing.pyi", API.replace("Optional = 0", ""))
        self.check(program, unknown=True)

    def test_resolution_and_cli_shadow(self):
        self.write("tmp/typing.pyi", "Literal = 0")
        self.write("stubs/typing.pyi", "invalid")
        self.check(PROGRAM, ERROR)
        self.write("tmp/typing/__init__.py", "Literal = 0")
        self.check(PROGRAM, unknown=True)
        self.write("tmp/typing/__init__.pyi", API)
        self.check(PROGRAM, ERROR)
        self.write("typing.pyi", API)
        for src in [PROGRAM, "from typing import Any", "import typing", "from typing import TYPE_CHECKING"]:
            self.check(src, unknown=True, cli=True)

    def test_entire_interface_and_dependency_are_checked(self):
        self.write("tmp/api.py", "from typing import Literal\na: Literal[1] = 1")
        self.write("tmp/first.py", "bad: int = 'not an int'")
        self.check("import api\nimport first",
                   'tmp/first.py:1: error: Incompatible types in assignment (expression has type '
                   '"str", variable has type "int")\n')
        for stub in (API.replace("Value:", "Unknown:"), API.replace("covariant", "contravariant"),
                     API.replace("Protocol = 0", ""), API.replace('"Value"', '"Mismatch"'),
                     API + "import missing", API + "if True:\n    Literal = 0",
                     API + "__all__ = []", API + "bad: int = 'error'", API + "Literal = str",
                     API + "Alias = Literal", API.replace("...", "return 1")):
            with self.subTest(stub=stub):
                self.write("stubs/typing.pyi", stub)
                self.check("import api\nimport first", unknown=True)
                self.check(PROGRAM, unknown=True)

    def test_markers_do_not_prove_operations(self):
        self.check("from typing import Tuple\nx: Tuple[int, str]", unknown=True)
        for name in ("TypeVar", "overload", "TypedDict", "Mapping", "Generator"):
            self.write("stubs/typing.pyi", API if name == "TypeVar" else API + f"{name} = 0")
            self.check(f"from typing import {name}", unknown=True)

    def test_no_class_substitution(self):
        for name in ("Generator", "Mapping", "IO"):
            self.write("stubs/typing.pyi", API + f"class {name}: pass")
            self.check(f"from typing import {name}", unknown=True)

    def test_repeated_literal_reveal(self):
        self.check("from typing import Literal\nx: Literal[2, 2]\nreveal_type(x)",
                   'main:3: note: Revealed type is "Literal[2] | Literal[2]"\n')

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_pinned_mutations(self):
        sys.path.insert(0, SOURCE)
        self.addCleanup(sys.path.pop, 0)
        from mypy.build import BuildSource, build
        from mypy.options import Options

        stub = Path(SOURCE, "test-data/unit/lib-stub/typing.pyi").read_text()

        def oracle(program, changed):
            self.write("tmp/typing.pyi", changed)
            opts = Options()
            opts.incremental = False
            opts.cache_dir = os.devnull
            opts.use_builtins_fixtures = True
            opts.hide_error_codes = True
            opts.python_version = (3, 9)
            return build(sources=[BuildSource("main", "__main__", program)], options=opts,
                         alt_lib_path=str(self.cwd / "tmp")).errors

        for name, body in (
            ("Any", "x: Any"),
            ("Callable", "x: Callable[[], int]"),
            ("Union", "x: Union[int, str]"),
            ("Optional", "x: Optional[int]"),
            ("Final", "x: Final[int] = 1"),
            ("TYPE_CHECKING", ""),
        ):
            program = f"from typing import {name}\n{body}\n"
            self.assertEqual(oracle(program, stub), [])
            self.check(program)
            missing = "\n".join(line for line in stub.splitlines() if not line.startswith(name + " ="))
            self.assertIn(f'has no attribute "{name}"', "\n".join(oracle(program, missing)))
            self.check(program, unknown=True)

        program = "from typing import Tuple\nx: Tuple[int, str]\n"
        self.assertIn('Name "tuple" is not defined', "\n".join(oracle(program, stub)))
        self.check(program, unknown=True)

        for changed, expected in (
            (stub, None),
            (stub.replace("Literal = 0", ""), 'Module "typing" has no attribute "Literal"'),
            (stub.replace("Literal = 0", "class Literal: pass"), ERROR.strip()),
            (stub.replace("Literal = 0", "Literal = 1"), ERROR.strip()),
            (stub + "\nLiteral = str\n", 'expression has type "type[str]"'),
            (stub + "\nclass Extra(Generic[T]):\n    def T(self) -> int: ...\n"
                    "    def read(self) -> T: ...\n", 'Function "typing.Extra.T" is not valid as a type'),
            (stub.replace("Literal = 0", "from missing import Literal"), "Cannot find implementation"),
        ):
            errors = oracle(PROGRAM, changed)
            if expected is None:
                self.assertEqual(errors, [ERROR.strip()])
                self.check(PROGRAM, ERROR)
            else:
                self.assertNotEqual(changed, stub)
                self.assertIn(expected, "\n".join(errors))
                self.check(PROGRAM, unknown=True)


if __name__ == "__main__":
    unittest.main()
