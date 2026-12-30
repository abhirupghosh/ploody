"""Resolved declarations. Set MYPY_SOURCE to the suite pin for differential tests."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from common import ROOT

SOURCE = os.environ.get("MYPY_SOURCE")
SCALAR_CALL = "def f(x: int, y: str) -> None: pass\nf(1, y='x')\n"
PROVIDER_BINDINGS = (
    ("Alias = int\nclass Bad(Alias, int): ...", 'Duplicate base class "int"'),
    ("class Base: ...\nAlias = Base\nclass Bad(Base, Alias): ...", 'Duplicate base class "Base"'),
    ("__debug__: int", 'Name "__debug__" already defined'),
    ("__debug__ = int", "Incompatible types in assignment"),
    ("from typing import Any as __debug__", 'Incompatible import of "__debug__"'),
    ("import typing as __debug__", "INTERNAL ERROR"),
    ("def f(*__debug__): ...", "INTERNAL ERROR"),
    ("def f(__debug__): ...", ""),
    ("def f(**__debug__): ...", ""),
    ("class C:\n    def m(self, __debug__): ...", ""),
    ("class Base: ...\nclass Other: ...\nAlias = Base\nclass Good(Alias, Other): ...", ""),
)
DESCRIPTOR_WRITE = """class Slot:
    def __get__(self, obj: object, owner: object) -> str: return 'ok'
    def __set__(self, obj: object, value: int) -> None: pass
class Store:
    x = Slot()
s = Store()
s.x = 1
"""
BLOCKING_ENCODINGS = (
    "# coding=doesnotexist", "# coding=ascii\n# café",
    "# coding=unicode_escape\n# \\xZZ", "# coding=unknown_encoding",
    "#!/usr/bin/python\n# -*- coding: unknown -*-",
    "# comment\n# coding:\tASCII\n# café",
)
BLOCKING_COMMENTS = (
    "def bad(x: int) -> int: ... # type: (int) -> int",
    "def bad(x): ... # type: (",
    "def bad(x): # type: (int) -> int\n    # type: (int) -> int\n    pass",
    "def bad(x):\n    pass # type: int",
    "def bad(x): ... # type: int",
    "class X: ... # type: int",
    "pass # type: x",
    "def bad(x): ... # \x00",
    "def bad(x): ... # type: ignoreNOT",
    "class A:\n    pass\n    def bad(x): ... # type: (",
    "def bad(*args, **kwargs): ... # type: nonsense",
    "def bad(x):\n    ... # type: ignorefoo",
    "def bad(x): ... # type: (int) -> int",
    "def bad(x: int): ... # type: () -> int",
)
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


SEQUENCES = """Protocol = 0
Generic = 0
TypeVar = 0
overload = 0
Any = object()
Element = TypeVar("Element", covariant=True)
Key = TypeVar("Key")
class Mapping(Generic[Key, Element]): ...
class Iterable(Protocol[Element]):
    def __iter__(self) -> Iterator[Element]: ...
class Iterator(Iterable[Element], Protocol):
    def __next__(self) -> Element: ...
class Sequence(Iterable[Element]):
    def __len__(self) -> int: ...
    def __getitem__(self, index: Any) -> Element: ...
"""

BUILTINS = """from typing import (Sequence, TypeVar, Iterator, Iterable, Generic, overload)
class object:
    def __init__(self) -> None: ...
class type: ...
class dict: ...
class int: ...
class bool(int): ...
class str: ...
class float: ...
class function: ...
class ellipsis: ...
Item = TypeVar('Item')
class tuple(Generic[Item]): ...
class list(Sequence[Item]):
    @overload
    def __init__(self) -> None: ...
    @overload
    def __init__(self, values: Iterable[Item]) -> None: ...
    def append(self, value: Item) -> None: ...
    def __iter__(self) -> Iterator[Item]: ...
    def __getitem__(self, index: int) -> Item: ...
    def extend(self, values: Iterable[Item]) -> None: ...
    def __len__(self) -> int: ...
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

    def test_alias_providers(self):
        src = "from typing import Optional\nBlank = type(None)\nCode = Optional[int]\nbad: Blank = 1\n"
        api = "Generic = 0\n" + API
        self.write("stubs/typing.pyi", api)
        base = BUILTINS.split("class list")[0].replace(BUILTINS.splitlines()[0], "from typing import TypeVar, Generic")
        base += "class list(Generic[Item]): ...\n"
        self.write("tmp/builtins.pyi", base)
        self.check(src, 'main:4: error: Incompatible types in assignment (expression has type "int", variable has type "None")\n')
        self.check(src + "other: Code[bytes]\n", unknown=True)
        for old, new in (("class type:", "class other:"), ("bool(int)", "bool(str)"),
                         ("class int:", "class int(str):"), ("list(Generic[Item])", "list(Generic[str])")):
            self.write("tmp/builtins.pyi", base.replace(old, new))
            self.check(src, unknown=True)
        self.write("tmp/builtins.pyi", base)
        for marker in ("Optional", "TypeVar", "Generic"):
            self.write("stubs/typing.pyi", api.replace(marker + " = 0", marker + " = 1"))
            self.check(src, unknown=True)

    def test_implicit_builtin_provider(self):
        self.check(SCALAR_CALL)
        for path in ("stubs/builtins.pyi", "tmp/builtins.pyi"):
            self.write(path, BUILTINS)
            self.check(SCALAR_CALL)
            for broken in ("broken =", "class Broken:", "def bad(x: ) -> int: ...",
                           "class Broken:\n    attr: str =", "class Broken(]: ..."):
                with self.subTest(path=path, broken=broken):
                    self.write(path, BUILTINS + broken + "\n")
                    self.check(SCALAR_CALL, unknown=True)
                    self.check("x: int = 'bad'\n", unknown=True)
        self.write("stubs/builtins.pyi", BUILTINS)
        self.write("tmp/builtins.pyi", "broken =\n")
        self.check(SCALAR_CALL, unknown=True)
        self.check(DESCRIPTOR_WRITE, unknown=True)
        self.check(SCALAR_CALL, cli=True)  # Neither directory is on the CLI search path.
        for flag in ("--source-root", "--dependency-root"):
            run = subprocess.run([ROOT.parent / "check", "--cli", flag, "tmp", "main.py"],
                                 cwd=self.cwd, text=True, capture_output=True, timeout=10)
            self.assertEqual((run.returncode, run.stderr, run.stdout), (3, "UNSUPPORTED\n", ""))
        self.write("builtins.pyi", "broken =\n")
        self.check(SCALAR_CALL, cli=True, unknown=True)

    def test_implicit_builtin_encoding(self):
        programs = (SCALAR_CALL, "def empty() -> None: pass\nempty(*())\n",
                    SCALAR_CALL.replace("1, y='x'", "y='x', *(1,)"))
        for root in ("stubs", "tmp"):
            self.write(f"{root}/typing.pyi", SEQUENCES)
            path = f"{root}/builtins.pyi"
            for header in ("# coding: UTF-8\n# café", "#!/usr/bin/python\n# -*- coding=utf_8 -*-",
                           "# coding=ascii", "# comment\n# coding:\tUS-ASCII",
                           "# first\n# second\n# coding=unknown"):
                self.write(path, header + "\n" + BUILTINS)
                for program in programs:
                    with self.subTest(root=root, header=header, program=program):
                        self.check(program)
            for header in BLOCKING_ENCODINGS:
                self.write(path, header + "\n" + BUILTINS)
                for program in programs:
                    with self.subTest(root=root, header=header, program=program):
                        self.check(program, unknown=True)

    def test_implicit_builtin_comments(self):
        programs = (SCALAR_CALL, "def empty() -> None: pass\nempty(*())\n",
                    SCALAR_CALL.replace("1, y='x'", "y='x', *(1,)"), DESCRIPTOR_WRITE,
                    "x: int = 'bad'\n")
        for root in ("stubs", "tmp"):
            self.write(f"{root}/typing.pyi", SEQUENCES)
            path = f"{root}/builtins.pyi"
            self.write(path, BUILTINS + "class Valid: ... # type: ignore[misc]\n")
            self.check(SCALAR_CALL)
            for suffix in (*BLOCKING_COMMENTS, "# \x00", "pass # type: ignore[",
                           "def bad(x, # type: (\n        y): ...", 'def bad(x: "int["): ...',
                           "class Bad:\n    from typing import *", "class Bad(int, int): ...",
                           "def __debug__(): ...", "class __debug__: ..."):
                self.write(path, BUILTINS + suffix + "\n")
                for program in programs:
                    with self.subTest(root=root, suffix=suffix, program=program):
                        self.check(program, unknown=True)

    def test_implicit_builtin_declaration_syntax(self):
        provider = BUILTINS + """
import sys
from typing import Any, cast
class ellipsis: ...
EllipsisType = ellipsis
Ellipsis = ellipsis()
untyped = cast(Any, None)
if sys.version_info >= (9, 0):
    Bound = TypeVar("Bound", bound=object, covariant=True)
    class Holder(Generic[Bound]): ...
"""
        self.write("tmp/builtins.pyi", provider)
        self.check(SCALAR_CALL)
        for old, bad in (("EllipsisType = ellipsis", "EllipsisType ="),
                         ("cast(Any, None)", "cast(Any,) extra"),
                         ("bound=object", "bound="),
                         ("class Holder(Generic[Bound]): ...", "class Holder(Generic[Bound]):")):
            with self.subTest(bad=bad):
                self.write("tmp/builtins.pyi", provider.replace(old, bad))
                self.check(SCALAR_CALL, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_implicit_builtin_oracle(self):
        from mypy.errors import CompileError

        valid = Path(SOURCE, "test-data/unit/lib-stub/builtins.pyi").read_text()
        self.write("tmp/builtins.pyi", valid)
        self.assertEqual(self.list_oracle(SCALAR_CALL), "")
        self.assertEqual(self.list_oracle(DESCRIPTOR_WRITE), "")
        self.check(SCALAR_CALL)
        for header in BLOCKING_ENCODINGS:
            with self.subTest(header=header):
                self.write("tmp/builtins.pyi", header + "\n" + valid)
                with self.assertRaisesRegex(CompileError, "cannot decode file"):
                    self.list_oracle(SCALAR_CALL)
        for suffix in BLOCKING_COMMENTS:
            with self.subTest(suffix=suffix):
                self.write("tmp/builtins.pyi", valid + "\n" + suffix + "\n")
                with self.assertRaises(CompileError):
                    self.list_oracle(SCALAR_CALL)
                self.check(SCALAR_CALL, unknown=True)
        self.write("tmp/builtins.pyi", "broken =\n")
        with self.assertRaisesRegex(CompileError, "Invalid syntax"):
            self.list_oracle(SCALAR_CALL)
        with self.assertRaisesRegex(CompileError, "Invalid syntax"):
            self.list_oracle(DESCRIPTOR_WRITE)
        self.check(SCALAR_CALL, unknown=True)
        run = subprocess.run([sys.executable, "-m", "mypy", "--no-incremental", "main.py"],
                             cwd=self.cwd, env=dict(os.environ, MYPYPATH="tmp"),
                             text=True, capture_output=True, timeout=15)
        self.assertEqual(run.returncode, 2)
        self.assertIn('shadows library module "builtins"', run.stderr)

    def test_builtin_bindings_are_atomic(self):
        for root in ("stubs", "tmp"):
            for suffix, error in PROVIDER_BINDINGS:
                with self.subTest(root=root, suffix=suffix):
                    self.write(root + "/builtins.pyi", BUILTINS + suffix + "\n")
                    self.check(SCALAR_CALL, unknown=bool(error))
                    if error:
                        self.check("reveal_type(1)\nx: int = 'bad'\n", unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_builtin_binding_visibility(self):
        import contextlib
        import io
        import shutil
        from importlib.metadata import version
        from unittest.mock import patch
        from mypy.build import BuildSource, build
        from mypy.options import Options

        self.assertEqual(version("mypy"), "1.20.2")
        relative = "test-data/unit/lib-stub"
        shutil.copytree(Path(SOURCE, relative), self.cwd / relative)
        provider = self.cwd / relative / "builtins.pyi"
        original = provider.read_text()
        # Fixture dependencies silence non-blocking errors. Check identical
        # bytes as a source too, without changing the search path.
        with patch.dict(os.environ, MYPY_TEST_PREFIX=str(self.cwd)):
            for suffix, error in PROVIDER_BINDINGS:
                provider.write_text(original + "\n" + suffix + "\n")
                for explicit in (False, True):
                    with self.subTest(suffix=suffix, explicit=explicit):
                        opts = Options()
                        opts.incremental = False
                        opts.cache_dir = os.devnull
                        opts.use_builtins_fixtures = True
                        opts.python_version = (3, 9)
                        sources = [BuildSource("main", "__main__", SCALAR_CALL)]
                        if explicit:
                            sources.append(BuildSource(str(provider), "builtins", None))
                        if error == "INTERNAL ERROR":
                            with contextlib.redirect_stderr(io.StringIO()) as log, self.assertRaises(SystemExit) as exc:
                                build(sources=sources, options=opts)
                            self.assertEqual(exc.exception.code, 2)
                            self.assertIn(error, log.getvalue())
                            continue
                        result = build(sources=sources, options=opts)
                        self.assertEqual(Path(result.graph["builtins"].path), provider)
                        if explicit and error:
                            self.assertEqual(len(result.errors), 1)
                            self.assertIn(error, result.errors[0])
                        else:
                            self.assertEqual(result.errors, [])

    def test_literal_format_provider(self):
        (self.cwd / "stubs/typing.pyi").unlink()
        api = """class object: ...
class int: ...
class bool(int): ...
class float: ...
class str:
    def format(self, *items: object, **named: object) -> str: ...
"""
        self.write("tmp/builtins.pyi", api)
        program = "'{key.missing}'.format(key=42)\n"
        self.check(program, 'main:1: error: "int" has no attribute "missing"\n')
        for old, new in (("**named", "*named"), ("*items: object", "*items: int"),
                         ("-> str", "-> int"), ("**named", "**items"),
                         ("class bool(int)", "class bool(str)"), ("format(", "other("),
                         ("class int: ...", "class int:\n    def missing(self) -> int: ...")):
            with self.subTest(new=new):
                self.write("tmp/builtins.pyi", api.replace(old, new))
                self.check(program, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_tuple_provider_dependencies(self):
        unit = Path(SOURCE, "test-data/unit")
        for name in ("typing", "_typeshed"):
            self.write(f"tmp/{name}.pyi", (unit / f"lib-stub/{name}.pyi").read_text())
        stub = (unit / "fixtures/tuple.pyi").read_text()
        program = """from typing import Tuple
bad: int = 's'
def flip(parts: Tuple[str, int]) -> Tuple[int, str]:
    return (parts + parts)[3:1:-1]
"""
        self.write("tmp/builtins.pyi", stub)
        self.check(program, 'main:2: error: Incompatible types in assignment (expression has type "str", variable has type "int")\n')
        for old, new in (("__add__", "__radd__"), ("__rmul__", "scale"),
                         ("x: slice", "x: int"), ("n: int", "n: str"),
                         ("covariant=True", "contravariant=True")):
            with self.subTest(old=old):
                self.assertIn(old, stub)
                self.write("tmp/builtins.pyi", stub.replace(old, new))
                self.check(program, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_supplied_tuple_annotations(self):
        unit = Path(SOURCE, "test-data/unit")
        typing = (unit / "lib-stub/typing.pyi").read_text()
        self.write("tmp/_typeshed.pyi", (unit / "lib-stub/_typeshed.pyi").read_text())
        self.write("tmp/builtins.pyi", (unit / "fixtures/tuple.pyi").read_text())
        prefix = """from typing import Tuple, TypeVar
class Base: pass
class Print(Base): pass
fixed: Tuple[Print, Print]
many: Tuple[Base, ...]
"""
        join = """T = TypeVar("T")
def combine(a: T, b: T) -> T: ...
"""
        for tail in (
            "pair: Tuple[Base, Base]\npair = fixed\n",
            "fixed = many\nreveal_type(many)\n",
            join + "reveal_type(combine(fixed, many))\nreveal_type(combine(many, fixed))\n",
            "def empty(x: Tuple[()]) -> None: pass\nempty(())\nempty((1,))\n",
            "def take(*args: Print) -> None:\n    args = many\n",
        ):
            with self.subTest(tail=tail):
                src = prefix + tail
                expected = self.oracle(src, typing, allow_empty_bodies=True)
                self.check(src, "".join(line + "\n" for line in expected))

        bad = prefix + "fixed = many\n"
        for tail in (
            "x: Tuple[int, ...] = (1, 's')",
            "x: Tuple[int] = ('s',)",
            "many = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 's')",
            "many = fixed", "y = len(many)", "y = str(1)", "y = 1 + 2",
            "x: Tuple[Missing, ...]", "x = 1j",
            "def values() -> Tuple[int, ...]: return (1,2,3,4,5,6,7,8,9,10,'s')",
        ):
            with self.subTest(tail=tail):
                self.check(bad + tail + "\n", unknown=True)
        gradual = prefix.replace("import Tuple", "import Any, Tuple") + join
        self.check(gradual + "x: Tuple[Any, ...]\nreveal_type(combine(fixed, x))\n", unknown=True)
        self.check(gradual + "d: Any\nfixed = (d, d)\nreveal_type(fixed)\n", unknown=True)
        for marker in ("Tuple", "TypeVar"):
            self.write("tmp/typing.pyi", typing.replace(marker + " = 0", marker + " = 1"))
            self.check(bad, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_format_provider_dependencies(self):
        unit = Path(SOURCE, "test-data/unit")
        files = {"builtins": (unit / "fixtures/primitives.pyi").read_text()}
        for name in ("typing", "_typeshed"):
            files[name] = (unit / f"lib-stub/{name}.pyi").read_text()
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        program = "'{1.unknown} {0}'.format(1, 'a')\n"
        self.check(program, 'main:1: error: "str" has no attribute "unknown"\n')
        self.check(program.replace("unknown", "split"), unknown=True)
        for name, old, new in (
            ("builtins", "**kwargs: object", "**kwargs: int"),
            ("builtins", "class str(Sequence[str])", "class str(Sequence[int])"),
            ("typing", "Sequence(Iterable[T_co])", "Sequence(Iterable[T])"),
            ("_typeshed", "-> _VT_co", "-> _KT"),
        ):
            with self.subTest(name=name, new=new):
                self.assertIn(old, files[name])
                self.write(f"tmp/{name}.pyi", files[name].replace(old, new))
                self.check(program, unknown=True)
                self.write(f"tmp/{name}.pyi", files[name])

    def dict_interfaces(self):
        unit = Path(SOURCE, "test-data/unit")
        files = {"builtins": (unit / "fixtures/dict.pyi").read_text()}
        for name in ("typing", "_typeshed"):
            files[name] = (unit / f"lib-stub/{name}.pyi").read_text()
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        return files

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_dict_literal_writes(self):
        files = self.dict_interfaces()
        clean = """from typing import Dict as Table
counts: Table[str, int] = {'a': 1, 'b': True}
counts['c'] = 3
labels: Table[int, str] = {}
labels[4] = 'd'
"""
        bad = clean + """counts[2] = 'many'
labels[1] = 2
wrong: Table[int, str] = {0: 'ok', 'one': 1}
"""
        self.check(clean)
        self.assertEqual(self.list_oracle(clean), "")
        expected = ('main:6: error: Invalid index type "int" for "dict[str, int]"; expected type "str"\n'
                    'main:6: error: Incompatible types in assignment (expression has type "str", target has type "int")\n'
                    'main:7: error: Incompatible types in assignment (expression has type "int", target has type "str")\n'
                    'main:8: error: Dict entry 1 has incompatible type "str": "int"; expected "int": "str"\n')
        self.assertEqual(self.list_oracle(bad), expected)
        self.check(bad, expected)
        for tail in (
            "alias = counts", "Table = counts", "counts.clear()", "counts['x']",
            "counts['x'] = counts['y']", "counts['x'] = -1", "labels[1] = 'a' + 'b'",
            "labels[1] = unknown", "other: Table[str, int] = counts",
            "other: Table[str, int] = {'x': -1}", "del counts['a']",
        ):
            with self.subTest(tail=tail):
                self.check(bad + tail + "\n", unknown=True)
        for name, old, new in (
            ("builtins", "Mapping[KT, VT]", "Mapping[VT, KT]"),
            ("builtins", "__setitem__", "store"),
            ("builtins", "k: KT, v: VT", "k: VT, v: KT"),
            ("builtins", "v: VT) -> None", "v: VT) -> int"),
            ("typing", "Generic[T, T_co]", "Generic[T_co, T]"),
            ("typing", "key: T) -> T_co", "key: T) -> T"),
            ("_typeshed", "-> _VT_co", "-> _KT"),
        ):
            with self.subTest(name=name, old=old):
                self.assertIn(old, files[name])
                self.write(f"tmp/{name}.pyi", files[name].replace(old, new))
                self.check(bad, unknown=True)
                self.write(f"tmp/{name}.pyi", files[name])

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_dict_overload_contract(self):
        files = self.dict_interfaces()
        src = """from typing import Dict as Lookup
labels = [('pear', 4), ('kiwi', 3)]
counts = dict(labels, plum='many')  # type: Lookup[str, int]
codes = [(7, 'ref')]
dict(codes, name='label')
attrs = dict(total=2, count=4)
attrs.unavailable
"""
        expected = ('main:3: error: Argument "plum" to "dict" has incompatible type "str"; expected "int"\n'
                    'main:5: error: Keyword argument only valid with "str" key type in call to "dict"\n'
                    'main:7: error: "dict[str, int]" has no attribute "unavailable"\n')
        self.check(src, expected)
        self.assertEqual(self.list_oracle(src), expected)
        for name, old, new in (
            ("builtins", "**kwargs: VT", "**kwargs: KT"),
            ("builtins", "Tuple[KT, VT]", "Tuple[VT, KT]"),
            ("builtins", "class list(Sequence[T])", "class list(Sequence[int])"),
            ("typing", "Sequence(Iterable[T_co])", "Sequence(Iterable[T])"),
            ("_typeshed", "-> _VT_co", "-> _KT"),
        ):
            with self.subTest(name=name, new=new):
                self.assertIn(old, files[name])
                self.write(f"tmp/{name}.pyi", files[name].replace(old, new))
                self.check(src, unknown=True)
                self.write(f"tmp/{name}.pyi", files[name])
        for member in ("keys", "update", "get", "getz"):
            self.check(src.replace("unavailable", member), unknown=True)

    def list_interfaces(self, typing=SEQUENCES, builtins=BUILTINS):
        self.write("tmp/typing.pyi", typing)
        self.write("tmp/builtins.pyi", builtins)

    def list_oracle(self, source):
        from importlib.metadata import version
        from mypy.build import BuildSource, build
        from mypy.options import Options

        self.assertEqual(version("mypy"), "1.20.2")
        opts = Options()
        opts.incremental = False
        opts.cache_dir = os.devnull
        opts.use_builtins_fixtures = True
        opts.hide_error_codes = True
        opts.reveal_verbose_types = True
        opts.python_version = (3, 9)
        result = build(sources=[BuildSource("main", "__main__", source)], options=opts,
                       alt_lib_path=str(self.cwd / "tmp"))
        return "".join(line + "\n" for line in result.errors)

    def test_dataclass_cli(self):
        from common import ENV, FLAGS, MYPY

        self.write("empty.ini", "[mypy]\n")
        prefix = "from dataclasses import dataclass, field\n@dataclass\nclass Item:\n"
        cases = [
            ("    n: int\n    text: str = 'ok'\nItem(1)\n", ""),
            ("    n: int = field(default='bad')\n",
             'main.py:4:14: error: Incompatible types in assignment (expression has type '
             '"str", variable has type "int")  [assignment]\n'),
            ("    n: int = 0\n    text: str\n",
             "main.py:5:5: error: Attributes without a default cannot follow attributes with one  [misc]\n"),
            ("    n: int = field(kw_only=True)\n    text: str\nItem('a')\n",
             'main.py:6:1: error: Missing named argument "n" for "Item"  [call-arg]\n'),
            ("    n: int = field(init=False)\nItem(1)\n",
             'main.py:5:1: error: Too many arguments for "Item"  [call-arg]\n'),
        ]
        for tail, expected in cases:
            with self.subTest(tail=tail):
                self.check(prefix + tail, expected, cli=True)
                if os.getenv("VERIFY_MYPY") == "1":
                    run = subprocess.run([MYPY, *FLAGS, "--no-incremental", "main.py"], cwd=self.cwd,
                                         env=ENV, capture_output=True, text=True, timeout=20)
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (int(bool(expected)), expected, ""))
        for tail in ("    n: int = field(default_factory=int)", "    n: int = field(init=1)",
                     "    n: int = field(init=True, init=False)", "    n: int\nfield = 0",
                     "    n: int\nItem('x')\nint(1)", "    n: int\n@dataclass\nclass Child(Item): pass"):
            self.check(prefix + tail, cli=True, unknown=True)
        for path in ("dataclasses.py", "dataclasses.pyi", "dataclasses/__init__.pyi"):
            self.write(path, "def dataclass(x: int) -> str: ...\n")
            self.check(prefix + cases[1][0], cli=True, unknown=True)
            (self.cwd / path).unlink()

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_dataclass_providers(self):
        unit = Path(SOURCE, "test-data/unit")
        for name in ("typing", "typing_extensions", "dataclasses", "_typeshed", "collections", "sys"):
            self.write(f"stubs/{name}.pyi", (unit / f"lib-stub/{name}.pyi").read_text())
        self.write("tmp/builtins.pyi", (unit / "fixtures/dataclasses.pyi").read_text())
        src = """from dataclasses import dataclass, field
@dataclass
class Product:
    hidden: bool = field(init=False, default=True)
    price: int = field(kw_only=True)
    name: str
    stock: int = field(default=2)
reveal_type(Product)
p = Product('x', price=1)
reveal_type(p.hidden)
Product(1, price='bad')
"""
        for program in (src, src.replace("stock: int = field(default=2)", "stock: int = 'bad'"),
                        src.replace("name: str", "name: str = 'x'").replace("stock: int = field(default=2)", "stock: int"),
                        src + "Product('x')\n", src + "Product('x', name='y', price=2)\n"):
            with self.subTest(program=program):
                expected = self.list_oracle(program)
                self.assertIn("Revealed type", expected)
                self.assertIn("incompatible type", expected)
                self.check(program, expected)
        inherited = """from dataclasses import dataclass, field
@dataclass
class Base:
    n: int
    hidden: bool = field(init=False)
@dataclass
class Mid(Base):
    title: str
    n: int
@dataclass
class Leaf(Mid):
    active: bool = field(kw_only=True)
reveal_type(Leaf)
item = Leaf(1, 'ok', active=True)
reveal_type(item.hidden)
Leaf('bad', 1, active=False)
Leaf(1, 'ok')
Leaf(1, 'ok', active=True, n=2)
Leaf(1, 'ok', active=True, extra=2)
"""
        self.check(inherited, self.list_oracle(inherited))
        base = """from dataclasses import dataclass, field
@dataclass
class A:
    x: int
"""
        for program in (base + "A(int())\n", inherited + "Base(int())\n"):
            self.check(program, self.list_oracle(program))
        mixed = base.rstrip() + " = field(kw_only=True)\n    y: str\n"
        for tail in (
            "@dataclass\nclass B(A):\n    x: int\nB(1, 's')\nB('s', 1)\nB('s')\nB(1)\n",
            "@dataclass\nclass B(A):\n    y: str = field(kw_only=True)\nreveal_type(B)\nB()\n",
            "@dataclass\nclass B(A):\n    z: bool\n@dataclass\nclass C(B):\n    x: int\n"
            "reveal_type(C)\nC(1, 's', True)\n",
        ):
            self.check(mixed + tail, self.list_oracle(mixed + tail))
        for expression in ("1 + 2", "-1", "+1", "1 * 2", "int(1)"):
            with self.subTest(expression=expression):
                self.check(inherited + f"Base({expression})\n", unknown=True)
        for default in ("-1", "+1", "field(default=-1)", "field(default=+1)"):
            adjacent = f"@dataclass\nclass Extra:\n    x: int = {default}\n"
            self.check(inherited.replace("reveal_type(Leaf)", adjacent + "reveal_type(Leaf)"), unknown=True)
        fields = ("", " = 1", " = field(kw_only=True)", " = field(init=False)",
                  " = field(default=1, kw_only=True)")
        calls = ("", "1", "1,2", "'x'", "a=1", "b=1", "c=1", "a=1,b='x'", "1,a=2", "1,b=2", "1,2,3")
        for left in fields:
            for right in fields:
                with self.subTest(left=left, right=right):
                    program = ("from dataclasses import dataclass, field\n@dataclass\nclass Box:\n"
                               f"    a: int{left}\n    b: int{right}\nreveal_type(Box)\n")
                    program += "".join(f"Box({args})\n" for args in calls)
                    self.check(program, self.list_oracle(program))
        for path, before, after in (
            ("stubs/dataclasses.pyi", "-> Type[_T]", "-> int"),
            ("stubs/dataclasses.pyi", "init: bool", "init: str"),
            ("stubs/dataclasses.pyi", "default: _T", "default: str"),
            ("stubs/dataclasses.pyi", "@overload", "@unknown"),
            ("stubs/dataclasses.pyi", "class KW_ONLY:", "field = 1\nclass KW_ONLY:"),
            ("stubs/typing.pyi", "Type = 0", "Type = 1"),
            ("stubs/typing.pyi", "Type = 0", "Type = 0\nfrom other import Type"),
            ("stubs/typing_extensions.pyi", "import typing", "import typing\n__all__ = ['TypeGuard']"),
            ("tmp/builtins.pyi", "from typing_extensions import override",
             "from typing_extensions import override\nfrom other import override"),
            ("tmp/builtins.pyi", "class bool(int)", "class bool(str)"),
            ("stubs/typing_extensions.pyi", "override(__arg: _T)", "override(__arg: int)"),
        ):
            with self.subTest(path=path, before=before):
                original = (self.cwd / path).read_text()
                self.assertIn(before, original)
                self.write(path, original.replace(before, after))
                self.check(src, unknown=True)
                self.write(path, original)
        self.write("tmp/dataclasses.pyi", "def dataclass(x: int) -> int: ...\n")
        self.assertIn('Module "dataclasses" has no attribute "field"', self.list_oracle(src))
        self.check(src, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_class_callback_providers(self):
        root = Path(SOURCE, "test-data/unit/lib-stub")
        files = {n: (root / f"{n}.pyi").read_text() for n in ("builtins", "typing", "_typeshed")}
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        source = """from typing import Callable, Type
class Parent: pass
class Item(Parent):
    def __init__(self, n: int) -> None: pass
cls: Type[Item]
build: Callable[[bool], Parent] = Item
factory: Callable[..., Parent]
factory = cls
"""
        self.check(source)
        self.assertEqual(self.list_oracle(source), "")
        source += """bad: Callable[[], Item] = Item
if int():
    cls = build
"""
        expected = ('main:9: error: Incompatible types in assignment (expression has type '
                    '"type[Item]", variable has type "Callable[[], Item]")\n'
                    'main:11: error: Incompatible types in assignment (expression has type '
                    '"Callable[[bool], Parent]", variable has type "type[Item]")\n')
        self.check(source, expected)
        self.assertEqual(self.list_oracle(source), expected)
        for name, old, new in (
            ("typing", "Type = 0", "class Type: pass"),
            ("typing", "Callable = 0", "class Callable: pass"),
            ("builtins", "bool(int)", "bool(str)"),
            ("builtins", "__init__(self) -> None", "__init__(self, x: int) -> None"),
            ("_typeshed", "-> _VT_co", "-> _KT"),
        ):
            with self.subTest(name=name, new=new):
                self.assertIn(old, files[name])
                self.write(f"tmp/{name}.pyi", files[name].replace(old, new, 1))
                self.check(source, unknown=True)
                oracle = self.list_oracle(source)
                if name == "builtins":
                    self.assertIn("main:6:" if old == "bool(int)" else "main:10:", oracle)
                else:
                    self.assertEqual(oracle, expected)
                self.write(f"tmp/{name}.pyi", files[name])

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_forwarding_dependencies(self):
        unit = Path(SOURCE, "test-data/unit")
        files = {"builtins": (unit / "fixtures/paramspec.pyi").read_text()}
        for name in ("typing", "_typeshed"):
            files[name] = (unit / f"lib-stub/{name}.pyi").read_text()
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        source = """from typing import Callable, ParamSpec
Pack = ParamSpec("Pack")
def use(fn: Callable[Pack, int], *a: Pack.args, **k: Pack.kwargs) -> int:
    return fn(*a, **k)
def broken(fn: Callable[Pack, int], **named: Pack.kwargs) -> None: ...
"""
        expected = ('main:5: error: ParamSpec must have "*args" typed as "Pack.args" '
                    'and "**kwargs" typed as "Pack.kwargs"\n')
        self.check(source, expected)
        self.assertEqual(self.list_oracle(source), expected)
        for name, old, new in (
            ("typing", "ParamSpec = 0", "ParamSpec = 1"),
            ("typing", "Callable = 0", "class Callable: pass"),
            ("typing", "ParamSpec = 0", "ParamSpec = TypeVar('ParamSpec')"),
            ("builtins", "tuple(Sequence[T_co]", "tuple(Sequence[T]"),
            ("builtins", "dict(Mapping[KT, VT])", "dict(Mapping[KT, KT])"),
            ("builtins", "bool(int)", "bool(str)"),
            ("_typeshed", "-> _VT_co", "-> _KT"),
        ):
            with self.subTest(name=name, new=new):
                self.assertIn(old, files[name])
                self.write(f"tmp/{name}.pyi", files[name].replace(old, new))
                self.check(source, unknown=True)
                self.write(f"tmp/{name}.pyi", files[name])

    def test_list_iteration_contract(self):
        provider = BUILTINS.split("class list")[0] + (
            "class list(Iterable[Item], Generic[Item]):\n"
            "    def __iter__(self) -> Iterator[Item]: ...\n")
        source = ("from typing import List as Vector\nclass Parent: pass\n"
                  "class Child(Parent): pass\nitems: Vector[Child]\n"
                  "wide: Vector[Parent] = [x for x in items]\n"
                  "wrong: Vector[str] = [item for item in items]\n")
        expected = ('main:6: error: List comprehension has incompatible type '
                    'List[Child]; expected List[str]\n')
        for builtins in (provider, BUILTINS):
            self.list_interfaces(builtins=builtins)
            self.check(source, expected)
            if os.getenv("VERIFY_MYPY") == "1":
                self.assertEqual(self.list_oracle(source), expected)
        for old, new in (("Iterator[Item]", "Iterator[str]"),
                         ("Iterable[Item]", "Iterable[int]"),
                         ("__iter__", "__other__"), ("Generic[Item]", "Generic[Other]")):
            with self.subTest(new=new):
                self.list_interfaces(builtins=provider.replace(old, new))
                self.check(source, unknown=True)
        self.list_interfaces(builtins=provider)
        for tail in ("items.append(1)", "first = items[0]", "flag = 1 in items"):
            self.check(source + tail + "\n", unknown=True)

    def test_list_contract(self):
        self.list_interfaces()
        variance = ('main:4: note: "list" is invariant -- see '
                    'https://mypy.readthedocs.io/en/stable/common_issues.html#variance\n'
                    'main:4: note: Consider using "Sequence" instead, which is covariant\n')
        for source, expected in (
            ("from typing import List as Items\nx: Items[int]\ny: Items[float]\ny = x\n",
             'main:4: error: Incompatible types in assignment (expression has type '
             '"list[int]", variable has type "list[float]")\n' + variance),
            ("import typing as t\nclass Base: pass\nclass Child(Base): pass\n"
             "values: t.List[Base] = [Child(), 2]\nreveal_type(values)\n",
             'main:4: error: List item 1 has incompatible type "int"; expected "Base"\n'
             'main:5: note: Revealed type is "builtins.list[__main__.Base]"\n'),
            ("from typing import List as Vector\nclass Point: pass\n"
             "points = ([Point()])  # type: Vector[object]\n", ""),
            ("from typing import List\ndef take(xs: List[str]) -> None: pass\n"
             "take([])\ntake(['ok', 1])\n",
             'main:4: error: List item 1 has incompatible type "int"; expected "str"\n'),
            ("from typing import List\nx: List[int] = [True]\nx.append('bad')\n",
             'main:3: error: Argument 1 to "append" of "list" has incompatible type '
             '"str"; expected "int"\n'),
            ("x: list[float] = [True, 1]\n", ""),
        ):
            with self.subTest(source=source):
                self.check(source, expected)
                if os.getenv("VERIFY_MYPY") == "1":
                    self.assertEqual(self.list_oracle(source), expected)

    def test_starred_calls_validate_supplied_providers(self):
        sources = (
            "def empty() -> None: pass\nempty(*())\n",
            "def take(x: int, *, y: str) -> None: pass\ntake(y='ok', *(1,))\n",
            "from typing import Any\ndef empty() -> None: pass\nd: Any\nempty(*d)\n",
        )
        for source in sources:
            with self.subTest(source=source):
                self.list_interfaces()
                self.check(source)
                if os.getenv("VERIFY_MYPY") == "1":
                    self.assertEqual(self.list_oracle(source), "")
                for builtins in ("broken =\n", "", BUILTINS.replace("class tuple", "class missing"),
                                 BUILTINS.replace("class bool(int)", "class bool")):
                    self.list_interfaces(builtins=builtins)
                    self.check(source, unknown=True)
                    self.check("bad: int = 'x'\n" + source, unknown=True)
                self.list_interfaces(typing=SEQUENCES.replace("-> Element", "-> int"))
                self.check(source, unknown=True)

    def test_empty_star_without_typing_provider(self):
        self.write("tmp/builtins.pyi", "broken =\n")
        (self.cwd / "stubs/typing.pyi").unlink()
        self.check("def empty() -> None: pass\nempty(*())\n", unknown=True)

    def test_unreachable_star_preserves_provider_requirement(self):
        self.write("main.py", "def f() -> None: pass\nif False:\n    f(*())\n")
        self.list_interfaces(builtins="broken =\n")
        run = subprocess.run([ROOT.parent / "check", "--fixture", "--warn-unreachable", "main.py"],
                             cwd=self.cwd, text=True, capture_output=True, timeout=10)
        self.assertEqual((run.returncode, run.stderr, run.stdout), (3, "UNSUPPORTED\n", ""))

    def test_starred_list_requires_iterator_proof(self):
        source = "def save(x: str) -> None: pass\nsave(*[1])\n"
        expected = 'main:2: error: Argument 1 to "save" has incompatible type "*list[int]"; expected "str"\n'
        self.list_interfaces()
        self.check(source, expected)
        if os.getenv("VERIFY_MYPY") == "1":
            self.assertEqual(self.list_oracle(source), expected)
        self.list_interfaces(builtins=BUILTINS.replace("-> Iterator[Item]", "-> Iterator[str]"))
        self.check("bad: int = 'x'\n" + source, unknown=True)

    def test_reject_altered_interfaces_atomically(self):
        source = "bad: int = 's'\nfrom typing import List\nx: List[int] = [1]\n"
        for old, new in (
            ("covariant=True", "contravariant=True"),
            ("-> Iterator[Element]", "-> Iterable[Element]"),
            ("-> Element", "-> int"),
            ("index: Any", "index: Element"),
            ("Sequence(Iterable", "Sequence(Iterator"),
            ("overload = 0", ""), ("Generic = 0", ""), ("TypeVar = 0", ""),
            ("Any = object()", "Any = 0"), ("class Mapping", "class Other"),
        ):
            with self.subTest(old=old):
                self.list_interfaces(typing=SEQUENCES.replace(old, new))
                self.check(source, unknown=True)
        for suffix in ("List = 0", "class List: ...", "from elsewhere import List",
                       "def unrelated(x: Missing) -> int: ...", "if True:\n    pass"):
            with self.subTest(suffix=suffix):
                self.list_interfaces(typing=SEQUENCES + suffix)
                self.check(source, unknown=True)
        for old, new in (
            ("TypeVar('Item')", "TypeVar('Item', covariant=True)"),
            ("TypeVar('Item')", "TypeVar('Other')"),
            ("class list", "class Other"), ("Sequence[Item]", "Generic[Item]"),
            ("-> Iterator[Item]", "-> Iterable[Item]"),
            ("index: int", "index: str"), ("value: Item", "value: object"),
            ("def append", "def add"), ("def extend", "def extra"),
            (BUILTINS[BUILTINS.index("    @overload"):BUILTINS.index("    def append")], ""),
            ("@overload", ""), ("Iterator, ", ""), ("class int: ...", ""),
            ("class dict: ...", ""), ("class bool(int)", "class bool"), ("class float: ...", "class float: invalid"),
            ("class type: ...", "class type: ...\nimport missing"),
            ("class str: ...", "class str: ...\nclass str: ..."),
        ):
            with self.subTest(old=old):
                self.list_interfaces(builtins=BUILTINS.replace(old, new))
                self.check(source, unknown=True)
                self.check("x: list[int] = [1]", unknown=True)

    def test_list_shadowing_and_missing_dependencies(self):
        source = "from typing import List\nx: List[int] = []\n"
        self.write("stubs/typing.pyi", SEQUENCES)
        self.check(source, unknown=True)
        self.list_interfaces()
        for program in (
            "from typing import List\nclass List: pass\nx: List[int] = []",
            "import typing as t\nt = 1\nx: t.List[int] = []",
            "from typing import List as V\ndef f(V: int) -> None:\n    x: V[int] = []",
            "class list: pass\n" + source,
            "from typing import List\nx: List[Missing] = []",
            "from typing import List\nx: List[bytes] = []",
            "reveal_type(1)\n" + source + "x.append(*x)",
        ):
            with self.subTest(program=program):
                self.check(program, unknown=True)
        self.write("tmp/typing/__init__.py", "pass")
        self.check(source, unknown=True)
        self.write("builtins.pyi", BUILTINS)
        self.check(source, unknown=True, cli=True)

    @unittest.skipUnless(os.getenv("VERIFY_MYPY") == "1", "requires mypy 1.20.2")
    def test_list_oracle_rejects_altered_targets(self):
        for typing, builtins, bad in (
            (SEQUENCES + "class List: ...", BUILTINS, "expects no type arguments"),
            (SEQUENCES, BUILTINS.replace("class list", "class Other"), 'has no attribute "List"'),
            (SEQUENCES, BUILTINS.replace("TypeVar('Item')", "TypeVar('Item', covariant=True)"),
             "Cannot use a covariant type variable as a parameter"),
            (SEQUENCES, BUILTINS.replace("value: Item", "value: str"), 'expected "str"'),
            (SEQUENCES, BUILTINS.replace("def append", "def other"), 'has no attribute "append"'),
        ):
            source = "from typing import List\nx: List[int]\nx.append(1)\n"
            with self.subTest(bad=bad):
                self.list_interfaces(typing, builtins)
                self.assertIn(bad, self.list_oracle(source))
                self.check(source, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_scalar_generic_signatures(self):
        unit = Path(SOURCE, "test-data/unit")
        typing = (unit / "lib-stub/typing.pyi").read_text()
        builtins = (unit / "fixtures/bool.pyi").read_text()
        (self.cwd / "stubs/typing.pyi").unlink()
        self.write("tmp/builtins.pyi", builtins)
        prefix = "from typing import TypeVar as Slot, Generic\n"
        method = """class Channel(Generic[Item]):
    def put(self,
            arg: Item) -> None:
        return None
"""
        function = "def echo(\n    arg: Item\n) -> Item: return arg\n"
        identity = """class Channel(Generic[Item]):
    def echo(self, arg: Item
    ) -> Item: return arg
"""
        for direction in ("covariant", "contravariant"):
            decl = prefix + f"Item = Slot('Item', {direction}=True)\n"
            for body in (method, function, identity, method.replace("put", "__init__"),
                         "def send(\n    a: Item, b: Item,\n    c: Item\n) -> None: pass\n",
                         "def __private(arg: Item) -> None: pass\n",
                         "def __post_init__(arg: Item) -> None: pass\n",
                         method.replace("arg: Item", "arg:\n                Item")):
                with self.subTest(direction=direction, body=body):
                    program = decl + body
                    errors = self.oracle(program, typing)
                    self.check(program, "".join(line + "\n" for line in errors))
        bad = prefix + "Item = Slot('Item', covariant=True)\n" + method
        self.check(bad + "int(1)\n", unknown=True)
        for marker in ("Generic", "TypeVar"):
            errors = self.oracle(bad, typing.replace(marker + " = 0", ""))
            self.assertIn(f'has no attribute "{marker}"', "\n".join(errors))
            self.check(bad, unknown=True)
        self.write("tmp/typing.pyi", typing)
        for name, provider, old, new in (
            ("typing", typing, "TypeVar = 0", "TypeVar = 1"),
            ("typing", typing, "Generic = 0", "Generic = TypeVar('Generic')"),
            ("builtins", builtins, "bool(int)", "bool(str)"),
            ("builtins", builtins, "tuple(Generic[T])", "tuple(Generic[int])"),
            ("builtins", builtins, "from typing import", "import _typeshed\nfrom typing import"),
        ):
            with self.subTest(provider=name, change=new):
                self.assertIn(old, provider)
                self.write(f"tmp/{name}.pyi", provider.replace(old, new))
                self.check(bad, unknown=True)
                self.write(f"tmp/{name}.pyi", provider)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_supplied_plain_protocol(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        files = {name: (unit / f"{name}.pyi").read_text()
                 for name in ("typing", "builtins", "_typeshed")}
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        source = """from typing import Protocol as Contract
class Port(Contract):
    def emit(self, n: int) -> str:
        pass
    tag: int
class Device:
    def emit(self, count: object) -> str: return ""
    tag: int
class Broken:
    emit: int
class Wrong:
    def emit(self, count: str) -> str: return ""
    tag: int
def connect(port: Port) -> None:
    port.emit(1)
connect(Device())
connect(Broken())
bad: Port = Wrong()
"""
        clean = source.split("connect(Broken())")[0]
        for program in (clean, source, source.replace("        pass", "        ..."),
                        source.replace("port.emit(1)", "port.emit()\n    port.unknown"),
                        source.replace("emit: int", "pass"),
                        source.replace("tag: int", "tag: bool", 1)):
            with self.subTest(program=program):
                errors = self.oracle(program, files["typing"])
                self.assertEqual(bool(errors), program != clean)
                self.check(program, "".join(line + "\n" for line in errors))

        for name, old, new in (
            ("typing", "Protocol = 0", "Protocol = 1"),
            ("typing", "Protocol = 0", ""),
            ("builtins", "class bool(int)", "class bool(str)"),
            ("_typeshed", "def keys", "def values"),
        ):
            with self.subTest(name=name, new=new):
                self.assertIn(old, files[name])
                self.write(f"tmp/{name}.pyi", files[name].replace(old, new))
                self.check(source, unknown=True)
                self.write(f"tmp/{name}.pyi", files[name])

        for tail in ("int(1)", "port = Port()", "class Child(Port): pass",
                     "def use(p: Port) -> None:\n    p.emitt"):
            with self.subTest(tail=tail):
                self.check(source + tail + "\n", unknown=True)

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

    def test_large_fixture_contract(self):
        stub = API + "".join(f"class Extra{i}: ...\n" for i in range(1024))
        self.write("stubs/typing.pyi", stub)
        self.check(PROGRAM, ERROR)
        for tail in ("class Invalid(Missing): ...\n", "#" * (256 * 1024),
                     "".join(f"class More{i}: ...\n" for i in range(3072))):
            self.write("stubs/typing.pyi", stub + tail)
            self.check(PROGRAM, unknown=True)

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

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_supplied_union_overload_calls(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        files = {name: (unit / f"{name}.pyi").read_text()
                 for name in ("typing", "builtins", "_typeshed")}
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        program = """from typing import overload, Union as Either, Optional as Maybe
@overload
def classify(value: None) -> int: ...
@overload
def classify(value: str) -> str: ...
def classify(value: object) -> object: return value
@overload
def accept(value: Either[int, str]) -> str: ...
@overload
def accept(value: object) -> object: ...
def accept(value: object) -> object: return value
item: Maybe[str]
arg: Either[str, int]
reveal_type(classify(item))
reveal_type(accept(arg))
"""
        for impl in (program, program.replace("classify(value: object) -> object",
                                              "classify(value: str) -> str")):
            expected = self.oracle(impl, files["typing"])
            self.assertEqual(len(expected), 2 if impl == program else 4)
            self.check(impl, "".join(line + "\n" for line in expected))
        for suffix in ("arg[0]", "other: Maybe[str] = item[0]", "other: Maybe[Missing]",
                       "other: Either[int, str] = accept(arg)", "classify(arg)"):
            with self.subTest(suffix=suffix):
                self.check(program + suffix, unknown=True)
        for marker in ("Union", "Optional", "overload"):
            with self.subTest(marker=marker):
                self.write("tmp/typing.pyi", files["typing"].replace(f"{marker} = 0", ""))
                self.check(program, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_star_import_checks_overload_providers(self):
        unit = Path(SOURCE, "test-data/unit")
        for name in ("typing", "_typeshed"):
            self.write(f"stubs/{name}.pyi", (unit / f"lib-stub/{name}.pyi").read_text())
        self.write("tmp/api.pyi", """from typing import overload
@overload
def choose(*items: int) -> int: ...
@overload
def choose(*items: int) -> str: ...
""")
        main = "from api import *\n"
        for provider, dependency in (("dict", "Union"), ("tuple", "Type")):
            with self.subTest(provider=provider):
                src = (unit / f"fixtures/{provider}.pyi").read_text()
                self.write("tmp/builtins.pyi", src)
                self.check(main, "tmp/api.pyi:5: error: Overloaded function signature 2 will never be "
                                 "matched: signature 1's parameter type(s) are the same or broader\n")
                self.check(main + "1 * 2\n", unknown=True)
                self.write("tmp/builtins.pyi", src.replace("bool(int)", "bool(str)"))
                self.check(main, unknown=True)
                self.write("tmp/builtins.pyi", src)
                typing = (unit / "lib-stub/typing.pyi").read_text()
                self.write("tmp/typing.pyi", typing.replace(f"{dependency} = 0", ""))
                self.check(main, unknown=True)
                (self.cwd / "tmp/typing.pyi").unlink()

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_applied_constructors(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        typing = (unit / "typing.pyi").read_text()
        for name in ("builtins", "_typeshed"):
            self.write(f"tmp/{name}.pyi", (unit / f"{name}.pyi").read_text())
        prefix = """from typing import Generic, TypeVar
T = TypeVar("T")
U = TypeVar("U")
class Label: ...
class Box(Generic[T]):
    def __init__(self, item: T) -> None: ...
class Pair(Generic[T, U]):
    def __init__(self, left: T, right: U) -> None: ...
class Named(Pair[str, U]): ...
class Empty(Generic[T]): ...
"""
        for calls in (
            "Box[int](1)",
            "Box[int]()\nBox[str]('a', 'b')",
            "Box[str](1)\nBox[int]('x')",
            "Pair[str, int](1, 'x')",
            "Named[int]('x', 1)\nNamed[int]('x', 'y')",
            "item = Empty[Label]()\nreveal_type(item)",
            "box = Box[str]('x')\nreveal_type(box)",
        ):
            with self.subTest(calls=calls):
                src = prefix + calls + "\n"
                expected = self.oracle(src, typing)
                self.check(src, "".join(line + "\n" for line in expected))
        for expr in (
            "Box[int]('wrong', 2)", "Named[int](1)", "Pair[str, int](False)",
            "Box[int, str](1)", "Pair[int](1, 2)", "Box[T](1)", "Box[Box](1)",
            "Box[Missing](1)", "Box[Later](1)\nclass Later: ...",
            "Box[int]", "Box[int](1)[0]", "Box[int]([1][0])", "Box[int](1 + 2)",
            "Box[int](item=1)", "Box[int](*xs)", "Box[int](1).item",
            "Label[int]()", "x = Box[int](1)\nx[0]", "Box[int](1) or False",
            "def f(Box: int) -> None:\n    Box[int](1)",
        ):
            with self.subTest(expr=expr):
                self.check(prefix + "Box[int]('bad')\n" + expr + "\n", unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_specialized_field_defaults(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        files = {name: (unit / f"{name}.pyi").read_text()
                 for name in ("typing", "builtins", "_typeshed")}
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        program = """from typing import Generic as G, TypeVar
K = TypeVar("K")
V = TypeVar("V")
class Record(G[K, V]):
    data: V
    def __init__(self, key: K, value: V) -> None:
        self.data = value
class Flip(Record[V, K], G[K, V]): pass
class Entry(Flip[int, str]):
    data = "bad"
item = Entry(0, "x")
reveal_type(item.data)
class Flag(Record[int, int]):
    data = True
flag = Flag(2, 1)
reveal_type(flag.data)
"""
        clean = program.replace('"bad"', '3').replace('Entry(0, "x")', 'Entry("x", 0)')
        for src, errors in ((program, 3), (clean, 0), (clean.replace("Flag(2, 1)", "Flag(2)"), 1)):
            expected = self.oracle(src, files["typing"])
            self.assertEqual(sum(": error:" in line for line in expected), errors)
            self.check(src, "".join(line + "\n" for line in expected))
        for src in (program + "item[0]\n", program + "unknown()\n",
                    program.replace("G[K, V]", "G[K, K]"),
                    program.replace("Flip[int, str]", "Flip[int]"),
                    program.replace("data = True", "data = None"),
                    program.replace("data: V", "data: int")):
            with self.subTest(src=src):
                self.check(src, unknown=True)
        for name, old, new in (("typing", "Generic = 0", "Generic = 1"),
                               ("typing", "Generic = 0", "Generic = TypeVar('Generic')"),
                               ("typing", "TypeVar = 0", ""),
                               ("builtins", "bool(int)", "bool(str)"),
                               ("_typeshed", "def keys", "def other")):
            with self.subTest(name=name, old=old, new=new):
                self.assertIn(old, files[name])
                self.write(f"tmp/{name}.pyi", files[name].replace(old, new))
                self.check(program, unknown=True)
                self.write(f"tmp/{name}.pyi", files[name])

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_guarded_scalar_copies(self):
        unit = Path(SOURCE, "test-data/unit")
        typing = (unit / "lib-stub/typing.pyi").read_text()
        builtin = (unit / "fixtures/isinstance.pyi").read_text()
        self.list_interfaces(typing, builtin)
        source = """from typing import Any, Union
def select(value: Union[str, int], enabled: bool) -> None:
    if enabled and isinstance(value, int):
        count = 0
        count = value
    else:
        text = ''
        text = value
    reveal_type(value)
"""
        dynamic = """from typing import Any
def copy(value: Any, text: str) -> None:
    if int():
        text = value
        reveal_type(text)
        if isinstance(value, int):
            text = value
        reveal_type(text)
    reveal_type(text)
"""
        for src in (source, source.replace("enabled and", "not enabled or"), dynamic):
            self.check(src, self.list_oracle(src))
        self.check(source.replace("value, int", "value, bytes"), unknown=True)
        for old, new in (("def isinstance", "def missing"), ("x: object, t:", "x: str, t:"),
                         ("bool(int)", "bool(str)")):
            self.list_interfaces(typing, builtin.replace(old, new))
            self.check(source, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_nominal_overload_implementations(self):
        unit = Path(SOURCE, "test-data/unit")
        typing = (unit / "lib-stub/typing.pyi").read_text()
        builtin = (unit / "fixtures/isinstance.pyi").read_text()
        self.list_interfaces(typing, builtin)
        first = """from typing import overload as variant, Any
class Red: pass
class Blue: pass
@variant
def flip(item: Red) -> Blue: ...
"""
        pair = first + "@variant\ndef flip(item: Blue) -> Red: ...\n"
        narrow = pair + "def flip(item: Red) -> Any:\n    pass\n"
        for program in (
            first, pair, narrow,
            narrow.replace("item: Red) -> Any", "item: object) -> Any"),
            pair + "def flip(item: Any) -> Blue: return Blue()\n",
            pair + "def flip(item: object) -> Any:\n    bad: int = 'x'\n",
            pair + "def flip(other: object) -> Any:\n    pass\n",
        ):
            with self.subTest(program=program):
                errors = self.oracle(program, typing, allow_empty_bodies=True)
                self.check(program, "".join(line + "\n" for line in errors))
        self.check(narrow + "unknown_call()\n", unknown=True)
        for old, new in (("bool(int)", "bool(str)"), ("-> 'int'", "-> 'str'"),
                         ("from typing", "from elsewhere"), ("Generic[T]", "Generic[int]"),
                         ("cast(Any, None)", "cast(int, None)")):
            self.assertIn(old, builtin)
            self.list_interfaces(typing, builtin.replace(old, new))
            self.check(narrow, unknown=True)
        for marker in ("overload = 0", "Type = 0", "cast = 0"):
            self.list_interfaces(typing.replace("\n" + marker + "\n", "\n"), builtin)
            self.check(narrow, unknown=True)

    def test_supplied_overloads(self):
        typing = """overload = 0
TypeVar = 0
Any = object()
Protocol = 0
Generic = 0
K = TypeVar('K')
Out = TypeVar('Out', covariant=True)
In = TypeVar('In', contravariant=True)
Result = TypeVar('Result', covariant=True)
class Iterable(Protocol[Out]):
    def __iter__(self) -> Iterator[Out]: ...
class Iterator(Iterable[Out], Protocol):
    def __next__(self) -> Out: ...
class Sequence(Iterable[Out]):
    def __len__(self) -> int: ...
    def __getitem__(self, n: Any) -> Out: ...
class Mapping(Iterable[K], Generic[K, Out]):
    def keys(self) -> Iterable[K]: ...
    def __getitem__(self, key: K) -> Out: ...
class Generator(Iterator[Out], Generic[Out, In, Result]):
    def __iter__(self) -> Generator[Out, In, Result]: ...
class Awaitable(Protocol[Result]):
    def __await__(self) -> Generator[Any, Any, Result]: ...
class Coroutine(Awaitable[Result], Generic[Out, In, Result]): ...
def final(meth: K) -> K: ...
def reveal_type(__obj: K) -> K: ...
"""
        builtins = """import _typeshed
from typing import Sequence, Iterator, Generic, TypeVar
class object:
    def __init__(self) -> None: ...
class type:
    def __init__(self, x: object) -> None: ...
class int:
    def __add__(self, other: int) -> int: ...
class bool(int): ...
class str: ...
class bytes: ...
class float: ...
class dict: ...
class ellipsis: ...
class function:
    __name__: str
Entry = TypeVar('Entry')
class list(Generic[Entry], Sequence[Entry]):
    def __getitem__(self, key: int) -> Entry: ...
    def __iter__(self) -> Iterator[Entry]: ...
    def __contains__(self, item: object) -> bool: ...
"""
        protocols = """from typing import Iterable, Protocol, TypeVar
Key = TypeVar("Key")
Value = TypeVar("Value", covariant=True)
class SupportsKeysAndGetItem(Protocol[Key, Value]):
    def keys(self) -> Iterable[Key]: ...
    def __getitem__(self, __key: Key) -> Value: ...
"""
        source = """from typing import overload as variant
@variant
def choose(x: str) -> int: ...
@variant
def choose(x: int) -> str: ...
def choose(x: object) -> object: return x
reveal_type(choose(True))
bad: str = choose("x")
"""
        expected = ('main:7: note: Revealed type is "builtins.str"\n'
                    'main:8: error: Incompatible types in assignment (expression has type '
                    '"int", variable has type "str")\n')
        self.write("stubs/typing.pyi", typing)
        self.write("stubs/builtins.pyi", builtins)
        self.check(source, unknown=True)
        self.write("stubs/_typeshed.pyi", protocols)
        self.check(source.split("reveal_type")[0] + "ok: int = choose('x')\n")
        self.check(source, expected)
        self.check(source.replace("from typing import overload as variant", "import typing as t")
                   .replace("@variant", "@t.overload"), expected)
        for path, change in (
            ("typing.pyi", typing.replace("overload = 0", "")),
            ("typing.pyi", typing.replace("overload = 0", "overload = 1")),
            ("typing.pyi", typing + "overload = 0"),
            ("typing.pyi", typing.replace("overload = 0", "") + "overload = TypeVar('overload')"),
            ("typing.py", typing),
            ("typing/__init__.pyi", typing),
            ("builtins/__init__.pyi", builtins),
            ("builtins.pyi", builtins.replace("bool(int)", "bool(str)")),
            ("_typeshed.pyi", protocols.replace("-> Value", "-> Key")),
        ):
            with self.subTest(path=path, change=change):
                self.write("tmp/" + path, change)
                self.check(source, unknown=True)
                (self.cwd / "tmp" / path).unlink()
        self.check(source.replace("@variant", "variant = 1\n@variant", 1), unknown=True)
        self.check(source + "unknown_call()\n", unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_scalar_member_absence_requires_closed_declarations(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        for name in ("typing", "builtins", "_typeshed"):
            self.write(f"stubs/{name}.pyi", (unit / f"{name}.pyi").read_text())
        program = "count = 3\ncount.label\nlabel\n"
        self.check(program, 'main:2: error: "int" has no attribute "label"\n'
                   'main:3: error: Name "label" is not defined\n')
        supplied = (unit / "builtins.pyi").read_text()
        self.write("tmp/builtins.pyi", supplied.replace("class int:", "class int:\n    label: str"))
        self.check(program, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_scalar_union_operands(self):
        unit = Path(SOURCE, "test-data/unit")
        for name in ("typing", "_typeshed", "mypy_extensions"):
            self.write(f"stubs/{name}.pyi", (unit / f"lib-stub/{name}.pyi").read_text())
        stub = (unit / "fixtures/dict.pyi").read_text()
        self.write("tmp/builtins.pyi", stub)
        for op in ("+", "-"):
            for source in (
                f"x = 1{op}2\n",
                f"from typing import Callable\ndef use(cb: Callable[[int], int]) -> None:\n    cb(1{op}2)\n",
                f"x = 1 {op} 2\nreveal_type(x)\n",
                f"x = 1 {op} 1.0\nreveal_type(x)\n",
            ):
                self.check(source, self.list_oracle(source))
        for arms in ("int, complex", "bool, complex", "str, complex", "int, str", "int, float, complex"):
            self.write("tmp/builtins.pyi", stub.replace("int, complex", arms))
            for op in ("+", "-"):
                for source in (
                    f"from typing import Callable\ndef use(cb: Callable[[int], int]) -> None:\n    cb(1{op}2)\n",
                    f"x = 1 {op} 's'\nreveal_type(x)\n",
                    f"reveal_type(1 {op} 's')\n",
                ):
                    self.check(source, self.list_oracle(source))
        product = stub.replace("__sub__", "__mul__")
        self.write("tmp/builtins.pyi", product.replace("Union[int, complex]", "int"))
        source = "reveal_type(1 * None)\n"
        self.check(source, self.list_oracle(source))
        self.write("tmp/builtins.pyi", product)
        for source in (
            "reveal_type((1 * None) + 1)\n",
            "def f(a: int) -> None:\n    reveal_type(a * None)\n",
            "x = 1 * None\nx = 'a'\nreveal_type(x)\n",
            "def f() -> str:\n    return 1 * None\n",
            "x = 1 * 's'\nreveal_type(x)\n",
        ):
            self.check(source, self.list_oracle(source))
        self.write("tmp/builtins.pyi", stub.replace("int, complex", "str, bool"))
        source = "reveal_type((1 + 2) + 1)\n"
        self.check(source, self.list_oracle(source))
        overlap = product.replace("int, complex", "str, bool").replace(
            "class str: pass", "class str:\n    def __rmul__(self, x: int) -> str: pass")
        self.write("tmp/builtins.pyi", overlap)
        self.check("x = 1 * None\n", unknown=True)
        minimal = (unit / "lib-stub/builtins.pyi").read_text()
        self.write("tmp/builtins.pyi", minimal.replace("__add__", "__mul__"))
        for expr in ("(1 * None) + 1", "((1 * None)) - 2", "(1 * 2) + 1"):
            source = f"reveal_type({expr})\n"
            self.check(source, self.list_oracle(source))
        self.write("tmp/builtins.pyi", minimal.replace("__add__", "__sub__"))
        for left in ("1", "True"):
            source = f"reveal_type(({left} - 's') - 1)\n"
            self.check(source, self.list_oracle(source))
        changed = minimal.replace("class int:", "class int:\n    def __mul__(self, other: int) -> str: pass")
        self.write("tmp/builtins.pyi", changed)
        for source in ("x = 1 * None\n", "x = 1 * None\nreveal_type(x)\n", "reveal_type(1 * None)\n"):
            self.check(source, self.list_oracle(source))
        own = minimal.replace("class bool(int): pass",
                              "class bool(int):\n    def __sub__(self, other: bool) -> bool: pass")
        self.write("tmp/builtins.pyi", own)
        for source in ("x = True - 's'\nreveal_type(x)\n", "x = True - True\nreveal_type(x)\n"):
            self.check(source, self.list_oracle(source))
        for invalid in (
            stub.replace("Union[int, complex]", "Union[int, T]"),
            stub.replace("Optional, Union,", "Optional,"),
            stub + "\nUnion = int\n",
            stub.replace("class complex: pass", ""),
        ):
            self.write("tmp/builtins.pyi", invalid)
            self.check("x = 1 + 2\n", unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_scalar_arithmetic_providers(self):
        unit = Path(SOURCE, "test-data/unit")
        for name in ("typing", "_typeshed", "builtins"):
            self.write(f"stubs/{name}.pyi", (unit / f"lib-stub/{name}.pyi").read_text())
        simple = (unit / "lib-stub/builtins.pyi").read_text()
        for provider in ("minimal", "tuple", "paramspec", "primitives"):
            stub = simple if provider == "minimal" else (unit / f"fixtures/{provider}.pyi").read_text()
            self.write("tmp/builtins.pyi", stub)
            for source in (
                "x = 1 * 'x'\nreveal_type(x)\n",
                "def f(n: int) -> int: return n\nf('') - f('')\n",
                "x = None * None\n", "abs(1)\ndef abs(x: int) -> int: return x\n",
                "x = 1 * 2\nreveal_type(x)\n", "x = 1 - 2\nx = 'a'\n",
                "x = 1.0 + 2.0\ny: str = x\n", "x = 'a' + 'b'\ny: int = x\n",
                "def f() -> None:\n    x = 1 * 2\n    reveal_type(x)\n",
                "1 + 2\n", "x = 1 - 2\n", "x = 1 * 2\n", "x = 'a' + 'b'\n",
                "x = 1.0 + 2.0\n", "abs(1)\n", "x: str = abs(1)\n",
                "def f() -> int: return 1 - 2\n",
                "def f(x: int) -> None: pass\nf(1 * 2)\n",
                "def abs(x: int) -> int: return x\nabs(1)\n",
                "x: int = ''\nabs(1)\n", "abs(1)\nx: int = ''\n",
            ):
                with self.subTest(provider=provider, source=source):
                    self.check(source, self.list_oracle(source))
        self.write("tmp/builtins.pyi", (unit / "fixtures/tuple.pyi").read_text())
        for expr in ("-1 - 1", "-1 + 1", "1 - -1", "-1 * 1", "+1 + 2"):
            source = f"x = {expr}\nreveal_type(x)\ny: str = x\n"
            self.check(source, self.list_oracle(source))
        for stub, source in (
            (simple, "abs(1, 2)\ndef abs(x: int) -> int: return x\n"),
            (simple, "abs(1, 2)\ndef abs(x: str) -> str: return x\n"),
            (simple + "def abs(x: str) -> str: ...\n", "abs(1, 2)\n"),
            (simple + "def abs(x: int) -> int: ...\n", "abs(x=1)\ndef abs(x: str) -> str: return x\n"),
            (simple + "def abs(x: str) -> str: ...\n", "reveal_type(abs(1))\ndef abs(x: int) -> int: return x\n"),
            (simple.replace("class bool(int): pass", "class bool(int):\n    def __radd__(self, x: str) -> bool: ..."),
             "x = 1 + True\nreveal_type(x)\n"),
            ((unit / "fixtures/tuple.pyi").read_text(), "x = 1 - 2\nx = x + 1\nreveal_type(x)\n"),
            ((unit / "fixtures/primitives.pyi").read_text(), "x = None * 1\n"),
            ((unit / "fixtures/float.pyi").read_text(), "x = 2 * 'a'\ny = 1 * 2.0\n"),
            ((unit / "fixtures/ops.pyi").read_text(), "x = 1 - 2\ny = 1 + 2.0\n"),
            (simple + "def abs(x: int) -> str: ...\n", "reveal_type(abs(1))\n"),
            (simple.replace("class bool(int): pass", "class bool(int):\n    def __radd__(self, x: int) -> bool: ..."),
             "reveal_type(1 + True)\nx = 1 + True\nreveal_type(x)\n"),
        ):
            self.write("tmp/builtins.pyi", stub)
            self.check(source, self.list_oracle(source))
        for stub, source in (
            (simple.replace("other: int", "other: str"), "1 + 2"),
            (simple.replace("-> int:", "-> str:"), "1 + 2"),
            (simple + "def abs(x: int, y: int) -> str: ...\n", "abs(1)"),
            (simple + "abs: int\n", "abs(1)\ndef abs(x: int) -> int: return x"),
            (simple.replace("class int:", "class int:\n    def __mul__(self, x: int) -> str: ..."), "x = 1 * 2"),
        ):
            self.write("tmp/builtins.pyi", stub)
            self.check("bad: str = 1\n" + source + "\n", unknown=True)

    def test_markers_do_not_prove_operations(self):
        self.check("from typing import Tuple\nx: Tuple[int, str]", unknown=True)
        for name in ("TypeVar", "overload", "TypedDict", "Mapping", "Generator"):
            self.write("stubs/typing.pyi", API if name == "TypeVar" else API + f"{name} = 0")
            self.check(f"from typing import {name}", unknown=True)

    def test_no_class_substitution(self):
        for name in ("Generator", "Mapping", "IO"):
            self.write("stubs/typing.pyi", API + f"class {name}: pass")
            self.check(f"from typing import {name}", unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_reveal_ignore_span(self):
        unit = Path(SOURCE, "test-data/unit")
        (self.cwd / "stubs/typing.pyi").unlink()
        self.write("tmp/builtins.pyi", (unit / "lib-stub/builtins.pyi").read_text())
        typing = (unit / "lib-stub/typing.pyi").read_text()
        src = """def identity(x: int) -> int: return x
reveal_type(identity(
    1  # type: ignore
))
reveal_type(
    1
)  # type: ignore
reveal_type(identity('bad'))  # type: ignore[misc]
reveal_type(identity('bad'))  # type: ignore[arg-type]
"""
        expected = self.oracle(src, typing)
        self.assertTrue(expected)
        self.check(src, "".join(line + "\n" for line in expected))

    def test_repeated_literal_reveal(self):
        self.check("from typing import Literal\nx: Literal[2, 2]\nreveal_type(x)",
                   'main:3: note: Revealed type is "Literal[2] | Literal[2]"\n')

    def test_verbose_typed_dict_reveal(self):
        (self.cwd / "stubs/typing.pyi").unlink()
        self.check("""from typing import TypedDict
class Row(TypedDict, total=False):
    n: int
reveal_type(Row())
""", """main:4: note: Revealed type is "TypedDict('__main__.Row', {'n'?: builtins.int})"
""")

    def oracle(self, program, changed, *, allow_empty_bodies=False):
        if sys.path[0] != SOURCE:
            sys.path.insert(0, SOURCE)
            self.addCleanup(sys.path.pop, 0)
        from mypy.build import BuildSource, build
        from mypy.options import Options

        self.write("tmp/typing.pyi", changed)
        opts = Options()
        opts.allow_empty_bodies = allow_empty_bodies
        opts.incremental = False
        opts.cache_dir = os.devnull
        opts.use_builtins_fixtures = True
        opts.reveal_verbose_types = True
        opts.hide_error_codes = True
        opts.python_version = (3, 9)
        return build(sources=[BuildSource("main", "__main__", program)], options=opts,
                     alt_lib_path=str(self.cwd / "tmp")).errors

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_final_provider_does_not_prove_unrelated_operations(self):
        lib = Path(SOURCE, "test-data/unit/lib-stub")
        for name in ("builtins", "typing", "_typeshed"):
            self.write(f"stubs/{name}.pyi", (lib / f"{name}.pyi").read_text())
        program = """from typing import final
class Parent:
    @final
    def run(self) -> None: ...
class Child(Parent):
    def run(self) -> None: ...
"""
        self.check(program, 'main:6: error: Cannot override final attribute "run" '
                            '(previously declared in base class "Parent")\n')
        for suffix in ("x = abs(1)", "x = 2 * 3", "x = 1 + 2",
                       "def g(x: int = -1) -> None: pass", "def g(x: float = +1.0) -> None: pass"):
            with self.subTest(suffix=suffix):
                self.check(program + suffix, unknown=True)
        self.write("tmp/other.py", "def value() -> int: return abs(1)\n")
        self.check("from other import value\n" + program, unknown=True)
        typing = (lib / "typing.pyi").read_text()
        self.write("stubs/typing.pyi", typing.replace("def final(meth: T) -> T", "def final(meth: T) -> int"))
        self.check(program, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_abstract_providers(self):
        lib = Path(SOURCE, "test-data/unit/lib-stub")
        for name in ("abc", "builtins", "typing", "_typeshed"):
            self.write(f"stubs/{name}.pyi", (lib / f"{name}.pyi").read_text())
        program = """from typing import final
from abc import ABC, abstractmethod
class Base(ABC):
    @abstractmethod
    def run(self) -> None: ...
@final
class Pending(Base): pass
class Ready(Base):
    def run(self) -> None: pass
Pending()
Ready()
"""
        self.check(program, 'main:7: error: Final class __main__.Pending has abstract attributes "run"\n'
                            'main:10: error: Cannot instantiate abstract class "Pending" with abstract attribute "run"\n')
        for name, old, new in (
            ("abc", "abstractmethod = object()", "abstractmethod = 0"),
            ("abc", "abstractmethod = object()", "abstractmethod = TypeVar('abstractmethod')"),
            ("abc", "ABCMeta(type)", "ABCMeta(object)"),
            ("abc", "bound=Type[Any]", "bound=int"),
            ("abc", "from typing", "from elsewhere"),
            ("typing", "Type = 0", "Type = 1"),
            ("typing", "def final(meth: T) -> T", "def final(meth: T) -> int"),
            ("builtins", "class type:", "class other:"),
        ):
            with self.subTest(name=name, old=old):
                original = (lib / f"{name}.pyi").read_text()
                self.assertIn(old, original)
                self.write(f"stubs/{name}.pyi", original.replace(old, new))
                self.check(program, unknown=True)
                self.write(f"stubs/{name}.pyi", original)
        (self.cwd / "stubs/abc.pyi").unlink()
        self.check(program, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_sequence_annotation_contracts(self):
        unit = Path(SOURCE, "test-data/unit")
        providers = {
            "typing": (unit / "lib-stub/typing.pyi").read_text(),
            "_typeshed": (unit / "lib-stub/_typeshed.pyi").read_text(),
            "builtins": (unit / "fixtures/tuple.pyi").read_text(),
        }
        (self.cwd / "stubs/typing.pyi").unlink()
        for name, source in providers.items():
            self.write(f"tmp/{name}.pyi", source)
        src = """from typing import Generic, TypeVar, Literal as L, Union as U
T = TypeVar('T')
class Parent(Generic[T]):
    value: T
class Child(Parent[T]): pass
class A: pass
class B(A): pass
item: Child[B]
a: A
item.value = a
tag: L[1, 2]
def echo(v: T) -> T: return v
good: U[int, L['yes']] = echo('yes')
bad: U[int, L['yes']] = echo('no')
"""
        clean = src.replace("a: A", "a: B").replace("echo('no')", "echo('yes')")
        self.assertEqual(self.oracle(clean, providers["typing"]), [])
        self.check(clean)
        for arms in ("True, False", "False, True", "1, 1", "None, 1", "1, None"):
            for assignment in ("echo('a')", "True", "1\nx = 2"):
                with self.subTest(arms=arms, assignment=assignment):
                    case = clean + f"x: L[{arms}]\nx = {assignment}\nreveal_type(x)\n"
                    expected = self.oracle(case, providers["typing"])
                    self.check(case, "".join(line + "\n" for line in expected))
        output = "".join(line + "\n" for line in self.oracle(src, providers["typing"]))
        self.assertIn('variable has type "B"', output)
        self.assertIn('Argument 1 to "echo"', output)
        self.check(src, output)
        for tail in ("item[0]", "other: Child[A, B]", "other: Child[Missing]",
                     "x: L[None, None]", "x: L[1, 2, 1]\nx = echo('a')",
                     "x: L[True, False, 1]\nx = echo('a')",
                     "other: Child[B] = Child[B]()", "x: U[int, str] = A()",
                     "x: U[int, str] = echo('a')[0]", "x: U[int, str] = echo",
                     "x: U[int, str] = echo('a', 'b')",
                     "other: Child[A]\nother.value = B()\nreveal_type(other.value)"):
            with self.subTest(tail=tail):
                self.check(src + tail + "\n", unknown=True)
        for name, old, new in (
            ("typing", "Literal = 0", "Literal = 1"),
            ("typing", "Generic = 0", "Generic = 1"),
            ("typing", "Union = 0", ""),
            ("typing", "Self = 0", ""),
            ("_typeshed", "SupportsKeysAndGetItem", "Other"),
            ("builtins", "bool(int)", "bool(str)"),
            ("builtins", "tuple(Sequence[_Tco]", "tuple(Sequence[_T]"),
        ):
            with self.subTest(name=name, old=old):
                self.assertIn(old, providers[name])
                self.write(f"tmp/{name}.pyi", providers[name].replace(old, new))
                self.check(src, unknown=True)
                self.write(f"tmp/{name}.pyi", providers[name])

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_newtype_provider(self):
        lib = Path(SOURCE, "test-data/unit/lib-stub")
        typing = (lib / "typing.pyi").read_text()
        builtins = (lib / "builtins.pyi").read_text()
        protocols = (lib / "_typeshed.pyi").read_text()
        (self.cwd / "stubs/typing.pyi").unlink()
        self.write("tmp/builtins.pyi", builtins)
        self.write("tmp/_typeshed.pyi", protocols)
        src = """import typing as t
Token = t.NewType("Token", str)
Secret = t.NewType("Secret", Token)
def unwrap(x: Token) -> str: return x
unwrap(Secret(Token("ok")))
Secret("bad")
reveal_type(Token("ok"))
"""
        output = "".join(line + "\n" for line in self.oracle(src, typing))
        self.assertIn('expected "Token"', output)
        self.assertIn('Revealed type is "__main__.Token"', output)
        self.check(src, output)
        for name, original, old, new in (
            ("typing", typing, "NewType = 0", ""),
            ("typing", typing, "NewType = 0", "NewType = 1"),
            ("typing", typing, "NewType = 0", "NewType = 0\nNewType = 0"),
            ("typing", typing, "NewType = 0", "class NewType: pass"),
            ("builtins", builtins, "class str: pass", "class str(int): pass"),
            ("_typeshed", protocols, "SupportsKeysAndGetItem", "Other"),
        ):
            with self.subTest(name=name, new=new):
                self.assertIn(old, original)
                self.write(f"tmp/{name}.pyi", original.replace(old, new))
                self.check(src, unknown=True)
                self.write(f"tmp/{name}.pyi", original)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout")
    def test_decorated_overrides(self):
        unit = Path(SOURCE, "test-data/unit")
        builtins = (unit / "fixtures/classmethod.pyi").read_text()
        typing = (unit / "lib-stub/typing.pyi").read_text()
        (self.cwd / "stubs/typing.pyi").unlink()
        self.write("tmp/builtins.pyi", builtins)

        def expected(src):
            return "".join(line + "\n" for line in self.oracle(src, typing, allow_empty_bodies=True))

        methods = {"classmethod": "cls, ", "staticmethod": ""}
        for base, first in methods.items():
            for child, second in methods.items():
                src = (f"class Parent:\n    @{base}\n    def parse({first}n: int) -> int: pass\n"
                       f"class Child(Parent):\n    @{child}\n    def parse({second}n: int) -> int: pass\n")
                self.assertEqual(expected(src), "")
                self.check(src)
                base_src, child_src = src.split("class Child")
                bad = base_src + "class Child" + child_src.replace("n: int", "n: str")
                output = expected(bad)
                self.assertIn('Argument 1 of "parse"', output)
                self.check(bad, output)
                for receiver in ("Child", "Child()"):
                    call = f"{receiver}.parse(1)\n"
                    self.assertEqual(expected(src + call), "")
                    self.assertIn("Argument 1", expected(src + call.replace("1", "'a'")))
                    self.check(src + call, unknown=True)
                    self.check(bad + call, unknown=True)
                self.write("tmp/builtins.pyi", builtins.replace(f"class {child}: pass", ""))
                self.assertIn(f'Name "{child}" is not defined', expected(src))
                self.check(bad, unknown=True)
                self.write("tmp/builtins.pyi", builtins)
        for change in ("staticmethod = 0", "class staticmethod(int): pass",
                       "class staticmethod: pass\nclass staticmethod: pass"):
            self.write("tmp/builtins.pyi", builtins.replace("class staticmethod: pass", change))
            self.check(bad, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_generator_producer(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        typing = (unit / "typing.pyi").read_text()
        for name in ("builtins", "_typeshed"):
            self.write(f"stubs/{name}.pyi", (unit / f"{name}.pyi").read_text())
        header = "from typing import Generator\ndef produce(x: int) -> Generator[int, None, str]:\n"
        clean = header + "    yield x\n    return 'done'\n"
        bad = header + "    yield 'wrong'\n    return x\n"
        for program in (clean, bad, header + "    yield x\n", header + "    yield x\n    return\n",
                        header.replace("int, None, str", "None, None, None") + "    yield\n    return x\n"):
            with self.subTest(program=program):
                expected = self.oracle(program, typing)
                self.assertEqual(bool(expected), program != clean)
                self.check(program, "".join(line + "\n" for line in expected))
        self.check(bad.replace("return x", "yield from produce(x)"), unknown=True)
        self.check(bad.replace("yield 'wrong'", "x = yield 1"), unknown=True)
        for old, new in (("contravariant=True", "covariant=True"),
                         ("Generator(Iterator[T_co]", "Generator(Iterator[R_co]"),
                         ("-> Generator[T_co, S_contra, R_co]", "-> Generator[R_co, S_contra, T_co]")):
            self.assertIn(old, typing)
            self.write("tmp/typing.pyi", typing.replace(old, new))
            self.check(bad, unknown=True)
        self.write("tmp/typing.pyi", typing)
        self.write("tmp/builtins.pyi", (unit / "builtins.pyi").read_text().replace("bool(int)", "bool(str)"))
        self.check(clean, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_implicit_generator_providers(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        typing = (unit / "typing.pyi").read_text()
        dynamic = "from typing import Any\ndef source() -> Any: yield\ndef other() -> Any: yield from source()\n"
        invalid = "def f() -> int:\n    yield 1\n    yield missing\n"
        completion = "def f() -> object:\n    yield 1\n    return 2\n"
        for program in (dynamic, invalid, completion):
            self.check(program, unknown=True)  # markers alone
        for name in ("builtins", "_typeshed"):
            self.write(f"stubs/{name}.pyi", (unit / f"{name}.pyi").read_text())
        for program in (dynamic, invalid, completion):
            expected = self.oracle(program, typing)
            self.check(program, "".join(line + "\n" for line in expected))
        self.check(dynamic.replace("yield from source()", "yield from 1"), unknown=True)
        for old, new in (("contravariant=True", "covariant=True"),
                         ("Generator(Iterator[T_co]", "Generator(Iterator[R_co]"),
                         ("Any = object()", "Any = 0"),
                         ("class Generator(", "class Different(")):
            self.assertIn(old, typing)
            self.write("tmp/typing.pyi", typing.replace(old, new))
            for program in (dynamic, invalid, completion):
                self.check(program, unknown=True)
        self.write("tmp/typing.pyi", typing)
        (self.cwd / "stubs/_typeshed.pyi").unlink()
        self.write("stubs/abc.pyi", (unit / "abc.pyi").read_text())
        builtins = (unit.parent / "fixtures/for.pyi").read_text()
        self.write("tmp/builtins.pyi", builtins)
        self.check(completion, "main:3: error: No return value expected\n")
        self.write("tmp/builtins.pyi", builtins.replace("class int:", "class int(str):"))
        self.check(invalid, unknown=True)

    def test_source_class_var(self):
        (self.cwd / "stubs/typing.pyi").unlink()
        program = """from typing import ClassVar as Shared
class Inventory:
    count: Shared[int]
reveal_type(Inventory.count)
"""
        self.check(program, 'main:4: note: Revealed type is "builtins.int"\n')
        self.check(program + "item = Inventory()\nitem.count = 1",
                   'main:4: note: Revealed type is "builtins.int"\n'
                   'main:6: error: Cannot assign to class variable "count" via instance\n')
        self.check(program + "bad: str = 1\nint(1)", unknown=True)
        self.check(program.replace("Shared[int]", "Shared"), unknown=True)
        self.check(program.replace("count:", "Shared: int\n    count:"), unknown=True)
        self.write("tmp/typing.pyi", "ClassVar = 0")
        self.check(program, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_read_only_sequence_consumers(self):
        unit = Path(SOURCE, "test-data/unit")
        typing = (unit / "lib-stub/typing.pyi").read_text()
        builtin = (unit / "fixtures/tuple.pyi").read_text()
        protocol = (unit / "lib-stub/_typeshed.pyi").read_text()
        self.write("stubs/_typeshed.pyi", protocol)
        self.list_interfaces(typing, builtin)
        header = "from typing import Iterable, Sequence\n"
        consume = "def take(xs: Iterable[int]) -> None: pass\n"
        for body in (
            consume + "s: Sequence[bool]\ntake(s)\ntake([1])\ntake((True, 2))\n",
            consume + "take([1, 'bad'])\ntake((1, 'bad'))\ntake(1)\n",
            consume + "s: Sequence[str]\ntake(s)\nit: Iterable[str]\ntake(it)\n",
            "def read(xs: Sequence[int]) -> int:\n    return xs[0]\nit: Iterable[int]\nread(it)\n",
            "def read(xs: Sequence[int]) -> str:\n    return xs[0]\n",
            "def visit(xs: Iterable[str]) -> None:\n    for x in xs:\n        reveal_type(x)\n",
            "def collect(*xs: int) -> None: pass\nxs: Sequence[str]\ncollect(*xs)\n",
            "s: Sequence[str]\ns = tuple()\nreveal_type(s)\n",
            "from typing import Tuple\na: Iterable[int] = ()\nb: Tuple[int, int] = (1, 2)\na = b\nreveal_type(a)\n",
            "from typing import TypeVar\nT = TypeVar('T')\n"
            "def first(xs: Sequence[T]) -> T:\n    return xs[0]\n"
            "items: Sequence[int]\nreveal_type(first(items))\nreveal_type(first(['a']))\n",
            "from typing import TypeVar\nT = TypeVar('T')\n"
            "def pick(xs: Iterable[T]) -> T:\n    for x in xs:\n        return x\n"
            "items: Iterable[str]\nreveal_type(pick(items))\n",
        ):
            with self.subTest(body=body):
                self.check(header + body, self.list_oracle(header + body))
        program = header + consume + "s: Sequence[str]\ntake(s)\n"
        for tail in ("s.append('x')", "i: Iterable[int]\nreveal_type(i[0])",
                     "xs: list[int] = [1]\nxs.append(2)", "for x in 'abc':\n    reveal_type(x)",
                     "reveal_type(s[0] + 1)", "raise Exception()"):
            self.check(program + tail + "\n", unknown=True)
        for path, source, old, new in (
            ("tmp/typing.pyi", typing, "T_co', covariant=True", "T_co', covariant=False"),
            ("tmp/typing.pyi", typing, "-> Iterator[T_co]", "-> Iterator[int]"),
            ("tmp/typing.pyi", typing, "__next__(self) -> T_co", "__next__(self) -> str"),
            ("tmp/typing.pyi", typing, "Sequence(Iterable[T_co])", "Sequence(Generic[T_co])"),
            ("tmp/typing.pyi", typing, "n: Any) -> T_co", "n: Any) -> int"),
            ("tmp/typing.pyi", typing, "__len__(self) -> int", "__len__(self) -> str"),
            ("tmp/builtins.pyi", builtin, "Sequence[_Tco]", "Sequence[int]"),
            ("tmp/builtins.pyi", builtin, "Iterator[_T]", "Iterator[int]"),
            ("stubs/_typeshed.pyi", protocol, "SupportsKeysAndGetItem", "Other"),
        ):
            with self.subTest(path=path, old=old):
                self.assertIn(old, source)
                self.write(path, source.replace(old, new))
                self.check(program, unknown=True)
                self.write(path, source)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_named_tuple_contract(self):
        unit = Path(SOURCE, "test-data/unit")
        typing = (unit / "lib-stub/typing.pyi").read_text()
        builtin = (unit / "fixtures/tuple.pyi").read_text()
        protocol = (unit / "lib-stub/_typeshed.pyi").read_text()
        self.write("stubs/_typeshed.pyi", protocol)
        self.list_interfaces(typing, builtin)
        header = """from typing import NamedTuple
class Ticket(NamedTuple):
    code: int
    label: str
    valid: bool
"""
        for body in (
            "t = Ticket(1, valid=True, label='ok')\na, b, c = t\nx: bool = c\n",
            "Ticket('bad')\nTicket(1, 'ok', code=3)\nTicket(valid=True, bogus=1)\n",
            "t: Ticket\na: str\nb: int\na, b, c = t\na, b = t\nt.unknown\n",
            "class Unit(NamedTuple):\n    n: int\nx, y = Unit(1)\n",
            "class Empty(NamedTuple):\n    ...\nx, y = Empty()\n",
        ):
            with self.subTest(body=body):
                self.check(header + body, self.list_oracle(header + body))
        for invalid in ("    _private: int", "    code: bool", "    default: int = 1",
                        "    def run(self) -> None: pass", "    nested: Ticket"):
            self.check(header + invalid + "\n", unknown=True)
        factory = """from typing import Tuple, NamedTuple
Ticket = NamedTuple('Ticket', [('code', int), ('label', str), ('valid', bool)])
"""
        for program in (
            factory + "t = Ticket(1, valid=True, label='ok')\na, b, c = t\nx: bool = c\n",
            factory + "Ticket('bad')\nt: Ticket\nx: int = t.label\na, b = t\n",
            factory + "Unit = NamedTuple('Unit', [])\nUnit()\nUnit(1)\n",
            header.replace("import NamedTuple", "import NamedTuple, Tuple") + "Ticket(1)\n",
        ):
            with self.subTest(program=program):
                self.check(program, self.list_oracle(program))
        for invalid in (
            factory.replace("'Ticket'", "'Other'"),
            factory.replace("Tuple, ", "Tuple, Tuple, "),
            factory.replace("Tuple, ", "Tuple as T, "),
            factory.replace("Ticket", "int"),
            factory.replace("Ticket", "Optional") + "x: int = Optional(1, 'x', True)\n",
            factory + "Ticket('bad')\nTuple = Ticket(1, 'ok', True)\n",
        ):
            self.check(invalid, unknown=True)
        for path, source, old, new in (
            ("tmp/typing.pyi", typing, "NamedTuple = 0", "NamedTuple = TypeVar('NamedTuple')"),
            ("tmp/typing.pyi", typing, "NamedTuple = 0", "NamedTuple = 0\nNamedTuple = 0"),
            ("tmp/typing.pyi", typing, "\nTuple = 0", "\nTuple = TypeVar('Tuple')"),
            ("tmp/typing.pyi", typing, "NamedTuple = 0", "Other = 0"),
            ("tmp/typing.pyi", typing, "NamedTuple = 0", "NamedTuple = object()"),
            ("tmp/builtins.pyi", builtin, "Iterator[_Tco]", "Iterator[int]"),
            ("stubs/_typeshed.pyi", protocol, "-> _VT_co", "-> _KT"),
        ):
            with self.subTest(path=path, new=new):
                self.assertIn(old, source)
                self.write(path, source.replace(old, new))
                self.check(header + "Ticket('bad')\n", unknown=True)
                self.check(factory + "Ticket('bad')\n", unknown=True)
                self.write(path, source)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_literal_slot_layouts(self):
        unit = Path(SOURCE, "test-data/unit")
        typing = (unit / "lib-stub/typing.pyi").read_text()
        builtin = (unit / "fixtures/tuple.pyi").read_text()
        protocol = (unit / "lib-stub/_typeshed.pyi").read_text()
        self.write("stubs/_typeshed.pyi", protocol)
        self.list_interfaces(typing, builtin)
        source = """class Record:
    __slots__ = "code"
class Parcel(Record):
    __slots__ = ("size", "reserve")
    def __init__(this, count: int) -> None:
        this.code = count
        this.size = 2
        this.weight = 3
p = Parcel(7)
p.size = 4
p.weight = 1
p.reserve = 6
"""
        for program in (source, source.replace('"size"', '"__dict__"'),
                        source.replace('    __slots__ = "code"', "    pass"),
                        source.replace('("size", "reserve")', "()")):
            with self.subTest(program=program):
                self.check(program, self.list_oracle(program))
        for old, new in (("Sequence[_Tco]", "Sequence[int]"),
                         ("covariant=True", "covariant=False"),
                         ("Iterator[_Tco]", "Iterator[int]"),
                         ("class str:", "class Text:")):
            self.assertIn(old, builtin)
            self.list_interfaces(typing, builtin.replace(old, new))
            self.check(source, unknown=True)
        self.list_interfaces(typing.replace("class Iterable", "class Other"), builtin)
        self.check(source, unknown=True)
        self.list_interfaces(typing, builtin)
        self.write("tmp/_typeshed.pyi", "class SupportsKeysAndGetItem: pass\n")
        self.check(source, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_percent_providers(self):
        unit = Path(SOURCE, "test-data/unit")
        typing = (unit / "fixtures/typing-medium.pyi").read_text()
        primitives = (unit / "fixtures/primitives.pyi").read_text()
        tuples = (unit / "fixtures/tuple.pyi").read_text()
        self.write("stubs/_typeshed.pyi", (unit / "lib-stub/_typeshed.pyi").read_text())
        program = "n = 3, 2\n'%*.*f' % (*n, 7)\n'%(id)u' % {'id': 9}\n"
        for builtin in (primitives, tuples):
            with self.subTest(builtin=builtin[:35]):
                self.list_interfaces(typing, builtin)
                self.check(program)
                self.list_interfaces(typing.replace("def __float__", "def __str__"), builtin)
                self.check(program, unknown=True)
                self.list_interfaces(typing.replace("class SupportsInt(Protocol)", "class SupportsInt"), builtin)
                self.check(program, unknown=True)
                self.list_interfaces(typing, builtin.replace("class int:", "class integer:"))
                self.check(program, unknown=True)
                self.list_interfaces(typing, builtin.replace("class tuple(", "class pair("))
                self.check(program, unknown=True)
        self.list_interfaces((unit / "lib-stub/typing.pyi").read_text(), tuples)
        self.check("b'%s' % (b'abc',)\n")
        self.check(program, unknown=True)
        self.write("tmp/_typeshed.pyi", "class SupportsKeysAndGetItem: pass\n")
        self.check("b'%s' % (b'abc',)\n", unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_supplied_class_var(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        files = {name: (unit / f"{name}.pyi").read_text()
                 for name in ("typing", "builtins", "_typeshed")}
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        program = """from typing import ClassVar as Shared
class Settings:
    title: Shared[str]
reveal_type(Settings.title)
bad: int = Settings.title
"""
        expected = self.oracle(program, files["typing"])
        self.assertEqual(len(expected), 2)
        self.check(program, "".join(line + "\n" for line in expected))
        fields = """from typing import ClassVar as Shared
class State: pass
class Record:
    state = State()  # type: Shared[State]
    limit: Shared[int] = 6
class Derived(Record): pass
def make() -> Record:
    return Record()
"""
        for tail in (
            "Derived.limit = 3\nreveal_type(Record().limit)\nreveal_type(Derived.state)",
            "Record.limit = True\ny: bool = Record.limit",
            "Record.limit = True\nreveal_type(Record.limit)\nreveal_type(Record().limit)\n"
            "reveal_type(Derived.limit)\ndef read() -> None:\n    reveal_type(Record.limit)\n"
            "Record.limit = 2\nreveal_type(Record.limit)",
            "class Next(State): pass\nDerived.state = Next()\n"
            "reveal_type(Record.state)\nreveal_type(Derived.state)\nreveal_type(Derived().state)",
            "Record.limit = 'bad'\nDerived().limit = 'bad'\nmake().state = State()",
            "class Other:\n    label = 0  # type: Shared[str]\n    weight: Shared[int] = 'bad'",
            "class Owner:\n    rate: Shared[int]\n    def __init__(self) -> None:\n        self.rate = 5",
        ):
            with self.subTest(tail=tail):
                sample = fields + tail
                lines = self.oracle(sample, files["typing"])
                self.check(sample, "".join(line + "\n" for line in lines))
        for tail in (
            "Record.unknown = 4",
            "class Other:\n    count = 3  # type: Shared[int, str]",
            "class Other:\n    Shared: int\n    value = 1  # type: Shared[int]",
            "class Other:\n    State: int\n    value = State()  # type: Shared[State]",
            "class Other:\n    value = make()  # type: Shared[Record]",
            "class Other:\n    count: Shared[int] = 1  # type: Shared[int]",
        ):
            with self.subTest(tail=tail):
                self.check(fields + "Record().limit = 9\n" + tail, unknown=True)
        self.write("stubs/typing.pyi", files["typing"])
        for name, old, new in (
            ("typing", "ClassVar = 0", ""),
            ("typing", "ClassVar = 0", "ClassVar = 1"),
            ("typing", "ClassVar = 0", "ClassVar = TypeVar('ClassVar')"),
            ("typing", "ClassVar = 0", "ClassVar = 0\nClassVar = 0"),
            ("builtins", "class bool(int)", "class bool(str)"),
            ("_typeshed", "-> _VT_co", "-> _KT"),
        ):
            with self.subTest(name=name, new=new):
                self.assertIn(old, files[name])
                self.write(f"tmp/{name}.pyi", files[name].replace(old, new))
                self.check(fields + "Record.limit = 3", unknown=True)
                self.check(program, unknown=True)
                self.write(f"tmp/{name}.pyi", files[name])

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_source_variadic_class(self):
        unit = Path(SOURCE, "test-data/unit")
        files = {name: (unit / f"lib-stub/{name}.pyi").read_text()
                 for name in ("typing", "_typeshed")}
        files["builtins"] = (unit / "fixtures/tuple.pyi").read_text()
        (self.cwd / "stubs/typing.pyi").unlink()
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        prefix = """from typing import Generic, TypeVarTuple, Unpack
P = TypeVarTuple("P")
class Channel(Generic[Unpack[P]]):
    def __init__(self, *items: Unpack[P]) -> None: ...
    def send(self, *data: Unpack[P]) -> None: ...
"""
        for body in (
            "a = Channel(1, 'text', False)\nb = Channel()\nreveal_type(a)\n"
            "reveal_type(b.send)\na.send(1)\nb.send(1)\na.send(True, 't', 1)\n",
            "stream: Channel[Unpack[tuple[str, ...]]]\nreveal_type(stream.send)\n"
            "stream.send('a', 'b')\nstream.send('a', 2)\n",
            "a: Channel[Unpack[tuple[bool, int]]]\nreveal_type(a.send)\na.send(4, 7)\n",
            "a: Channel[()]\na.send()\nb: Channel[str, int]\nb.send('ok', 3)\n",
        ):
            with self.subTest(body=body):
                program = prefix + body
                self.check(program, self.list_oracle(program))
        error = "bad: str = 1\n"
        mixed = prefix + error + """from typing import Callable, ParamSpec
Spec = ParamSpec("Spec")
def relay(fn: Callable[Spec, int], *a: Spec.args, **kw: Spec.kwargs) -> int:
    return fn(*a, **kw)
"""
        self.assertIn("Incompatible types in assignment", self.list_oracle(mixed))
        self.check(mixed, unknown=True)
        for tail in ("a: Channel[P]", "a: Channel[Unpack[int]]", "a: Channel[Unpack[P]]",
                     "a: Channel[Unpack[tuple[int, ...]], str]", "a: Channel[Unknown]",
                     "a = Channel(1)\na.send(data=1)", "class B(Channel[int]): pass"):
            with self.subTest(tail=tail):
                program = prefix + error + tail + "\n"
                self.assertIn("Incompatible types in assignment", self.list_oracle(program))
                self.check(program, unknown=True)
        program = prefix + error + "a: Channel[int]\nreveal_type(a.send)\n"
        for name, old, new in (
            ("typing", "TypeVarTuple = 0", ""),
            ("typing", "Unpack = 0", "Unpack = TypeVar('Unpack')"),
            ("typing", "TypeVarTuple = 0", "TypeVarTuple = 0\nTypeVarTuple = 0"),
            ("typing", "Generic = 0", "Generic = 1"),
            ("builtins", "class bool(int)", "class bool(str)"),
            ("_typeshed", "-> _VT_co", "-> _KT"),
        ):
            with self.subTest(provider=name, change=new):
                self.assertIn(old, files[name])
                self.write(f"tmp/{name}.pyi", files[name].replace(old, new))
                self.assertTrue(self.list_oracle(program))
                self.check(program, unknown=True)
                self.write(f"tmp/{name}.pyi", files[name])

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_replacing_decorator_partial_builtins(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        for name in ("typing", "builtins", "_typeshed"):
            self.write(f"tmp/{name}.pyi", (unit / f"{name}.pyi").read_text())
        for result in ("Any", "Callable[[int], int]"):
            prefix = f"""from typing import Any, Callable
def d(fn) -> {result}: return fn
@d
def g(x: int) -> int: return x
"""
            self.check(prefix + "g(1)\n")
            for expr in ("+1", "-1", "1*2", "1-2", "abs(1)", "1, +2"):
                with self.subTest(result=result, expr=expr):
                    source = prefix + f"g({expr})\n"
                    self.assertTrue(self.list_oracle(source))
                    self.check(source, unknown=True)
            for source in (prefix.replace("return x", "return +1"),
                           prefix.replace("x: int", "x: int = -1"),
                           "a = +1\n" + prefix, prefix + "a = -1\n",
                           prefix + "a: complex\n"):
                with self.subTest(source=source):
                    self.assertTrue(self.list_oracle(source))
                    self.check(source, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_supplied_typevar(self):
        unit = Path(SOURCE, "test-data/unit/lib-stub")
        files = {name: (unit / f"{name}.pyi").read_text()
                 for name in ("typing", "builtins", "_typeshed")}
        for name, stub in files.items():
            self.write(f"tmp/{name}.pyi", stub)
        stub = files["typing"]
        self.write("tmp/api.pyi", """from typing import TypeVar as TV
T = TV("T")
def identity(x: T) -> T: ...
C = TV("C", int, str)
def promote(x: C) -> C: ...
""")
        constrained = """from typing import TypeVar
Value = TypeVar("Value", str, bytes)
class Record(bytes): pass
def select(x: Value) -> Value: pass
def narrow(x: Record) -> None: pass
reveal_type(select(Record()))
narrow(select(Record()))
"""
        expected = self.oracle(constrained, stub, allow_empty_bodies=True)
        self.assertTrue(expected)
        self.check(constrained, "".join(line + "\n" for line in expected))
        for parent in ("class bytes(str): pass", "class bytes:\n    def __init__(self, n: int) -> None: pass"):
            changed = files["builtins"].replace("class bytes: pass", parent)
            self.assertNotEqual(changed, files["builtins"])
            self.write("tmp/builtins.pyi", changed)
            self.check(constrained, unknown=True)
        self.write("tmp/builtins.pyi", files["builtins"])
        prefix = """from typing import TypeVar as TV
T = TV('T')
U = TV('U')
def choose(x: T, y: T) -> T: return x
def second(x: T, y: U) -> U:
    temp: U = y
    return temp
"""
        caller = """from api import identity as echo
reveal_type(echo(1))
reveal_type(echo("ok"))
bad: str = echo(1)
"""
        for program in (
            caller,
            """from api import promote
from typing import TypeVar
C = TypeVar("C", float, str)
def local(x: C) -> C: return x
reveal_type(promote(True))
reveal_type(local(True))
reveal_type(promote(object()))
""",
            prefix + """reveal_type(choose(1, 's'))
reveal_type(second(y=1, x='s'))
reveal_type(second(2, choose(True, 1)))
bad: int = second(1, 's')
""",
            prefix + """def wrong(x: T, y: U) -> T: return y
def missing(x: T) -> U: return x
value: T
def local(x: T) -> None:
    unbound: U = 3
Bad = TV("Other")
""",
            """import typing as ty
A = ty.TypeVar("A", int, str)
B = ty.TypeVar("B", str, float)
def select(x: A, y: B) -> B: return y
reveal_type(select("s", 1))
select(1.5, "ok")
""",
            """from typing import TypeVar
Co = TypeVar("Co", covariant=True)
Contra = TypeVar("Contra", contravariant=True)
def accept(x: Co) -> Co: return x
def send(x: Contra) -> Contra: return x
""",
        ):
            with self.subTest(program=program):
                expected = self.oracle(program, stub)
                self.assertTrue(expected)
                self.check(program, "".join(line + "\n" for line in expected))

        renamed = (stub.replace("T_co", "Element").replace("R_co", "Output")
                   .replace("S_contra", "Input").replace(": pass", ": ...")
                   .replace("Optional = 0\nTypeVar = 0", "TypeVar=0\nOptional=0"))
        expected = self.oracle(caller, renamed)
        self.check(caller, "".join(line + "\n" for line in expected))
        self.write("tmp/typing.pyi", stub)
        for name, old, new in (
            ("typing", "TypeVar = 0", "TypeVar = 1"),
            ("typing", "TypeVar = 0", "TypeVar: int"),
            ("typing", "TypeVar = 0", "TypeVar = 0\nTypeVar = 0"),
            ("typing", "TypeVar('T')", "TypeVar('X')"),
            ("typing", "contravariant=True", "covariant=True"),
            ("typing", "-> Iterator[T_co]", "-> Iterator[R_co]"),
            ("typing", "Generator[Any, Any, T_co]", "Generator[T_co, Any, Any]"),
            ("typing", "Awaitable[R_co]", "Awaitable[T_co]"),
            ("typing", "-> Generator[T_co, S_contra, R_co]", "-> Generator[R_co, S_contra, T_co]"),
            ("typing", "key: T", "key: T_co"),
            ("typing", "meth: T", "meth: T_co"),
            ("typing", "__obj: T) -> T", "__obj: T) -> str"),
            ("typing", "class _SpecialForm: pass", "import unknown"),
            ("typing", "class _SpecialForm: pass", "class Broken(Missing): pass"),
            ("builtins", "class bool(int)", "class bool(str)"),
            ("builtins", "key: int", "key: str"),
            ("builtins", "other: int", "other: bytes"),
            ("builtins", "__name__: str", "__name__: int"),
            ("_typeshed", "-> _VT_co", "-> _KT"),
        ):
            with self.subTest(name=name, old=old):
                original = files[name]
                self.assertIn(old, original)
                self.write(f"tmp/{name}.pyi", original.replace(old, new))
                self.check("bad_first: str = 1\n" + caller, unknown=True)
                self.write(f"tmp/{name}.pyi", original)
        for name in files:
            path = self.cwd / f"tmp/{name}.pyi"
            path.unlink()
            self.write(f"tmp/{name}.py", files[name])
            self.check(caller, unknown=True)
            path.with_suffix(".py").unlink()
            self.write(f"tmp/{name}.pyi", files[name])
        for tail in ("TV = 1", "T = 1", "choose(1, 2) + 3",
                     "def f(T: int) -> None:\n    bad: T = 1",
                     "def f(x: list[T]) -> T: return x[0]",
                     "V = TV('V', bound=int)", "V = TV('V', int, bool)\ndef f(x: V) -> V: return x"):
            with self.subTest(tail=tail):
                self.check("bad_first: str = 1\n" + prefix + tail, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_pinned_mutations(self):
        stub = Path(SOURCE, "test-data/unit/lib-stub/typing.pyi").read_text()

        for name, body in (
            ("Any", "x: Any"),
            ("Callable", "x: Callable[[], int]"),
            ("Union", "x: Union[int, str]"),
            ("Optional", "x: Optional[int]"),
            ("Final", "x: Final[int] = 1"),
            ("TYPE_CHECKING", ""),
        ):
            program = f"from typing import {name}\n{body}\n"
            self.assertEqual(self.oracle(program, stub), [])
            self.check(program)
            missing = "\n".join(line for line in stub.splitlines() if not line.startswith(name + " ="))
            self.assertIn(f'has no attribute "{name}"', "\n".join(self.oracle(program, missing)))
            self.check(program, unknown=True)

        program = "from typing import Tuple\nx: Tuple[int, str]\n"
        self.assertIn('Name "tuple" is not defined', "\n".join(self.oracle(program, stub)))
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
            errors = self.oracle(PROGRAM, changed)
            if expected is None:
                self.assertEqual(errors, [ERROR.strip()])
                self.check(PROGRAM, ERROR)
            else:
                self.assertNotEqual(changed, stub)
                self.assertIn(expected, "\n".join(errors))
                self.check(PROGRAM, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_typed_dict_structural_variance(self):
        unit = Path(SOURCE, "test-data/unit")
        typing = (unit / "fixtures/typing-typeddict.pyi").read_text()
        builtins = (unit / "fixtures/dict.pyi").read_text()
        for name in ("abc", "_typeshed"):
            self.write(f"stubs/{name}.pyi", (unit / f"lib-stub/{name}.pyi").read_text())
        self.write("tmp/builtins.pyi", builtins)

        def program(source, target):
            return f"""from typing import TypedDict, NotRequired, ReadOnly as View, Union
class Source(TypedDict):
    key: {source}
    extra: str
class Target(TypedDict):
    key: {target}
def take(x: Target) -> None: pass
def convert(x: Source) -> Target:
    return x
x: Source
y: Target = x
take(x)
"""

        for source, target, valid in (
            ("int", "int", True),
            ("Union[int, str]", "Union[str, int]", True),
            ("bool", "int", False),
            ("int", "object", False),
            ("NotRequired[int]", "int", False),
            ("int", "NotRequired[int]", False),
            ("View[int]", "int", False),
            ("int", "View[Union[str, int]]", True),
            ("View[bool]", "NotRequired[View[int]]", True),
            ("NotRequired[int]", "View[int]", True),
            ("View[object]", "View[int]", False),
        ):
            with self.subTest(source=source, target=target):
                src = program(source, target)
                errors = self.oracle(src, typing)
                self.assertEqual(len(errors), 0 if valid else 3)
                self.check(src, "".join(line + "\n" for line in errors))

        src = program("int", "View[NotRequired[int]]")
        writes = src + 'reveal_type(y)\ny["key"] = "bad"\ndel y["key"]\n'
        self.check(writes, "".join(line + "\n" for line in self.oracle(writes, typing)))
        self.check(writes + 'y.update({"key": 1})\n', unknown=True)
        for replacement in ("", "ReadOnly = 1", "from missing import ReadOnly"):
            changed = typing.replace("ReadOnly = 0", replacement)
            self.assertNotEqual(changed, typing)
            if replacement == "ReadOnly = 1":
                self.write("tmp/typing.pyi", changed)
            else:
                self.assertIn("ReadOnly", "\n".join(self.oracle(src, changed)))
            self.check(writes, unknown=True)
        self.write("tmp/builtins.pyi", builtins.replace("class bool(int)", "class bool(str)"))
        src = program("bool", "View[int]")
        self.assertEqual(len(self.oracle(src, typing)), 3)
        self.check(src, unknown=True)

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_typed_dict_key_inheritance(self):
        unit = Path(SOURCE, "test-data/unit")
        stub = (unit / "fixtures/typing-typeddict.pyi").read_text()
        for name in ("abc", "_typeshed", "builtins"):
            self.write(f"stubs/{name}.pyi", (unit / f"lib-stub/{name}.pyi").read_text())

        def compare(program):
            with self.subTest(program=program):
                expected = self.oracle(program, stub)
                self.check(program, "".join(line + "\n" for line in expected))

        prefix = "from typing import TypedDict as Table, Required as Must, NotRequired as May, Union\n"
        base = prefix + """class Tag(Table, total=False):
    id: Must[int]
    rank: int
Label = Table("Label", {"name": May[str], "code": int})
class Item(Tag, Table, Label, total=False):
    cost: Must[float]
"""
        compare(base + "x = Item(id=1, code=3, cost=2)\nreveal_type(x)\n")
        compare(base + "x = Item(id=1, code=3, cost=2)\nx = Item()\nreveal_type(x)\n")
        compare(base + "x = Item()\nreveal_type(x)\n")
        compare(base + "x = Item(rank='bad', id=3)\nreveal_type(x)\n")
        compare(base + "class Repeat(Tag, Tag, Tag):\n    pass\nclass Twice(Table, Table):\n    pass\n")
        for wrapper in ("Must", "May"):
            compare(prefix + f"class Record(Table):\n    flag: {wrapper}[int, str]\nr: Record\nreveal_type(r)\n")
            compare(prefix + f'Record = Table("Record", {{"flag": {wrapper}[Union[int, {wrapper}[str]]]}})\n')
        self.check(prefix + 'Bad = Table("Bad", {"k": Union[Must[int], str]})\nreveal_type(Bad)\n', unknown=True)
        for tail in ("bad = Item(**{})", "other = dict(id=1)", "bad: complex",
                     "class Mixed(Item, object):\n    pass", "bad = Item(id=int(2))"):
            self.check(base + "prior = Item()\n" + tail + "\n", unknown=True)
        self.write("tmp/typing.pyi", stub.replace("\nRequired = 0\n", "\n"))
        self.check(base, unknown=True)
        self.write("tmp/typing.pyi", stub)
        self.write("tmp/builtins.pyi", (unit / "lib-stub/builtins.pyi").read_text().replace(
            "class bool(int)", "class bool(str)"))
        self.check(base, unknown=True)

        self.write("tmp/builtins.pyi", (unit / "fixtures/dict.pyi").read_text())
        compare(base + """class Order(Table, Item):
    count: int
o = Order(id=1, code=4, cost=5, count=2)
reveal_type(o)
reveal_type(o.get("id"))
reveal_type(o.get("name"))
del o["name"]
del o["code"]
o["rank"] = "high"
""")
        compare(base + """class Other(Table, total=False):
    id: str
class Combined(Tag, Other):
    pass
class Extended(Combined, total=False):
    id: float
c: Combined
e: Extended
reveal_type(c)
reveal_type(e)
""")

    @unittest.skipUnless(SOURCE, "requires pinned mypy checkout and suite dependencies")
    def test_supplied_typed_dict(self):
        unit = Path(SOURCE, "test-data/unit")
        files = {
            "tmp/typing.pyi": "fixtures/typing-typeddict.pyi",
            "tmp/builtins.pyi": "fixtures/dict.pyi",
            "stubs/_typeshed.pyi": "lib-stub/_typeshed.pyi",
            "stubs/abc.pyi": "lib-stub/abc.pyi",
        }
        for dest, name in files.items():
            self.write(dest, (unit / name).read_text())
        stub = (self.cwd / "tmp/typing.pyi").read_text()
        construction = """from typing import TypedDict
class Part(TypedDict):
    count: int
class Parcel(TypedDict, total=False):
    part: Part
def send(parcel: Parcel) -> None: pass
"""
        for body in (
            "p: Parcel = dict()\np = dict(part={'count': 3})\nsend(dict(part=Part(count=2)))",
            "p = Parcel(dict(part=dict(count='bad')))\nreveal_type(p)",
            "send(parcel=dict(part={'count': 'bad'}))\np: Part = dict(extra=0)",
            "label = 'count'\np = Part({'other': 2, label: 1})\nreveal_type(p)",
            "def read(label: str) -> Part:\n    return {label: 1}",
        ):
            with self.subTest(body=body):
                program = construction + body + "\n"
                expected = self.oracle(program, stub)
                self.check(program, "".join(line + "\n" for line in expected))
        for shadow, diagnostic in (
            ("def dict() -> int: return 1\np: Parcel = dict()", "Incompatible types in assignment"),
            ("def send_local(dict: int) -> Parcel: return dict()", "not callable"),
        ):
            with self.subTest(shadow=shadow):
                program = construction + shadow + "\n"
                self.assertIn(diagnostic, "\n".join(self.oracle(program, stub)))
                self.check(program, unknown=True)
        for tail in (
            "p: Parcel = dict(**{})", "p = Parcel(dict(*()))",
            "p: Parcel = dict({'part': {'count': 1}})",
            "p: Parcel = dict(part=dict(count=1)).copy()",
            "p = Part({missing: 1})", "p = Part({**{}})",
        ):
            with self.subTest(tail=tail):
                self.check(construction + "prior: Part = dict()\n" + tail + "\n", unknown=True)
        self.write("tmp/rows.py", "from typing import TypedDict\nclass Payload(TypedDict):\n    id: int\n")
        self.write("tmp/events.py", """from typing import TypedDict
Event = TypedDict("Event", {"event-id": int, "label": str}, total=False)
""")
        functional = """from typing import TypedDict as Record, Required, NotRequired
Row = Record("Row", {
    "row-id": Required[int],
    "name": str,
}, total=False,)
class Detail(Row):
    note: NotRequired[str]
    active: bool
r = Row({"row-id": 1})
reveal_type(r)
reveal_type(r["row-id"])
reveal_type(r.get("row-id", None))
reveal_type(r.get("name"))
reveal_type(r.get("name", 42))
reveal_type(r.get("", "missing"))
r["name"] = 42
bad: Detail = {}
"""
        prefix = """from typing import TypedDict as Record, Required, NotRequired, Mapping
class User(Record, total=False):
    uid: Required[int]
    nick: str
class Revision(User):
    label: NotRequired[str]
    version: int
u: Revision = {"uid": 1, "version": 2}
"""
        errors = """a: Revision = {}
b = Revision(uid="bad", version=1)
c: Revision = {"uid": 2, "x": 3}
u["unknown"] = "hi"
def read(row: Revision, key: str) -> int:
    return row[key]
"""
        for program in (
            prefix,
            prefix + errors,
            prefix + """u.update(u)
u.update({"uid": "bad"})
u.unavailable(1)
reveal_type(u.pop("uid"))
del u["nick"]
""",
            prefix + errors + 'Other = Record("Wrong", {})',
            prefix + """from typing import Literal
reveal_type(u.get("uid"))
reveal_type(u.get("uid", "fallback"))
reveal_type(u.get("nick"))
reveal_type(u.get("nick", None))
reveal_type(u.get("nick", "guest"))
reveal_type(u.get("label", 0))
reveal_type(u.get("absent"))
reveal_type(u.get("absent", True))
class Other: pass
alternative: Other
choice = u.get("nick", alternative)
reveal_type(choice)
key: Literal["label", "version"]
text: str
reveal_type(u.get(key, text))
def lookup(row: Revision, key: Literal["version", "label"], other: Literal["uid", "nope"]) -> int:
    reveal_type(row.get(key))
    reveal_type(row.get(key, 0))
    reveal_type(row.get(other))
    return row.get("nick")
wrong: int = u.get("nick")
bad_default: str = u.get("nick", 5)
unknown: int = u.get("absent", 1)
""",
            functional,
            """from typing import TypedDict as Schema
Missing = Schema('Missing',)
Extra = Schema('Extra', {'size': int}, str)
Named = Schema(label='Named', fields={'size': int})
Raw = Schema(b'Raw', {'qty': int})
NotText = Schema(str, {})
SetFields = Schema('SetFields', {'qty'})
BadKey = Schema('BadKey', {str: int, int: str})
ByteKey = Schema('ByteKey', {b'kind': str})
BadValue = Schema('BadValue', {'a': 22, 'b': 22, 'c': 7})
Mismatch = Schema('Other', {})
Good = Schema('Good', {'qty': int}, total=False)
reveal_type(Good())
""",
            """import typing as t
Item = t.TypedDict('Item')
""",
            """from typing import TypedDict, Literal
Entry = TypedDict("Entry", {"": int}, total=False)
entry = Entry()
entry[""] = "bad"
reveal_type(entry[""])
reveal_type(entry.get(""))
empty: Literal[""]
reveal_type(entry.get(empty, 0))
reveal_type(entry.get("", True))
reveal_type(entry.get("", 1.5))
reveal_type(entry.get("", ""))
saved = entry.get("", "other")
reveal_type(saved)
""",
            """from typing import TypedDict, NotRequired
class Record(TypedDict):
    key: NotRequired[int]
class Box(TypedDict):
    item: Record
box = Box(item=Record())
reveal_type(box.get("item").get("key", 1))
reveal_type(box["item"].get("key"))
reveal_type(Record().get("key", None,))
""",
            """import typing as t
Point = t.TypedDict("Point", {"x": int, "y": t.NotRequired[str]}, total=True)
Pair = t.TypedDict("Pair", {"p": Point})
p = Point(x=1)
reveal_type(Pair(p=p))
reveal_type(p["unknown"])
p["other"] = 3
Point(x="bad")
Point(x=1, extra=1)
""",
            """from events import Event as Message
def make() -> Message:
    return {"event-id": 3}
msg = make()
reveal_type(make().get("event-id"))
reveal_type(msg)
reveal_type(msg["event-id"])
reveal_type(msg.get("event-id", 0))
reveal_type(msg.get("label", 1))
msg["label"] = 3
""",
            """from typing import TypedDict
Empty = TypedDict("Empty", {})
reveal_type(Empty())
""",
            """from rows import Payload as P
x = P(id=2)
reveal_type(x)
x["id"] = "wrong"
""",
            """from rows import Payload
from typing import Mapping
x: Mapping[str, object] = Payload(id=3)
reveal_type(x)
""",
            prefix + """reveal_type(u)
reveal_type(u["uid"])
u["nick"] = 1
reveal_type(u["absent"])
def consume(x: Mapping[str, object]) -> None: pass
consume(u)
def numeric(x: Mapping[str, int]) -> None: pass
numeric(u)
""",
            """import typing as t
class Empty(t.TypedDict):
    pass
class Packet(t.TypedDict):
    data: Empty
p = Packet(data=Empty())
reveal_type(p)
reveal_type(p["data"])
""",
        ):
            with self.subTest(program=program):
                expected = self.oracle(program, stub)
                self.check(program, "".join(line + "\n" for line in expected))

        # Equivalent graph with different variable names, declaration order,
        # forward references, optional declarations and empty suites.
        other = (stub.replace("T_co", "Element").replace("class _SpecialForm: pass", "")
                 .replace("def copy(self: T) -> T: ...", "def copy(self: V) -> V: pass")
                 .replace("'Iterator[Element]'", "Iterator[Element]")
                 .replace("Union = 0\nOptional = 0", "Optional=0\nUnion=0"))
        expected = self.oracle(prefix + errors, other)
        self.check(prefix + errors, "".join(line + "\n" for line in expected))
        missing = self.oracle(prefix, stub.replace("TypedDict = 0", ""))
        self.assertIn('has no attribute "TypedDict"', "\n".join(missing))
        self.check(prefix, unknown=True)
        self.check(functional, unknown=True)
        self.check('from typing import TypedDict as T, NotRequired\nBad = T("Bad")\n', unknown=True)
        union = functional + 'Bad = Record("Bad", {"x": int | str})\n'
        self.assertIn("Use dict literal for nested TypedDict", "\n".join(self.oracle(union, stub)))
        self.check(union, unknown=True)
        dynamic = functional + 'key: str = ""\nreveal_type(r.get(key))\n'
        self.assertIn('Revealed type is "builtins.object"', self.oracle(dynamic, stub)[-1])
        self.check(dynamic, unknown=True)
        dynamic = """from typing import TypedDict
Row = TypedDict("Row", {"": int})
r: Row
key: str = ""
reveal_type(r.get(""))
reveal_type(r.get(key))
"""
        self.assertEqual(self.oracle(dynamic, stub), [
            'main:5: note: Revealed type is "builtins.int"',
            'main:6: note: Revealed type is "builtins.object"',
        ])
        self.check(dynamic, unknown=True)
        for call in ("r.get()", "r.get(1)", "r.get(key='name')"):
            program = functional + call + "\n"
            self.assertIn('of "get" of "Mapping"', "\n".join(self.oracle(program, stub)))
            self.check(program, unknown=True)
        self.write("tmp/typing.pyi", stub)

        for path, old, new in (
            ("typing", "TypedDict = 0", "TypedDict = 1"),
            ("typing", "Required = 0\nNotRequired = 0", "Required = 0"),
            ("typing", "Mapping[str, object]", "Mapping[int, object]"),
            ("typing", "Generic[T, T_co]", "Generic[T_co, T]"),
            ("typing", "covariant=True", "covariant=False"),
            ("typing", "-> 'Iterator[T_co]'", "-> 'Iterator[T]'"),
            ("typing", "-> Iterable[T]", "-> Iterable[T_co]"),
            ("typing", "default: V, /", "default: T, /"),
            ("typing", "@overload", "@final"),
            ("typing", "-> Union[T_co, V]", "-> Union[V, T_co]"),
            ("typing", "default: T = ...", "default: T = None"),
            ("typing", "copy(self: T) -> T", "copy(self: T) -> V"),
            ("typing", "k: NoReturn", "k: str"),
            ("typing", "clear(self) -> None", "clear(self) -> int"),
            ("typing", "class _SpecialForm: pass", "class _SpecialForm: pass\nstr = 0"),
            ("typing", "class _SpecialForm: pass", "Type = TypeVar('Type')"),
            ("typing", "class _SpecialForm: pass", "class _SpecialForm: pass\nTypedDict = 0"),
            ("typing", "class _SpecialForm: pass", "import missing"),
            ("typing", "ignore[misc]", "ignore"),
            ("typing", "def values", "def T_co"),
            ("builtins", "Mapping[KT, VT]", "Mapping[VT, VT]"),
            ("builtins", "SupportsKeysAndGetItem[KT, VT]", "SupportsKeysAndGetItem[VT, KT]"),
            ("builtins", "class bool(int)", "class bool(str)"),
            ("builtins", "def append(self, item: T)", "def append(self, item: int)"),
            ("_typeshed", "-> _VT_co", "-> _KT"),
            ("abc", "bound=Type[Any]", "bound=int"),
            ("abc", "ABCMeta(type)", "ABCMeta(object)"),
        ):
            with self.subTest(path=path, old=old, new=new):
                dest = next(key for key in files if key.endswith("/" + path + ".pyi"))
                original = (unit / files[dest]).read_text()
                self.assertIn(old, original)
                self.write(dest, original.replace(old, new))
                self.check(prefix + errors, unknown=True)
                self.check(functional, unknown=True)
                self.check('from typing import TypedDict as T, NotRequired\nBad = T("Bad")\n', unknown=True)
                self.write(dest, original)

        for name in ("abc", "_typeshed"):
            shadow = self.cwd / "tmp" / (name + ".pyi")
            shadow.write_text("class Replacement: pass")
            self.check(prefix, unknown=True)
            self.check(functional, unknown=True)
            shadow.unlink()
        for dest in files:
            with self.subTest(missing=dest):
                (self.cwd / dest).unlink()
                self.check(prefix, unknown=True)
                self.check(functional, unknown=True)
                self.write(dest, (unit / files[dest]).read_text())
        for tail in ('u.get("uid", {})', 'u.pop("uid", 1)', 'u.update(**u)', 'len(u)',
                     'u["uid"] + 1', 'Record = 1', 'Other = Record("Wrong", {})\nreveal_type(Other)',
                     'class Tree(Record):\n    child: Tree',
                     'class Invalid(Record):\n    x: int\n    x: str'):
            with self.subTest(tail=tail):
                self.check(prefix + errors + tail, unknown=True)

    def test_get_atomic(self):
        (self.cwd / "stubs/typing.pyi").unlink()
        prefix = """from typing import TypedDict
Row = TypedDict("Row", {"": int, "id": str})
r: Row
reveal_type(r.get(""))
bad: int = r.get("id")
"""
        for tail in (
            'key: str = ""\nr.get(key)', 'r.get(0)', 'r.get()', 'r.get("id", 1, 2)',
            'r.get(key="id")', 'r.get("id", default=0)', 'r.get(*args)', 'r.get(**kwargs)',
            'r.get("id", unknown())', 'r.get("missing", {})', 'r.get("id", [])',
            'method = r.get', 'r.pop("id", None)', 'r.get("id").get("id")',
        ):
            with self.subTest(tail=tail):
                self.check(prefix + tail, unknown=True)

    def test_functional_dict_atomic(self):
        (self.cwd / "stubs/typing.pyi").unlink()
        prefix = """from typing import TypedDict as Record
Row = Record("Row", {"id": int})
reveal_type(Row(id=1))
bad: Row = {}
"""
        for tail in (
            'Other = Record("Wrong", {})\nOther()', 'Other = Record(name, {})',
            'Other = Record("Other")\nreveal_type(Other)',
            'Other = Record("Other")\nint(1)',
            'Other = Record("Other", {"x": 2, "y": Unknown})',
            'Other = Record("Other", {"x": 2, "x": str})',
            'Other = Record("Other", {"x", : int})',
            'Other = Record("Other")  # type: ignore',
            'Other = Record("Other", {b "bad": int})',
            'Other = Record("Other", fields)', 'Other = Record("Other", dict(x=int))',
            'Other = Record("Other", {key: str})', 'Other = Record("Other", {1: str})',
            'Other = Record("Other", {"x": str, "x": int})',
            'Other = Record("Other", {"x": Other})', 'Other = Record("Other", {"x": Unknown})',
            'Other = Record("Other", {"x": int()})', 'Other = Record("Other", {**fields})',
            'Other = Record("Other", {}, total=1)', 'Other = Record("Other", {}, closed=True)',
            'Other = Record("Other", {}, total=False, total=True)',
            'Row = Record("Row", {})', 'Record = 1', 'Row = 1',
        ):
            with self.subTest(tail=tail):
                self.check(prefix + tail, unknown=True)


if __name__ == "__main__":
    unittest.main()
