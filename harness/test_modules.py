"""Offline, exact-output tests for the module checkpoint."""

import json
import os
import secrets
import subprocess
import tempfile
import unittest
from itertools import permutations
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT
from score import check, evaluate

BINARY = ROOT.parent / "check"


class Modules(unittest.TestCase):
    def test_module_hook_members(self):
        self.project({
            "provider.pyi": "known: int\ndef __getattr__(key: str) -> str: ...\n",
            "main.py": "import provider as p\np.token = 1\nreveal_type(p.token)\n"
                       "from provider import extra as x\nreveal_type(x)\nreveal_type(p.known)\n",
        }, 'main.py:2:11: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n'
           'main.py:3:13: note: Revealed type is "str"\n'
           'main.py:5:13: note: Revealed type is "str"\n'
           'main.py:6:13: note: Revealed type is "int"\n', oracle=True)
        self.project({
            "plugin.pyi": "def __getattr__(key): ...\n",
            "main.py": "import plugin\nplugin.options.enabled = True\nreveal_type(plugin.value)\n",
        }, 'main.py:3:13: note: Revealed type is "Any"\n', oracle=True)

    def test_module_hook_refusal(self):
        for param, signature in (("key: int", "Callable[[int], int]"),
                                 ("*, key: str", "def __getattr__(*, str) -> int")):
            with self.subTest(param=param):
                self.project({
                    "provider.pyi": f"def __getattr__({param}) -> int: ...\n",
                    "main.py": "import provider\nreveal_type(provider.value)\n",
                }, "", "main.py", "provider.pyi", unsupported=True, oracle=True,
                    reference=f'provider.pyi:1:1: error: Invalid signature "{signature}" for "__getattr__"  [misc]\n'
                              'main.py:2:13: note: Revealed type is "int"\n')
        self.project({
            "provider.pyi": "def __getattr__(key: str) -> object: ...\n",
            "main.py": "import provider\nprovider.token = 1\nreveal_type(provider.token)\n",
        }, unsupported=True, oracle=True, reference='main.py:3:13: note: Revealed type is "int"\n')
        for action in ("reveal_type(provider.__name__)", "provider.text.nested = 1",
                       "from provider import __spec__"):
            self.project({
                "provider.pyi": "def __getattr__(key: str) -> str: ...\n",
                "main.py": f"import provider\nreveal_type(provider.other)\n{action}\n",
            }, unsupported=True)

    def test_package_identity(self):
        files = {"orchard/__init__.py": "size = 10",
                 "orchard/tree/__init__.py": "size = 'large'",
                 "orchard/tree/leaf.py": "size = 1.5",
                 "orchard/other.py": "size = True"}
        for source, expected in [
            ("import orchard.tree.leaf\nreveal_type(orchard.size)\n"
             "reveal_type(orchard.tree.size)\nreveal_type(orchard.tree.leaf.size)\nleaf.size",
             'main.py:2:13: note: Revealed type is "int"\n'
             'main.py:3:13: note: Revealed type is "str"\n'
             'main.py:4:13: note: Revealed type is "float"\n'
             'main.py:5:1: error: Name "leaf" is not defined  [name-defined]\n'),
            ("import orchard.tree.leaf as node\nreveal_type(node.size)\norchard.size",
             'main.py:2:13: note: Revealed type is "float"\n'
             'main.py:3:1: error: Name "orchard" is not defined  [name-defined]\n'),
            ("from orchard.tree import leaf\nimport orchard as root\nreveal_type(root.tree.leaf.size)",
             'main.py:3:13: note: Revealed type is "float"\n'),
            ("import orchard.tree.leaf as node\ncopy = another = node\nlast = copy\n"
             "reveal_type(last.size)\nimport orchard.other as peer\ncopy = peer\nreveal_type(copy.size)",
             'main.py:4:13: note: Revealed type is "float"\n'
             'main.py:6:1: error: Cannot assign multiple modules to name "copy" without explicit '
             '"types.ModuleType" annotation  [misc]\n'
             'main.py:7:13: note: Revealed type is "float"\n'),
        ]:
            with self.subTest(source=source):
                self.project({**files, "main.py": source}, expected, oracle=True)
        self.project({**files, "main.py": "import orchard.tree.leaf\nreveal_type(orchard.size)\norchard.other.size"},
                     unsupported=True, oracle=True, reference='main.py:2:13: note: Revealed type is "int"\n'
                     'main.py:3:1: error: Module has no attribute "other"  [attr-defined]\n')

    def test_shared_module_writes_preserve_fallback(self):
        for result in ("int", "str", "object"):
            provider = f"known: int\ndef __getattr__(key: str) -> {result}: ...\n"
            for writer in ("a", "b"):
                source = ("import provider as a\nimport provider as b\n"
                          f"{writer}.known = 2\nreveal_type(a.missing)\nreveal_type(b.missing)\n")
                self.project({"main.py": source, "provider.pyi": provider},
                             f'main.py:4:13: note: Revealed type is "{result}"\n'
                             f'main.py:5:13: note: Revealed type is "{result}"\n', oracle=True)

    def test_shared_module_scalar_writes(self):
        prefix = "import provider as a\nimport provider as b\n"
        for writer in ("a", "b"):
            for typ, value in (("int", "2"), ("str", "'text'"), ("bool", "True")):
                source = (prefix + f"{writer}.known = {value}\n"
                          "reveal_type(a.known)\nreveal_type(b.known)")
                self.project({"main.py": source, "provider.pyi": f"known: {typ}"},
                             f'main.py:4:13: note: Revealed type is "{typ}"\n'
                             f'main.py:5:13: note: Revealed type is "{typ}"\n', oracle=True)
            for typ, value, narrowed in (("object", "2", "int"), ("int", "True", "bool")):
                source = (prefix + f"reveal_type(a.known)\n{writer}.known = {value}\n"
                          "reveal_type(a.known)\nreveal_type(b.known)")
                self.project({"main.py": source, "provider.pyi": f"known: {typ}"},
                             unsupported=True, oracle=True,
                             reference=f'main.py:3:13: note: Revealed type is "{typ}"\n'
                             f'main.py:5:13: note: Revealed type is "{narrowed}"\n'
                             f'main.py:6:13: note: Revealed type is "{narrowed}"\n')

    def test_module_alias_writes_refuse_atomically(self):
        for writer in ("origin", "view"):
            source = ("import origin\nview = origin\nreveal_type(view.field)\n"
                      f"{writer}.field = 1\nreveal_type(origin.field)\nreveal_type(view.field)")
            self.project({"main.py": source, "origin.py": "field: object = 0"},
                         unsupported=True, oracle=True,
                         reference='main.py:3:13: note: Revealed type is "object"\n'
                         'main.py:5:13: note: Revealed type is "int"\n'
                         'main.py:6:13: note: Revealed type is "int"\n')

    def test_child_stub_identity(self):
        files = {"forest/__init__.pyi": "from . import tree",
                 "forest/tree.pyi": "class Branch:\n    color: str"}
        self.project({**files, "main.py": "from forest import tree as t\nb = t.Branch()\nreveal_type(b.color)"},
                     'main.py:3:13: note: Revealed type is "str"\n', oracle=True)
        self.project({**files, "forest/__init__.pyi": "from .tree import Branch",
                      "main.py": "from forest import Branch"},
                     'main.py:1:1: error: Module "forest" does not explicitly export attribute "Branch"  [attr-defined]\n',
                     oracle=True)

    def test_import_fallback_atomic(self):
        files = {
            "first.py": 'x: int = "bad"\n',
            "main.py": "from bridge import enabled\nreveal_type(enabled)\n",
            "data.py": "enabled: bool = True\n",
            "bridge.py": "try:\n    from data import enabled\nexcept ImportError:\n    enabled = False\n",
        }
        self.project(files, 'main.py:2:13: note: Revealed type is "bool"\n', oracle=True)
        self.project(files, 'first.py:1:10: error: Incompatible types in assignment '
                     '(expression has type "str", variable has type "int")  [assignment]\n', "first.py")
        files["bridge.py"] = files["bridge.py"].replace("False", '"no"')
        self.project(files, "", "first.py", "main.py", unsupported=True)
        self.project(files, "", "bridge.py", unsupported=True, oracle=True,
                     reference='bridge.py:4:15: error: Incompatible types in assignment '
                     '(expression has type "str", variable has type "bool")  [assignment]\n')

    def test_timeit_provider(self):
        source = "import timeit as t\nfrom timeit import timeit as run\nx: str = t.timeit(1)\ny: str = run(2)\n"
        for path, body in (("timeit.py", 'return "local"'), ("timeit.pyi", "..."),
                           ("timeit/__init__.pyi", "...")):
            with self.subTest(path=path):
                self.project({"main.py": source, path: f"def timeit(n: int) -> str: {body}\n"})
        self.project({"main.py": 'import timeit\nx: int = "bad"\ntimeit.timeit()\n',
                      "builtins.pyi": "class int: ...\n"}, unsupported=True)

    def test_ord_hex_providers(self):
        definitions = "def ord(x: int) -> str: ...\ndef hex(x: str) -> bool: ...\n"
        source = "from api import ord, hex\nx: bool = hex(ord(1))\n"
        self.project({"main.py": source, "api.pyi": definitions}, oracle=True)
        files = {"api.pyi": definitions, "builtins.pyi": definitions}
        self.project({**files, "main.py": source})
        for expr in ('ord("x")', 'hex(1)'):
            with self.subTest(expr=expr):
                self.project({**files, "main.py": f'x: int = "bad"\n{expr}\n'}, unsupported=True)

    def test_repeated_imports_across_roots(self):
        files = {
            "app/main.py": "from api import value, label\nx: int = value\ny: str = label\n",
            "lib/api.py": 'value: int = 1\nlabel: str = "x"\n',
        }
        self.project(files, "", "app/main.py", "lib/api.py")
        files["app/api.py"] = files["lib/api.py"]
        self.project(files, "", "app/main.py", "lib/api.py", unsupported=True)
        del files["app/api.py"]
        files["lib/api.py"] = 'value: str = "1"\nlabel: str = "x"\n'
        self.project(
            files,
            'app/main.py:2:10: error: Incompatible types in assignment '
            '(expression has type "str", variable has type "int")  [assignment]\n',
            "app/main.py", "lib/api.py",
        )

    def test_upstream(self):
        cases = json.loads((ROOT / "modules.json").read_text())
        self.assertEqual(len({case["name"] for case in cases}), 11)
        for case in cases:
            with self.subTest(case=case["name"]):
                result = check(BINARY, dict(case, stubs={}, flags=[], cache=False))
                self.assertTrue(result["exact"], (case, result))
                files = {
                    name if name == "main.py" else f"tmp/{name}": content
                    for name, content in case["files"].items()
                }
                nested = evaluate(
                    BINARY,
                    dict(case, files=files, stubs={}, flags=[], cache=False),
                    "fixture",
                )
                self.assertTrue(nested["match"], (case, nested))

    def project(self, files, output="", *roots, unsupported=False, oracle=False, reference=None):
        with tempfile.TemporaryDirectory() as tmp:
            for name, content in files.items():
                path = Path(tmp) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            roots = roots or ("main.py",)
            if oracle and os.environ.get("PLOODY_COMPARE_MYPY"):
                (Path(tmp) / "empty.ini").write_text("[mypy]\n")
                expected = output if reference is None else reference
                result = subprocess.run(
                    [MYPY, *FLAGS, "--no-incremental", *roots],
                    cwd=tmp,
                    env=ENV,
                    capture_output=True,
                    timeout=30,
                )
                self.assertEqual(result.stderr, b"")
                self.assertEqual(result.stdout, expected.encode())
                self.assertEqual(result.returncode, int(": error: " in expected))
            result = subprocess.run(
                [BINARY, "--cli", *roots],
                cwd=tmp,
                env=ENV,
                capture_output=True,
                timeout=5,
            )
            self.assertEqual(result.stdout, output.encode())
            self.assertEqual(
                result.returncode, 3 if unsupported else int(": error: " in output)
            )
            self.assertEqual(
                result.stderr, b"UNSUPPORTED\n" if unsupported else b"SUPPORTED\n"
            )

    def test_pathlib(self):
        self.project({"main.py": """from pathlib import Path
p = Path(__file__).parent.parent / "data" / "x"
a: bytes = p.read_bytes()
b: str = p.read_bytes().decode()
c: Path = Path("dir", p, "data")
d: Path = "root" / p
e: Path = Path() / p
reveal_type(p)
bad: int = p
"""}, 'main.py:8:13: note: Revealed type is "pathlib.Path"\n'
            'main.py:9:12: error: Incompatible types in assignment '
            '(expression has type "Path", variable has type "int")  [assignment]\n',
            oracle=True)
        self.project({"main.py": """import pathlib as paths
from pathlib import Path as File
def load(p: File) -> bytes:
    return (p.parent / "file").read_bytes()
p: paths.Path = paths.Path("base")
data: bytes = load(p)
"""}, oracle=True)

    def test_pathlib_provider(self):
        source = 'from pathlib import Path\nx: int = Path(42)\n'
        self.project({"main.py": source, "pathlib.pyi": "def Path(x: int) -> int: ...\n"})
        self.project({"main.py": 'from pathlib import Path\nx = Path().parent\n',
                      "pathlib.py": "class Path: pass\n"}, unsupported=True)
        self.project({"main.py": 'from pathlib import Path\nx = Path("file")\n',
                      "builtins.pyi": "class object: ...\n"}, unsupported=True)

    def test_pathlib_atomic_refusal(self):
        prefix = 'from pathlib import Path\nbad: int = "bad"\np = Path()\n'
        for stmt in ('x = Path(1)', 'x = Path(value="x")', 'x = p / 1',
                     'x = p.read_bytes(1)', 'x = p.read_bytes().decode(2)',
                     'p.parent = p', 'x = p.unknown', 'x = p.glob("*")',
                     'def f(__file__: int) -> Path: return Path(__file__)',
                     'def f(Path: int) -> None: x = Path("x")'):
            with self.subTest(stmt=stmt):
                self.project({"main.py": prefix + stmt + "\n"}, unsupported=True)

    def test_plain_source_instance_method(self):
        self.project({"impl.py": """class Base:
    def read(self, size: object) -> bool: return True
class Good(Base): pass
""", "main.py": """from impl import Good
g = Good()
reveal_type(g.read(1))
"""}, 'main.py:3:13: note: Revealed type is "bool"\n', oracle=True)
        self.project({"impl.py": """class Broken:
    def read(self, size: int) -> int: return "wrong"
""", "main.py": "from impl import Broken\n"},
                     'impl.py:2:46: error: Incompatible return value type (got "str", expected "int")  [return-value]\n',
                     oracle=True)

    def test_protocol_arity_and_method_bodies(self):
        self.project({"main.py": """from typing import Protocol
class Reader(Protocol):
    def read(self, n: int) -> str: ...
class Impl:
    def read(self, n: int) -> str: return n
    def other(self, *xs: int, **kw: str) -> int: return kw["x"]
class MissingArg:
    def read(self) -> str: return ""
class ExtraArg:
    def read(self, n: int, m: int) -> str: return ""
i = Impl()
i.read()
i.read(1, 2)
i.other(1, "bad", x=2)
a: Reader = MissingArg()
b: Reader = ExtraArg()
def use(x: Reader) -> None:
    x.read()
    x.read(1, 2)
"""}, """main.py:5:43: error: Incompatible return value type (got "int", expected "str")  [return-value]
main.py:6:57: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:12:1: error: Missing positional argument "n" in call to "read" of "Impl"  [call-arg]
main.py:13:1: error: Too many arguments for "read" of "Impl"  [call-arg]
main.py:14:12: error: Argument 2 to "other" of "Impl" has incompatible type "str"; expected "int"  [arg-type]
main.py:14:21: error: Argument "x" to "other" of "Impl" has incompatible type "int"; expected "str"  [arg-type]
main.py:15:13: error: Incompatible types in assignment (expression has type "MissingArg", variable has type "Reader")  [assignment]
main.py:15:13: note: Following member(s) of "MissingArg" have conflicts:
main.py:15:13: note:     Expected:
main.py:15:13: note:         def read(self, n: int) -> str
main.py:15:13: note:     Got:
main.py:15:13: note:         def read(self) -> str
main.py:16:13: error: Incompatible types in assignment (expression has type "ExtraArg", variable has type "Reader")  [assignment]
main.py:16:13: note: Following member(s) of "ExtraArg" have conflicts:
main.py:16:13: note:     Expected:
main.py:16:13: note:         def read(self, n: int) -> str
main.py:16:13: note:     Got:
main.py:16:13: note:         def read(self, n: int, m: int) -> str
main.py:18:5: error: Missing positional argument "n" in call to "read" of "Reader"  [call-arg]
main.py:19:5: error: Too many arguments for "read" of "Reader"  [call-arg]
""", oracle=True)

    def test_variadic_protocol_members_are_atomic(self):
        for want, got in (("*xs", "x"), ("x", "*xs"), ("**kw", "x"), ("x", "**kw")):
            with self.subTest(want=want, got=got):
                self.project({"contract.py": f"""from typing import Protocol
class P(Protocol):
    def read(self, {want}: int) -> int: ...
""", "main.py": f"""from contract import P
class Impl:
    def read(self, {got}: int) -> int: return 1
bad: str = 1
p: P = Impl()
"""}, unsupported=True)

    def test_protocol_reexport(self):
        self.project({
            "contract.py": """from typing import Protocol as Shape
class Reader(Shape):
    label: str
    def read(self, size: int) -> int: ...
""",
            "bridge.py": """from contract import Reader as Port
""",
            "impl.pyi": """class Base:
    label: str
    def read(self, size: object) -> bool: ...
class Side: ...
class Stream(Side, Base): ...
""",
            "main.py": """from bridge import Port
from impl import Stream
def supply() -> Port: return Stream()
def consume(p: Port) -> int:
    p.label = "input"
    return p.read(1)
p: Port = Stream()
consume(Stream())
reveal_type(p.read(1))
reveal_type(p.label)
""",
        }, """main.py:9:13: note: Revealed type is "int"
main.py:10:13: note: Revealed type is "str"
""", oracle=True)

    def test_protocol_variance(self):
        self.project({
            "contract.pyi": """import typing as t
class P(t.Protocol):
    x: int
    def read(self, size: int) -> int: ...
""",
            "impl.py": """class Good:
    x: int
    def read(self, size: object) -> bool: return True
class Narrow:
    x: bool
    def read(self, size: bool) -> int: return 1
class Wide:
    x: int
    def read(self, size: int) -> object: return size
class Missing:
    x: int
class Empty: pass
""",
            "main.py": """from contract import P
from impl import Good, Narrow, Wide, Missing, Empty
a: P = Good()
b: P = Narrow()
def take(p: P) -> None: pass
take(Wide())
def create() -> P: return Missing()
e: P = Empty()
""",
        }, """main.py:4:8: error: Incompatible types in assignment (expression has type "Narrow", variable has type "P")  [assignment]
main.py:4:8: note: Following member(s) of "Narrow" have conflicts:
main.py:4:8: note:     Expected:
main.py:4:8: note:         def read(self, size: int) -> int
main.py:4:8: note:     Got:
main.py:4:8: note:         def read(self, size: bool) -> int
main.py:4:8: note:     x: expected "int", got "bool"
main.py:6:6: error: Argument 1 to "take" has incompatible type "Wide"; expected "P"  [arg-type]
main.py:6:6: note: Following member(s) of "Wide" have conflicts:
main.py:6:6: note:     Expected:
main.py:6:6: note:         def read(self, size: int) -> int
main.py:6:6: note:     Got:
main.py:6:6: note:         def read(self, size: int) -> object
main.py:7:27: error: Incompatible return value type (got "Missing", expected "P")  [return-value]
main.py:7:27: note: "Missing" is missing following "P" protocol member:
main.py:7:27: note:     read
main.py:8:8: error: Incompatible types in assignment (expression has type "Empty", variable has type "P")  [assignment]
""", oracle=True)

    def test_protocol_fields(self):
        self.project({
            "impl.pyi": """from typing import ClassVar
class Shared:
    x: ClassVar[int]
class Frozen:
    @property
    def x(self) -> int: ...
""",
            "main.py": """from typing import Protocol, Final
from impl import Shared, Frozen
class P(Protocol):
    x: int
class Fixed:
    def __init__(self) -> None:
        self.x: Final[int] = 1
a: P = Shared()
b: P = Frozen()
c: P = Fixed()
""",
        }, """main.py:8:8: error: Incompatible types in assignment (expression has type "Shared", variable has type "P")  [assignment]
main.py:8:8: note: Protocol member P.x expected instance variable, got class variable
main.py:9:8: error: Incompatible types in assignment (expression has type "Frozen", variable has type "P")  [assignment]
main.py:9:8: note: Protocol member P.x expected settable variable, got read-only attribute
main.py:10:8: error: Incompatible types in assignment (expression has type "Fixed", variable has type "P")  [assignment]
main.py:10:8: note: Protocol member P.x expected settable variable, got read-only attribute
""", oracle=True)

    def test_protocol_parameters(self):
        self.project({
            "contract.py": """from typing import Protocol
class P(Protocol):
    def convert(self, item: int) -> str: ...
class Q(Protocol):
    def convert(self, item: int, /) -> str: ...
""",
            "main.py": """from contract import P, Q
class Format:
    def convert(self, n: int) -> str: return "x"
class Position:
    def convert(self, n: int, /) -> str: return "x"
a: P = Format()
b: Q = Format()
c: P = Position()
d: Q = Position()
""",
        }, oracle=True)

    def test_protocol_runtime_is_not_structural(self):
        self.project({
            "api.py": """from typing import Protocol
class P(Protocol):
    x: int
""",
            "main.py": """from api import P
bad: str = 1
def f(value: object) -> bool:
    if isinstance(value, P):
        return True
    return False
""",
        }, unsupported=True, oracle=True, reference="""main.py:2:12: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:4:8: error: Only @runtime_checkable protocols can be used with instance and class checks  [misc]
""")

    def test_protocol_atomic_boundaries(self):
        contract = "from typing import Protocol\nclass P(Protocol):\n    x: int\n"
        for api, use in (
            (contract, "p = P()"),
            (contract.replace("x: int", "def upper(self) -> str: ..."), 'item: P = "text"'),
            (contract, "class Child(P): pass"),
            (contract, "def test(p: P) -> None:\n    if isinstance(p, int):\n        pass"),
            (contract.replace("x: int", "x: P"), "pass"),
            (contract.replace("x: int", "def read(self) -> int: return 1"), "pass"),
            (contract.replace("x: int", "def read(self, *, x: int) -> int: ..."), "pass"),
            (contract.replace("class P", "@runtime_checkable\nclass P").replace(
                "import Protocol", "import Protocol, runtime_checkable"), "pass"),
            ("from typing import Protocol, TypeVar\nT = TypeVar('T')\n"
             "class P(Protocol[T]):\n    x: T\n", "pass"),
        ):
            with self.subTest(api=api, use=use):
                self.project({"first.py": "bad: str = 1\n", "api.py": api,
                              "main.py": "from api import P\n" + use + "\n"},
                             "", "first.py", "main.py", unsupported=True)

    def test_method_conditions(self):
        files = {"lib.pyi": """class Flag:
    def __bool__(self) -> bool: ...
class Mark(Flag): ...
class Base:
    def ready(self, n: int) -> bool: ...
    def done(self) -> bool: ...
    def count(self) -> int: ...
    def label(self) -> str: ...
    def status(self) -> Mark: ...
class Child(Base): ...
""", "main.py": """from lib import Child
def choose(x: Child) -> str:
    if x.ready(1):
        return x.label()
    elif not x.done():
        if x.status():
            return "done"
        elif x.count():
            return "count"
    elif x.label():
        return "label"
    return "other"
def active(x: Child) -> bool:
    if bool(x.count()) and x.ready(2):
        return not x.done()
    return False
"""}
        self.project(files, oracle=True)
        files["main.py"] = """from lib import Child
def choose(x: Child) -> str:
    if x.ready("no"):
        return 1
    elif x.done(2):
        return x.count()
    elif x.ready():
        reveal_type(x)
        return x.ready(2)
    else:
        return x.status()
"""
        self.project(files, """main.py:3:16: error: Argument 1 to "ready" of "Base" has incompatible type "str"; expected "int"  [arg-type]
main.py:4:16: error: Incompatible return value type (got "int", expected "str")  [return-value]
main.py:5:10: error: Too many arguments for "done" of "Base"  [call-arg]
main.py:6:16: error: Incompatible return value type (got "int", expected "str")  [return-value]
main.py:7:10: error: Missing positional argument "n" in call to "ready" of "Base"  [call-arg]
main.py:8:21: note: Revealed type is "lib.Child"
main.py:9:16: error: Incompatible return value type (got "bool", expected "str")  [return-value]
main.py:11:16: error: Incompatible return value type (got "Mark", expected "str")  [return-value]
""", oracle=True)

    def test_method_condition_refusal_discards_prior_errors(self):
        api = """from typing import Any
class Probe:
    def ready(self) -> bool: ...
    def unknown(self) -> Any: ...
    def stop(self) -> None: ...
    def opaque(self) -> object: ...
"""
        prefix = """from lib import Probe
def run(x: Probe) -> None:
    if x.ready(1):
        reveal_type(x)
"""
        files = {"lib.pyi": api, "main.py": prefix}
        self.project(files, """main.py:3:8: error: Too many arguments for "ready" of "Probe"  [call-arg]
main.py:4:21: note: Revealed type is "lib.Probe"
""", oracle=True)
        for guard, body in (
            ("x.unknown()", "pass"), ("x.stop()", "pass"), ("x.opaque()", "pass"),
            ("x.missing()", "pass"), ("x.ready", "pass"), ("x.ready()", "int(1)"),
        ):
            with self.subTest(guard=guard, body=body):
                files["main.py"] = prefix + f"    elif {guard}:\n        {body}\n"
                self.project(files, unsupported=True)

    def test_stub_truth(self):
        files = {
            "lib.pyi": """class Root:
    def __bool__(self) -> bool: ...
class Left(Root): ...
class Right(Root):
    def __bool__(self, /) -> bool: ...
class Leaf(Left, Right): ...
""",
            "api.pyi": "from lib import Leaf as Leaf\n",
            "main.py": """from api import Leaf as Flag
def f(x: Flag) -> bool:
    if x:
        reveal_type(x)
    if not x:
        reveal_type(x.__bool__())
    if bool(x):
        reveal_type(bool(x))
    if x.__bool__():
        reveal_type(x)
    while x:
        break
    assert x
    assert not x
    reveal_type(not x)
    return True if x else False
""",
        }
        self.project(files, """main.py:4:21: note: Revealed type is "lib.Leaf"
main.py:6:21: note: Revealed type is "bool"
main.py:8:21: note: Revealed type is "bool"
main.py:10:21: note: Revealed type is "lib.Leaf"
main.py:15:17: note: Revealed type is "bool"
""", oracle=True)
        # A depth-first search would incorrectly select Root rather than Right.
        files["main.py"] = """from api import Leaf as Flag
def take(x: str) -> None: pass
def f(x: Flag) -> str:
    if x:
        take(bool(x))
    else:
        take(x.__bool__())
    x.__bool__(1)
    return bool(x)
"""
        self.project(files, """main.py:5:14: error: Argument 1 to "take" has incompatible type "bool"; expected "str"  [arg-type]
main.py:7:14: error: Argument 1 to "take" has incompatible type "bool"; expected "str"  [arg-type]
main.py:8:5: error: Too many arguments for "__bool__" of "Right"  [call-arg]
main.py:9:12: error: Incompatible return value type (got "bool", expected "str")  [return-value]
""", oracle=True)

    def test_stub_iteration_generic_inheritance(self):
        self.project({"api.pyi": """from typing import Iterator, Generic, TypeVar
T = TypeVar("T")
class A(Generic[T]):
    def __iter__(self) -> Iterator[T]: ...
    def __next__(self) -> T: ...
    def __getitem__(self, key: int) -> T: ...
    def __len__(self) -> int: ...
    def __contains__(self, key: T) -> bool: ...
    def __call__(self, x: T) -> T: ...
class B(A[str]): ...
""", "main.py": """from api import B
def f(x: B) -> None:
    reveal_type(x.__iter__())
    reveal_type(next(iter(x)))
    reveal_type(next(x))
    reveal_type(len(x))
    reveal_type(x["bad"])
    reveal_type(x(0))
    reveal_type(1 in x)
    x.__getitem__()
    x.__len__(1)
    x.__iter__(1)
    x.__next__(1)
    x.__contains__()
    x.__call__()
    for v in x:
        reveal_type(v)
"""}, """main.py:3:17: note: Revealed type is "typing.Iterator[str]"
main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "str"
main.py:6:17: note: Revealed type is "int"
main.py:7:17: note: Revealed type is "str"
main.py:7:19: error: Invalid index type "str" for "B"; expected type "int"  [index]
main.py:8:17: note: Revealed type is "str"
main.py:8:19: error: Argument 1 to "__call__" of "A" has incompatible type "int"; expected "str"  [arg-type]
main.py:9:17: error: Unsupported operand types for in ("int" and "B")  [operator]
main.py:9:17: note: Revealed type is "bool"
main.py:10:5: error: Too few arguments for "__getitem__" of "A"  [call-arg]
main.py:11:5: error: Too many arguments for "__len__" of "A"  [call-arg]
main.py:12:5: error: Too many arguments for "__iter__" of "A"  [call-arg]
main.py:13:5: error: Too many arguments for "__next__" of "A"  [call-arg]
main.py:14:5: error: Too few arguments for "__contains__" of "A"  [call-arg]
main.py:15:5: error: Missing positional argument "x" in call to "__call__" of "A"  [call-arg]
main.py:17:21: note: Revealed type is "str"
""", oracle=True)

    def test_stub_iteration_overloaded_dispatch(self):
        self.project({"api.pyi": """from typing import overload
class Lookup:
    @overload
    def __getitem__(self, key: int) -> str: ...
    @overload
    def __getitem__(self, key: str) -> bytes: ...
    @overload
    def __call__(self, key: str) -> int: ...
    @overload
    def __call__(self, key: int) -> float: ...
class View(Lookup): ...
""", "main.py": """from api import View
def f(x: View) -> None:
    reveal_type(x[1])
    reveal_type(x.__getitem__("id"))
    reveal_type(x("id"))
    reveal_type(x.__call__(2))
    reveal_type(x[1.5])
"""}, """main.py:3:17: note: Revealed type is "str"
main.py:4:17: note: Revealed type is "bytes"
main.py:5:17: note: Revealed type is "int"
main.py:6:17: note: Revealed type is "float"
main.py:7:17: error: No overload variant of "__getitem__" of "Lookup" matches argument type "float"  [call-overload]
main.py:7:17: note: Possible overload variants:
main.py:7:17: note:     def __getitem__(self, int, /) -> str
main.py:7:17: note:     def __getitem__(self, str, /) -> bytes
main.py:7:17: note: Revealed type is "Any"
""", oracle=True)

    def test_stub_self_iterator(self):
        self.project({"api.pyi": """from typing import Self
class Cursor:
    def __iter__(self) -> Self: ...
    def __next__(self) -> str: ...
class Child(Cursor): ...
""", "main.py": """from api import Child
def f(x: Child) -> None:
    reveal_type(x.__iter__())
    reveal_type(iter(x))
    reveal_type(next(x))
    for item in x:
        reveal_type(item)
"""}, """main.py:3:17: note: Revealed type is "api.Child"
main.py:4:17: note: Revealed type is "api.Child"
main.py:5:17: note: Revealed type is "str"
main.py:7:21: note: Revealed type is "str"
""", oracle=True)

    def test_stub_iteration_changed_member(self):
        stub = """from typing import Iterator as It
class Token: ...
class Table:
    def __iter__(self) -> It[Token]: ...
    def __getitem__(self, key: int) -> Token: ...
class View(Table): ...
"""
        caller = """from api import View, Token
def f(x: View) -> Token:
    reveal_type(next(iter(x)))
    return x[0]
"""
        note = 'main.py:3:17: note: Revealed type is "api.Token"\n'
        self.project({"api.pyi": stub, "main.py": caller}, note, oracle=True)
        changed = stub.replace("-> Token", "-> bytes")
        self.project({"api.pyi": changed, "main.py": caller}, note +
                     'main.py:4:12: error: Incompatible return value type (got "bytes", expected "Token")  [return-value]\n',
                     oracle=True)

    def test_stub_iteration_boundaries(self):
        caller = 'from api import A\nbad: str = 1\n'
        for member in (
            "__iter__(self) -> str",
            "__iter__(self) -> Self",
            "__iter__(self, extra: int) -> Iterator[int]",
            "__iter__(self) -> Iterator[Missing]",
            "__next__(self, x: int) -> int",
            "__len__(self) -> str",
            "__len__(self, x: int = 0) -> int",
            "__getitem__(self) -> str",
            "__getitem__(self, *, index: int) -> str",
            "__getitem__(self, index: int, extra: int) -> str",
            "__contains__(self, item: object) -> int",
            "__contains__(self) -> bool",
            "__call__() -> bool",
            "__setitem__(self, key: int, value: int) -> None",
        ):
            with self.subTest(member=member):
                stub = f"from typing import Iterator, Self\nclass A:\n    def {member}: ...\n"
                self.project({"api.pyi": stub, "main.py": caller}, unsupported=True)
        for stub in (
            "from typing import Protocol\nclass A(Protocol):\n    def __next__(self) -> str: ...\n",
            "from typing import overload\nclass A:\n    @overload\n    def __getitem__(self, key: int) -> str: ...\n",
            "class A:\n    def __next__(self) -> str: ...\nclass B(A):\n    def __next__(self) -> int: ...\n",
        ):
            with self.subTest(stub=stub):
                self.project({"api.pyi": stub, "main.py": caller}, unsupported=True)

    def test_stub_truth_boundaries(self):
        valid = "class Flag:\n    def __bool__(self) -> bool: ...\n"
        prefix = 'bad: int = "oops"\n'
        for member in (
            "def __bool__(self) -> int: ...",
            "def __bool__(self, x: int = 1) -> bool: ...",
            "def __bool__() -> bool: ...",
            "def __bool__(self) -> bool: pass",
            "def __bool__(self) -> bool: ...\n    bool: int",
            "@classmethod\n    def __bool__(cls) -> bool: ...",
            "@property\n    def __bool__(self) -> bool: ...",
            "def __len__(self) -> int: ...",
            "__bool__: bool",
        ):
            with self.subTest(member=member):
                self.project({"lib.pyi": valid + "class Child(Flag):\n    " + member + "\n",
                              "main.py": "from lib import Child\n" + prefix}, unsupported=True)
        for stub, test in (
            ("class Flag: ...\n", "if x:\n        pass"),
            ("class Flag: ...\n", "bool(x)"),
            (valid, "bool(x, x)"),
            (valid, "bool(value=x)"),
            (valid, "bool(x)\n    bool = 0"),
            (valid, "x.__bool__"),
            (valid, "reveal_type(x and x)"),
        ):
            with self.subTest(test=test):
                self.project({"lib.pyi": stub,
                              "main.py": "from lib import Flag\n" + prefix +
                              "def f(x: Flag) -> None:\n    " + test + "\n"}, unsupported=True)
        for dependencies in (
            {"lib.py": valid},
            {"lib.pyi": valid, "builtins.pyi": "class bool: ...\n"},
            {"lib.pyi": "bool: int\n" + valid},
            {"lib.pyi": "from typing import Literal\n" + valid.replace("-> bool", "-> Literal[True]")},
        ):
            self.project({**dependencies, "main.py": "from lib import Flag\n" + prefix},
                         unsupported=True)

    def test_legacy_nested_annotations(self):
        self.project({"main.py": """from typing import (List as L, Tuple as T, Dict as D, Union as U, Optional as O,)
import typing as t
def pack(xs: D[str, L[T[int, str]]], key: O[U[str, int]]) -> t.Dict[str, t.List[t.Tuple[int, str]]]:
    reveal_type(key)
    return xs
items: D[str, L[T[int, str]]] = {}
reveal_type(pack(items, None))
"""},
            'main.py:4:17: note: Revealed type is "str | int | None"\n'
            'main.py:7:13: note: Revealed type is "dict[str, list[tuple[int, str]]]"\n',
            oracle=True,
        )
        self.project({"main.py": """from typing import Union, List, Tuple
def render(obj: Union[List, Tuple]) -> str:
    reveal_type(obj)
    return "ok"
"""}, 'main.py:3:17: note: Revealed type is "list[Any] | tuple[Any, ...]"\n', oracle=True)

    def test_legacy_alias_checks(self):
        self.project({"main.py": """import typing as t
xs: t.List[int] = ["x"]
x: t.Optional[str] = 0
y: t.Union[int, str] = 2.3
"""},
            'main.py:2:20: error: List item 0 has incompatible type "str"; expected "int"  [list-item]\n'
            'main.py:3:22: error: Incompatible types in assignment (expression has type "int", variable has type "str | None")  [assignment]\n'
            'main.py:4:24: error: Incompatible types in assignment (expression has type "float", variable has type "int | str")  [assignment]\n',
            oracle=True,
        )
        self.project({"main.py": """from typing import List as L
x: L[int] = [1]
x.append("bad")
"""}, 'main.py:3:10: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]\n', oracle=True)

    def test_legacy_stub_annotations(self):
        api = """from typing import Optional as O, Union, List as L
import typing as t
def pack(xs: L[int], key: O[Union[str, int]]) -> t.Dict[str, L[int]]: ...
"""
        self.project({
            "api.pyi": api,
            "main.py": 'from api import pack\nreveal_type(pack([1], None))\npack(["x"], 3.2)\n',
        },
            'main.py:2:13: note: Revealed type is "dict[str, list[int]]"\n'
            'main.py:3:7: error: List item 0 has incompatible type "str"; expected "int"  [list-item]\n'
            'main.py:3:13: error: Argument 2 to "pack" has incompatible type "float"; expected "str | int | None"  [arg-type]\n',
            oracle=True,
        )

    def test_legacy_atomic_fallback(self):
        self.project({"main.py": """import typing as t
x: int = "bad"
xs: t.List[t.Optional[int]] = []
"""}, unsupported=True, oracle=True, reference=(
            'main.py:2:10: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
        ))
        self.project({"main.py": """from typing import Optional as Maybe
def f(Maybe: int) -> None:
    x: Maybe[int] = None
"""}, unsupported=True, oracle=True, reference=(
            'main.py:3:8: error: Variable "Maybe" is not valid as a type  [valid-type]\n'
            'main.py:3:8: note: See https://mypy.readthedocs.io/en/stable/common_issues.html#variables-vs-type-aliases\n'
        ))
        for tail in (
            "from typing import List as L\nL = 0\nx: L[int] = []",
            "from typing import List as L\nclass C:\n    L: int\n    xs: L[int]",
            "import typing as t\nclass t: pass\nx: t.List[int] = []",
            "from typing import List\nclass list: pass\nx: List = list()",
            "from typing import List as str\nx: str[int] = []",
            "from typing import List as L, Dict as L",
            "from typing import Union as U\nx: U[int, int] = 1",
            "from typing import Optional as O\nx: O[int, str] = 1",
            "from typing import List\nx: List[int, str] = []",
            "from typing import List\nx = List()",
            "from typing import Dict\nx: Dict[str, Missing] = {}",
            "import typing as t\nx: t.list[int] = []",
            "x: List[int] = []",
        ):
            with self.subTest(tail=tail):
                self.project({"main.py": "reveal_type(1)\n" + tail}, unsupported=True)
        for header in ("import typing as t\nx: t.List[int] = []", "from typing import List\nx: List[int] = []"):
            self.project({"main.py": header, "typing.pyi": "List: int"}, unsupported=True)
        self.project({
            "api.pyi": "from typing import Tuple as T\nclass C:\n    T: int\n    pair: T[str, int]",
            "main.py": "from api import C\nreveal_type(C())",
        }, unsupported=True)

    def typed_project(self, main, expected="", *, unsupported=False, **modules):
        files = {
            "models.py": """from typing import TypedDict, NotRequired
class Entry(TypedDict):
    id: int
    name: str
    opt: NotRequired[int]
""",
            "main.py": main,
            **modules,
        }
        self.project(files, "" if unsupported else expected, oracle=True,
                     reference=expected, unsupported=unsupported)

    def test_typed_dict_exports(self):
        api = """from models import Entry
def build() -> Entry:
    return {'id': 1, 'name': 'Ada'}
def accept(v: Entry) -> None: pass
"""
        self.typed_project("""from api import build, accept
import models as m
x = build()
reveal_type(x["name"])
x["id"] = 4
accept({"id":1, "name": "A"})
d: m.Entry = {"id": False, "name": "A"}
reveal_type(m.Entry(id=1, name="X")["opt"])
reveal_type(d)
""", """main.py:4:13: note: Revealed type is "str"
main.py:8:13: note: Revealed type is "int"
main.py:9:13: note: Revealed type is "TypedDict(models.Entry, {'id': int, 'name': str, 'opt'?: int})"
""", **{"api.py": api})

    def test_typed_dict_errors(self):
        self.typed_project("""from models import Entry as Row
a: Row = {}
b = Row(id=1, extra=3)
c: Row = {"name": 1, "id": "bad"}
a["id"] = "oops"
a["other"] = 1
reveal_type(a["nme"])
wrong: str = a["opt"]
def read(row: Row, key: str) -> int:
    return row[key]
""", """main.py:2:10: error: Missing keys ("id", "name") for TypedDict "Entry"  [typeddict-item]
main.py:3:5: error: Missing key "name" for TypedDict "Entry"  [typeddict-item]
main.py:3:5: error: Extra key "extra" for TypedDict "Entry"  [typeddict-unknown-key]
main.py:4:19: error: Incompatible types (expression has type "int", TypedDict item "name" has type "str")  [typeddict-item]
main.py:4:28: error: Incompatible types (expression has type "str", TypedDict item "id" has type "int")  [typeddict-item]
main.py:5:11: error: Value of "id" has incompatible type "str"; expected "int"  [typeddict-item]
main.py:6:3: error: TypedDict "Entry" has no key "other"  [typeddict-unknown-key]
main.py:7:13: note: Revealed type is "Any"
main.py:7:15: error: TypedDict "Entry" has no key "nme"  [typeddict-item]
main.py:7:15: note: Did you mean "name"?
main.py:8:14: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:10:16: error: TypedDict key must be a string literal; expected one of ("id", "name", "opt")  [literal-required]
""")

    def test_typed_dict_nested(self):
        self.typed_project("""from typing import TypedDict as Record, Required
class Base(Record, total=False):
    id: Required[int]
    desc: str
class Child(Base):
    nested: Base
def use(value: Base) -> int: return value["id"]
x: Child = {"nested": {"id": 2}, "id": 1}
y = use(x)
reveal_type(x["nested"]["id"])
bad: Child = {"nested": {}}
wrong: Child = {"id": 1, "nested": {}}
""", """main.py:10:13: note: Revealed type is "int"
main.py:11:14: error: Missing key "id" for TypedDict "Child"  [typeddict-item]
main.py:12:36: error: Missing key "id" for TypedDict "Base"  [typeddict-item]
""")

    def test_typed_dict_structural(self):
        self.typed_project("""import typing as t
from models import Entry
class Small(t.TypedDict):
    id: int
class Partial(t.TypedDict, total=False):
    id: int
class Wide(t.TypedDict):
    id: object
x = Entry(id=1, name="abc")
s: Small = x
o: Partial = x
w: Wide = x
""", """main.py:11:14: error: Incompatible types in assignment (expression has type "Entry", variable has type "Partial")  [assignment]
main.py:12:11: error: Incompatible types in assignment (expression has type "Entry", variable has type "Wide")  [assignment]
""")

    def test_typed_dict_literal_keys_and_values(self):
        self.typed_project("""from typing import Literal
from models import Entry
def pick(row: Entry, key: Literal["id"]) -> int:
    row[key] = "bad"
    reveal_type(row[key])
    return row[key]
""", """main.py:4:16: error: Argument 2 to "__setitem__" has incompatible type "str"; expected "int"  [typeddict-item]
main.py:5:17: note: Revealed type is "int"
""")
        self.typed_project("""from typing import Literal, TypedDict
class Message(TypedDict):
    tag: Literal["count"]
    count: int
msg = Message(tag="other", count="2")
reveal_type(msg["tag"])
""", """main.py:5:19: error: Incompatible types (expression has type "Literal['other']", TypedDict item "tag" has type "Literal['count']")  [typeddict-item]
main.py:5:34: error: Incompatible types (expression has type "str", TypedDict item "count" has type "int")  [typeddict-item]
main.py:6:13: note: Revealed type is "Literal['count']"
""")

    def test_typed_dict_private_field_type(self):
        api = """from typing import TypedDict
class Token: pass
class Packet(TypedDict):
    token: Token
def make() -> Packet:
    return Packet(token=Token())
"""
        self.typed_project("""from api import make
class Token: pass
packet = make()
reveal_type(packet["token"])
packet["token"] = Token()
""", """main.py:4:13: note: Revealed type is "api.Token"
main.py:5:19: error: Value of "token" has incompatible type "main.Token"; expected "api.Token"  [typeddict-item]
""", **{"api.py": api})

    def test_functional_typed_dict(self):
        self.typed_project("""from typing import TypedDict
Item = TypedDict('Item', {'id': int})
x = Item(id=2)
reveal_type(x)
reveal_type(x['id'])
x['id'] = 'bad'
""", """main.py:4:13: note: Revealed type is "TypedDict(main.Item, {'id': int})"
main.py:5:13: note: Revealed type is "int"
main.py:6:11: error: Value of "id" has incompatible type "str"; expected "int"  [typeddict-item]
""")

    def test_typed_dict_get(self):
        self.typed_project("""from models import Entry
def read(x: Entry) -> int:
    reveal_type(x.get("id", None))
    reveal_type(x.get("opt"))
    reveal_type(x.get("opt", "missing"))
    reveal_type(x.get("absent", 0))
    return x.get("opt")
""", """main.py:3:17: note: Revealed type is "int"
main.py:4:17: note: Revealed type is "int | None"
main.py:5:17: note: Revealed type is "int | Literal['missing']?"
main.py:6:17: note: Revealed type is "object"
main.py:7:12: error: Incompatible return value type (got "int | None", expected "int")  [return-value]
""")

    def test_typed_dict_mutations(self):
        self.typed_project("""from models import Entry
from typing import Literal, TypedDict
class Patch(TypedDict):
    id: int
x: Entry
patch: Patch
x.update(patch)
x.update({"id": "oops"})
key: Literal["opt"]
reveal_type(x.pop(key))
reveal_type(x.pop("name"))
x.pop("other")
del x["opt"]
x.unavailable(42)
""", """main.py:8:17: error: Incompatible types (expression has type "str", TypedDict item "id" has type "int")  [typeddict-item]
main.py:10:13: note: Revealed type is "int"
main.py:11:13: note: Revealed type is "str"
main.py:11:19: error: Key "name" of TypedDict "Entry" cannot be deleted  [misc]
main.py:12:7: error: TypedDict "Entry" has no key "other"  [typeddict-item]
main.py:14:1: error: "Entry" has no attribute "unavailable"  [attr-defined]
""")
        for tail in ("x.keys()", "x.copy()", "x.pop('opt', 0)", "x.setdefault('opt', 1)",
                     "x.update({'opt': int(1)})", "x.update({'id': 1, 'id': 2})"):
            with self.subTest(tail=tail):
                self.typed_project("from models import Entry\nx: Entry\nx.clear()\n" + tail + "\n",
                                   'main.py:3:1: error: "Entry" has no attribute "clear"  [attr-defined]\n',
                                   unsupported=True)

    def test_typed_dict_unsupported(self):
        for tail in ["key: str = 'id'\ny = x.get(key)", "y = {**x}", "x.pop('opt', 1)"]:
            with self.subTest(tail=tail):
                self.typed_project("""from models import Entry
x: Entry = {}
reveal_type(x['id'])
""" + tail + "\n", """main.py:2:12: error: Missing keys ("id", "name") for TypedDict "Entry"  [typeddict-item]
main.py:3:13: note: Revealed type is "int"
""", unsupported=True)
        self.project({"typing.pyi": "class TypedDict: ...\n", "main.py":
                      "from typing import TypedDict\nclass Row(TypedDict):\n    n: int\n"},
                     unsupported=True)

    def test_stub_c3_bounded(self):
        # All ordered lists of 2..4 distinct bases in a fork plus a mixin.
        # A cannot precede a descendant. C's refinement beats inherited A.f
        # even when B is first; a depth-first lookup gets that diamond wrong.
        prefix = """class A:
    def f(self) -> object: ...
class B(A): ...
class C(A):
    def f(self) -> int: ...
class X: ...
"""
        for size in range(2, 5):
            for bases in permutations("ABCX", size):
                with self.subTest(bases=bases):
                    stub = prefix + f"class Leaf({', '.join(bases)}): ...\n"
                    caller = "from api import Leaf\n"
                    files = {"api.pyi": stub, "main.py": caller}
                    if "A" in bases and set(bases[bases.index("A") + 1:]) & {"B", "C"}:
                        self.project(files, unsupported=True, oracle=True, reference=(
                            'api.pyi:7:1: error: Cannot determine consistent method resolution '
                            'order (MRO) for "Leaf"  [misc]\n'))
                    else:
                        files["main.py"] += "x = Leaf()\nreveal_type(x.f())\n"
                        result = "int" if "C" in bases else "object"
                        self.project(files, f'main.py:3:13: note: Revealed type is "{result}"\n',
                                     oracle=True)

    def test_c3_exports_and_receiver(self):
        files = {"base.pyi": """from typing import Self, ClassVar
class Root:
    def f(self) -> object: ...
    def __init__(self, x: str) -> None: ...
class Left(Root): ...
class Right(Root):
    value: ClassVar[int]
    def f(self) -> int: ...
    def __init__(self, x: int) -> None: ...
    @classmethod
    def create(cls) -> Self: ...
    @classmethod
    def fixed(cls) -> Root: ...
""", "api.pyi": """import base as ns
from base import Right as R
class Leaf(ns.Left, R): ...
""", "facade.pyi": "from api import Leaf as Leaf\n",
                 "main.py": """from facade import Leaf
from base import Right, Left
class Child(Leaf): pass
x = Child(1)
a: Right = x
b: Left = x
reveal_type(x.f())
reveal_type(x.value)
reveal_type(Leaf.create())
Leaf("x")
reveal_type(Child.create())
reveal_type(Child.fixed())
"""}
        self.project(files, """main.py:7:13: note: Revealed type is "int"
main.py:8:13: note: Revealed type is "int"
main.py:9:13: note: Revealed type is "api.Leaf"
main.py:10:6: error: Argument 1 to "Leaf" has incompatible type "str"; expected "int"  [arg-type]
main.py:11:13: note: Revealed type is "main.Child"
main.py:12:13: note: Revealed type is "base.Root"
""", oracle=True)

    def test_stub_common_bound(self):
        files = {"api.pyi": """from typing import TypeVar
T = TypeVar("T")
def same(x: T, y: T) -> T: ...
class A: ...
class B: ...
class C: ...
class D(A, B): ...
class E(C, B): ...
class F(B, A): ...
""", "main.py": "from api import D, E, same\nreveal_type(same(D(), E()))\n"}
        self.project(files, 'main.py:2:13: note: Revealed type is "api.B"\n', oracle=True)
        # Neither shared base is more specific. Don't pick by argument order.
        files["main.py"] = "from api import D, F, same\nreveal_type(same(D(), F()))\n"
        self.project(files, unsupported=True)

    def test_stub_base_identity(self):
        files = {"left.pyi": "class Item:\n    left: str\n",
                 "right.pyi": "class Item:\n    right: int\n",
                 "api.pyi": """from left import Item as L
from right import Item as R
class Both(L, R): ...
""", "main.py": """from api import Both
x = Both()
reveal_type(x.left)
reveal_type(x.right)
"""}
        self.project(files, """main.py:3:13: note: Revealed type is "str"
main.py:4:13: note: Revealed type is "int"
""", oracle=True)
        files["right.pyi"] = "from left import Item as Item\n"
        files["main.py"] = "from api import Both\n"
        self.project(files, unsupported=True, oracle=True,
                     reference='api.pyi:3:1: error: Duplicate base class "Item"  [misc]\n')

    def test_source_abstract_obligations(self):
        src = """from abc import ABC, abstractmethod as required
class Source(ABC):
    @required
    def write(self, key: int) -> None: ...
    @required
    def read(self) -> object: ...
class Partial(Source):
    def read(self) -> int: return 1
class Ready(Partial):
    def write(self, key: object) -> None: pass
class Renewed(Ready):
    @required
    def read(self) -> int: ...
"""
        self.project({"main.py": src + "Source()\nPartial()\nReady()\nRenewed()\n"},
                     'main.py:14:1: error: Cannot instantiate abstract class "Source" with abstract attributes "read" and "write"  [abstract]\n'
                     'main.py:15:1: error: Cannot instantiate abstract class "Partial" with abstract attribute "write"  [abstract]\n'
                     'main.py:17:1: error: Cannot instantiate abstract class "Renewed" with abstract attribute "read"  [abstract]\n',
                     oracle=True)
        self.project({"main.py": src + "from typing import final\n@final\nclass Leaf(Partial): pass\n"},
                     'main.py:16:1: error: Final class main.Leaf has abstract attributes "write"  [misc]\n',
                     oracle=True)
        self.project({"main.py": src + "class Empty(Ready):\n    def read(self) -> int: ...\n"},
                     'main.py:15:5: error: Missing return statement  [empty-body]\n'
                     'main.py:15:5: note: If the method is meant to be abstract, use @abc.abstractmethod\n',
                     oracle=True)
        qualified = src.replace("from abc import ABC, abstractmethod as required", "import abc as api")
        qualified = qualified.replace("(ABC)", "(api.ABC)").replace("@required", "@api.abstractmethod")
        self.project({"main.py": qualified + "Ready()\nPartial()\n"},
                     'main.py:15:1: error: Cannot instantiate abstract class "Partial" with abstract attribute "write"  [abstract]\n',
                     oracle=True)
        for override in ("def write(self, key: str) -> None: pass", "write: int",
                         "def write(self, key): pass", "def read(self, extra: int) -> int: return 1"):
            self.project({"main.py": src + f"Source()\nclass Bad(Source):\n    {override}\nBad()\n"},
                         unsupported=True)
        for shadow in ("abc.py", "abc.pyi"):
            self.project({"main.py": src + "Partial()\n", shadow: "abstractmethod = 1\n"}, unsupported=True)

    def test_stub_first_method_and_abstract_obligation(self):
        files = {"api.pyi": """from abc import abstractmethod
class A:
    @abstractmethod
    def f(self) -> int: ...
class B:
    def f(self) -> int: ...
class C(B, A): ...
class D(A, B): ...
""", "main.py": "from api import C, D\nC()\nD()\n"}
        self.project(files, """api.pyi:8:1: error: Class api.D has abstract attributes "f"  [misc]
api.pyi:8:1: note: If it is meant to be abstract, add 'abc.ABCMeta' as an explicit metaclass
main.py:3:1: error: Cannot instantiate abstract class "D" with abstract attribute "f"  [abstract]
""", oracle=True)

    def test_stub_method_variance(self):
        files = {"api.pyi": """class A:
    def f(self) -> int: ...
class B:
    def f(self) -> object: ...
class C(A, B): ...
""", "main.py": "from api import C\nx = C()\nreveal_type(x.f())\n"}
        self.project(files, 'main.py:3:13: note: Revealed type is "int"\n', oracle=True)
        files["api.pyi"] += "class D(B, A): ...\n"
        self.project(files, unsupported=True, oracle=True, reference=(
            'api.pyi:6:1: error: Definition of "f" in base class "B" is incompatible '
            'with definition in base class "A"  [misc]\n'
            'main.py:3:13: note: Revealed type is "int"\n'))
        files["api.pyi"] = files["api.pyi"].split("class D")[0]
        files["main.py"] = """from api import A, B
def f(x: A | str) -> None:
    if isinstance(x, B):
        reveal_type(x)
"""
        self.project(files, unsupported=True)

    def test_stub_mro_conflicts_atomic(self):
        prefix = "class A: ...\nclass B: ...\n"
        for stub in (
            prefix + "class C(A, Missing): ...",
            prefix + "class C(A, C): ...",
            prefix + "class C(A, Later): ...\nclass Later: ...",
            prefix + "class C(A, int): ...",
            "from typing import TypedDict\nclass A: ...\nclass B(TypedDict):\n    x: int\nclass C(A, B): ...",
            prefix + "class C(A, B[int]): ...",
            prefix + "class C(A, metaclass=B): ...",
            prefix + "class X(A, B): ...\nclass Y(B, A): ...\nclass C(X, Y): ...",
            "from typing import final\nclass A: ...\n@final\nclass B: ...\nclass C(A, B): ...",
            "class A:\n    x: int\nclass B:\n    x: str\nclass C(A, B): ...",
            "class A:\n    x: int\nclass B:\n    def x(self) -> int: ...\nclass C(A, B): ...",
            "class A:\n    def f(self) -> str: ...\nclass B:\n    def f(self) -> int: ...\nclass C(A, B): ...",
            "class A: ...\nclass B:\n    def f(self) -> int: ...\nclass C(A, B):\n    def f(self) -> str: ...",
        ):
            with self.subTest(stub=stub):
                self.project({"api.pyi": stub + "\n", "main.py": "from api import C\n",
                              "first.py": "bad: int = 'x'\n"}, "", "first.py", "main.py",
                             unsupported=True)

    def test_disjoint_secondary_stub_base(self):
        files = {"api.pyi": """from typing_extensions import disjoint_base
class Mixin: ...
@disjoint_base
class A: ...
@disjoint_base
class B: ...
class Child(Mixin, A): ...
""", "main.py": """from api import Child, A, B
def f(x: Child | B) -> None:
    if isinstance(x, A):
        reveal_type(x)
    else:
        reveal_type(x)
class Bad(Child, B): pass
"""}
        self.project(files, """main.py:4:21: note: Revealed type is "api.Child"
main.py:6:21: note: Revealed type is "api.B"
main.py:7:1: error: Class "Bad" has incompatible disjoint bases  [misc]
""", oracle=True)
        files["api.pyi"] += "class Bad(Child, B): ...\n"
        files["main.py"] = "from api import Child\n"
        self.project(files, unsupported=True, oracle=True,
                     reference='api.pyi:8:1: error: Class "Bad" has incompatible disjoint bases  [misc]\n')

    def test_disjoint_stub_hierarchy(self):
        # Isolated stubs, not a replacement for a real typeshed dependency.
        api = """from typing_extensions import disjoint_base
@disjoint_base
class A: ...
class Child(A): ...
@disjoint_base
class B: ...
class Other(B): ...
"""
        source = """from api import A, B, Child, Other
def take(x: A) -> None: pass
def run(x: Child | Other) -> None:
    if isinstance(x, A):
        reveal_type(x)
        take(x)
    else:
        reveal_type(x)
        take(x)
    reveal_type(x)
class Bad(Child, Other): pass
class Reverse(B, A): pass
"""
        self.project({"api.pyi": api, "main.py": source}, """main.py:5:21: note: Revealed type is "api.Child"
main.py:8:21: note: Revealed type is "api.Other"
main.py:9:14: error: Argument 1 to "take" has incompatible type "Other"; expected "A"  [arg-type]
main.py:10:17: note: Revealed type is "api.Child | api.Other"
main.py:11:1: error: Class "Bad" has incompatible disjoint bases  [misc]
main.py:12:1: error: Class "Reverse" has incompatible disjoint bases  [misc]
""", oracle=True)
        dead = """from api import Child, B
def run(x: Child) -> None:
    if isinstance(x, B):
        reveal_type(x)
    reveal_type(x)
"""
        self.project({"api.pyi": api, "main.py": dead}, unsupported=True,
                     oracle=True, reference='main.py:5:17: note: Revealed type is "api.Child"\n')

    def test_nearest_disjoint_marker_through_reexports(self):
        files = {"api.pyi": """from typing_extensions import disjoint_base as layout
@layout
class A: ...
class Child(A): ...
class Sibling(A): ...
@layout
class B(A): ...
@layout
class C(A): ...
class Other(C): ...
class Derived(B): ...
""", "facade.pyi": """from api import Child as Child, Sibling as Sibling, B as B, Derived as Derived, Other as Other
"""}
        imports = "from facade import Child, Sibling, B, Derived, Other\n"
        source = imports + """class Local(Derived): pass
class Conflict(Local, Other):
    pass
def run(x: Derived | Other) -> None:
    if isinstance(x, B):
        reveal_type(x)
    else:
        reveal_type(x)
"""
        self.project({**files, "main.py": source}, """main.py:3:1: error: Class "Conflict" has incompatible disjoint bases  [misc]
main.py:7:21: note: Revealed type is "api.Derived"
main.py:9:21: note: Revealed type is "api.Other"
""", oracle=True)
        # Legal in mypy. No general multiple inheritance or intersection types.
        for bases in ("Child, Sibling", "Child, B", "B, Child"):
            with self.subTest(bases=bases):
                self.project({**files, "main.py": imports + f"class OK({bases}): pass\n"},
                             unsupported=True, oracle=True)
        for tail in (
            "class Bad(B, Other):\n    x: int\n",
            "class Bad(B, Other, Child): pass\n",
            "class Bad(B, Other): pass  # type: ignore[misc]\n",
            "class Bad(B, Other): pass\nBad()\n",
            "def f(x: Child | Sibling) -> None:\n    if isinstance(x, Sibling):\n        reveal_type(x)\n",
        ):
            self.project({**files, "main.py": imports + "bad: int = 'x'\n" + tail},
                         unsupported=True)

    def test_disjoint_guard_preserves_reexported_final_tuple(self):
        api = """from typing import final, type_check_only
from typing_extensions import disjoint_base
@disjoint_base
class Base: ...
class Leaf(Base): ...
@type_check_only
@final
class Pair(tuple[str, int]): ...
"""
        facade = "from api import Base as Base, Leaf as Leaf, Pair as Pair\n"
        source = """from facade import Base as Root, Leaf, Pair as Slot
def read(x: Leaf | Slot) -> int:
    if isinstance(x, Root):
        reveal_type(x)
        return 0
    reveal_type(x)
    return x[1]
class Bad(Slot): pass
"""
        self.project({"api.pyi": api, "facade.pyi": facade, "main.py": source},
                     'main.py:4:21: note: Revealed type is "api.Leaf"\n'
                     'main.py:6:17: note: Revealed type is "tuple[str, int, fallback=api.Pair]"\n'
                     'main.py:8:1: error: Cannot inherit from final class "Pair"  [misc]\n',
                     oracle=True)

    def test_disjoint_marker_binding(self):
        marker = "from typing_extensions import disjoint_base as layout\n"
        body = "@layout\nclass A: ...\n"
        source = "from api import A\nclass Child(A): pass\n"
        self.project({"main.py": source, "api.pyi": "from typing import final\n" +
                      marker + "@final\n" + body},
                     'main.py:2:1: error: Cannot inherit from final class "A"  [misc]\n',
                     oracle=True)
        for api in (
            body, body + marker, marker + "@layout\n" + body,
            marker + "layout: int\n" + body, marker + "@layout()\nclass A: ...\n",
            marker + "@layout\ndef A() -> None: ...\n",
            marker + "@layout\nclass A:\n    @classmethod()\n    def make(cls) -> int: ...\n",
            "from typing import disjoint_base as layout\n" + body,
        ):
            with self.subTest(api=api):
                self.project({"api.pyi": api, "main.py": source}, unsupported=True)
        self.project({"api.pyi": marker + body, "main.py": source,
                      "typing_extensions.pyi": "disjoint_base: int\n"}, unsupported=True)

    def test_source_class_factory_diagnostics(self):
        files = {"api.py": """from typing import Self
class Base:
    def __init__(self, n: int) -> None: pass
    @classmethod
    def make(cls, n: int) -> Self:
        return cls(n)
    @classmethod
    def other(cls, n: int) -> Base:
        return cls.make(n)
    @classmethod
    def wrong(cls) -> Self:
        return Base(1)
    @classmethod
    def bad(cls) -> int:
        value: int = "bad"
        return "bad"
    @classmethod
    def invalid(cls) -> Self:
        return cls("x")
""", "child.py": "from api import Base\nclass Child(Base): pass\n", "main.py": """from child import Child
class Leaf(Child): pass
a: Leaf = Leaf.make(1)
reveal_type(a.make(2))
reveal_type(Leaf.other(3))
Leaf.make("x")
Leaf.make()
"""}
        expected = """api.py:12:16: error: Incompatible return value type (got "Base", expected "Self")  [return-value]
api.py:15:22: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
api.py:16:16: error: Incompatible return value type (got "str", expected "int")  [return-value]
api.py:19:20: error: Argument 1 to "Base" has incompatible type "str"; expected "int"  [arg-type]
main.py:4:13: note: Revealed type is "main.Leaf"
main.py:5:13: note: Revealed type is "api.Base"
main.py:6:11: error: Argument 1 to "make" of "Base" has incompatible type "str"; expected "int"  [arg-type]
main.py:7:1: error: Missing positional argument "n" in call to "make" of "Base"  [call-arg]
"""
        self.project(files, expected, oracle=True)
        files["main.py"] += "factory = Leaf.make\n"
        self.project(files, unsupported=True, oracle=True, reference=expected)

    def test_inherited_source_factory_and_getter(self):
        base = """from typing import Self
class Base:
    @classmethod
    def make(cls) -> Self: return cls()
    @property
    def size(self) -> int: return 1
"""
        caller = """from api import Base
class Child(Base): pass
item = Child.make()
reveal_type(item)
reveal_type(item.size)
"""
        reveals = """main.py:4:13: note: Revealed type is "main.Child"
main.py:5:13: note: Revealed type is "int"
"""
        self.project({"api.py": base, "main.py": caller}, reveals, oracle=True)
        invalid = base.replace("import Self", "import Self, Literal").replace(
            "make(cls)", 'make(cls, mode: Literal["ok"] = "bad")')
        self.project({"api.py": invalid, "main.py": caller}, """api.py:4:41: error: Incompatible default for parameter "mode" (default has type "Literal['bad']", parameter has type "Literal['ok']")  [assignment]
""" + reveals, oracle=True)
        for extra in (
            "    def ordinary(self) -> int: return 1",
            "    @classmethod\n    def size(cls) -> int: return 1",
            "    @property\n    def make(self) -> int: return 1",
            "    @property\n    @classmethod\n    def both(cls) -> int: return 1",
        ):
            with self.subTest(extra=extra):
                self.project({"api.py": base + extra + "\n",
                              "main.py": "bad: str = 1\n" + caller}, unsupported=True)

    def test_source_class_factory_override(self):
        self.project({"api.py": """from typing import Self as Result
class Base:
    @classmethod
    def make(klass, n: int) -> Result: return klass()
""", "child.py": """from typing import Self
from api import Base
class Child(Base):
    @classmethod
    def make(cls, n: float = 0) -> Self: return cls()
    @classmethod
    def default(cls) -> Self: return cls.make()
""", "main.py": """import child
class Leaf(child.Child): pass
a: Leaf = Leaf.default()
b: child.Child = child.Child.make(n=1.5)
"""}, oracle=True)

    def test_source_class_factory_rejections(self):
        source = """from typing import Self
class Base:
    @classmethod
    def make(cls) -> Self: return cls()
"""
        self.project({"main.py": source + """class Child(Base):
    @classmethod
    def make(cls, n: int) -> Self: return cls()
"""}, unsupported=True, oracle=True, reference="""main.py:7:5: error: Signature of "make" incompatible with supertype "Base"  [override]
main.py:7:5: note:      Superclass:
main.py:7:5: note:          @classmethod
main.py:7:5: note:          def make(cls) -> Child
main.py:7:5: note:      Subclass:
main.py:7:5: note:          @classmethod
main.py:7:5: note:          def make(cls, n: int) -> Child
""")
        self.project({"main.py": source.replace("return cls()", "return cls")},
                     unsupported=True, oracle=True,
                     reference='main.py:4:35: error: Incompatible return value type (got "type[Self]", expected "Self")  [return-value]\n')
        self.project({"main.py": source.replace("return cls()", "...")},
                     "main.py:4:5: error: Missing return statement  [empty-body]\n", oracle=True)
        self.project({"main.py": source.replace(" return cls()", "\n        value = cls()\n        return value")},
                     unsupported=True, oracle=True)
        for body in ("cls = Base", "return cls.missing()", "return int(1)"):
            with self.subTest(body=body):
                self.project({"main.py": source.replace(" return cls()", "\n        " + body)},
                             unsupported=True)
        for other in ("builtins.pyi", "typing.pyi"):
            self.project({"main.py": source, other: "x: int\n"}, unsupported=True)
        for invalid in (
            source.replace("cls)", ")"), source.replace("cls)", "cls: int)"),
            source.replace("    @", "    classmethod: int\n    @"),
            source.replace("class Base", "classmethod: int\nclass Base"),
            source.replace("    @", "    Self: int\n    @"),
            source.replace("    @", "    @staticmethod\n    @"),
            source + "class Child(Base):\n    def make(self) -> Base: return Base()\n",
        ):
            with self.subTest(invalid=invalid):
                self.project({"main.py": invalid}, unsupported=True)

    def test_inherited_class_factories(self):
        files = {"api.pyi": """from typing import Self as Result
class Base:
    @classmethod
    def make(cls, n: int, /) -> Result: ...
    @classmethod
    def other(cls, *, label: str) -> Base: ...
""", "child.pyi": """from api import Base
class Child(Base): ...
""", "main.py": """import child
from child import Child as Alias
class Leaf(Alias): pass
a: Alias = child.Child.make(1)
b: Leaf = Leaf.make(2)
reveal_type(a.make(3))
reveal_type(b.make(4))
reveal_type(Leaf.other(label="ok"))
"""}
        self.project(files, """main.py:6:13: note: Revealed type is "child.Child"
main.py:7:13: note: Revealed type is "main.Leaf"
main.py:8:13: note: Revealed type is "api.Base"
""", oracle=True)
        files["main.py"] = """from child import Child
Child.make("x")
Child.make()
Child.make(n=2)
Child.other()
Child.other(label=1)
Child.make(1,2)
"""
        self.project(files, """main.py:2:12: error: Argument 1 to "make" of "Base" has incompatible type "str"; expected "int"  [arg-type]
main.py:3:1: error: Too few arguments for "make" of "Base"  [call-arg]
main.py:4:1: error: Unexpected keyword argument "n" for "make" of "Base"  [call-arg]
main.py:4:1: note: "make" defined in "api"
main.py:5:1: error: Missing named argument "label" for "other" of "Base"  [call-arg]
main.py:5:1: note: "other" defined in "api"
main.py:6:19: error: Argument "label" to "other" of "Base" has incompatible type "int"; expected "str"  [arg-type]
main.py:7:1: error: Too many arguments for "make" of "Base"  [call-arg]
""", oracle=True)
        files["main.py"] += "factory = Child.make\n"
        self.project(files, unsupported=True)

    def test_class_factory_override(self):
        files = {"api.pyi": """from typing_extensions import Self
class Parent:
    @classmethod
    def create(cls, value: int) -> Self: ...
class Child(Parent):
    @classmethod
    def create(cls, value: object = ...) -> Self: ...
class Leaf(Child): ...
""", "main.py": """from api import Leaf
reveal_type(Leaf.create())
leaf: Leaf = Leaf.create(value="ok")
"""}
        self.project(files, 'main.py:2:13: note: Revealed type is "api.Leaf"\n', oracle=True)

    def test_class_factory_boundaries(self):
        stub = """from typing import Self
class A:
    @classmethod
    def make(cls) -> Self: ...
"""
        caller = "from api import A\nA.make()\n"
        for invalid in (
            stub.replace("cls", ""), stub.replace("cls", "cls: int"),
            stub.replace("cls", "cls, x"), stub.replace("...", "pass"),
            stub.replace("    @", "    classmethod: int\n    @"),
            stub.replace("    @", "    Self: int\n    @"),
            stub.replace("class A", "classmethod: int\nclass A"),
            stub + "class B(A):\n    def make(self) -> B: ...\n",
            stub + "class B(A):\n    @classmethod\n    def make(cls, x: int) -> Self: ...\n",
        ):
            with self.subTest(invalid=invalid):
                self.project({"api.pyi": invalid, "main.py": caller}, unsupported=True)
        for other in ("builtins.pyi", "typing.pyi"):
            self.project({"api.pyi": stub, "main.py": caller, other: "x: int\n"}, unsupported=True)
        self.project({"api.pyi": """class A:
    @staticmethod
    def make() -> A: ...
""",
                      "main.py": caller}, unsupported=True, oracle=True)
        self.project({"api.pyi": stub, "main.py": caller + "factory = A.make\n"},
                     unsupported=True, oracle=True)

    def test_nested_imported_tuple_exit(self):
        source = """from lib import A, B
def run(x: A | str | None) -> None:
    if isinstance(x, (B, str)):
        if isinstance(x, str):
            return
        reveal_type(x)
    else:
        reveal_type(x)
    reveal_type(x)
"""
        self.project({"lib.py": "class A: pass\nclass B(A): pass\n", "main.py": source},
                     """main.py:6:21: note: Revealed type is "lib.B"
main.py:8:21: note: Revealed type is "lib.A | None"
main.py:9:17: note: Revealed type is "lib.A | None"
""", oracle=True)

    def test_imported_instance_arms(self):
        source = """from lib import A as Parent, B as Child
import lib as ns
def take(x: Child) -> None: pass
def run(x: Parent | str | None) -> None:
    if isinstance(x, (ns.B, str)):
        reveal_type(x)
        take(x)
    else:
        reveal_type(x)
        take(x)
    reveal_type(x)
def other(x: ns.B | int | None) -> None:
    if not isinstance(x, Parent):
        reveal_type(x)
    else:
        reveal_type(x)
def partial(x: Parent) -> None:
    if isinstance(x, Child):
        reveal_type(x)
        return
    reveal_type(x)
"""
        self.project({"lib.py": "class A: pass\nclass B(A): pass\n", "main.py": source},
                     """main.py:6:21: note: Revealed type is "lib.B | str"
main.py:7:14: error: Argument 1 to "take" has incompatible type "B | str"; expected "B"  [arg-type]
main.py:9:21: note: Revealed type is "lib.A | None"
main.py:10:14: error: Argument 1 to "take" has incompatible type "A | None"; expected "B"  [arg-type]
main.py:11:17: note: Revealed type is "lib.A | str | None"
main.py:14:21: note: Revealed type is "int | None"
main.py:16:21: note: Revealed type is "lib.B"
main.py:19:21: note: Revealed type is "lib.B"
main.py:21:17: note: Revealed type is "lib.A"
""", oracle=True)

    def test_reduced_writer_guard_with_resolved_standins(self):
        # Tomli-W writer:103 shape only. Separate from the intrinsic datetime test.
        source = """from calendar_types import date, datetime
def literal(obj: object) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float, date, datetime)):
        reveal_type(obj)
    else:
        reveal_type(obj)
"""
        for targets, result in [
            ("int, float, date, datetime", "int | float | calendar_types.date"),
            ("datetime, int, date", "int | calendar_types.date"),
        ]:
            with self.subTest(targets=targets):
                self.project({
                    "calendar_types.pyi": "class date: ...\nclass datetime(date): ...\n",
                    "main.py": source.replace("int, float, date, datetime", targets),
                }, f"""main.py:6:21: note: Revealed type is "{result}"
main.py:8:21: note: Revealed type is "object"
""", oracle=True)

    def test_imported_guard_declines_atomically(self):
        source = """from lib import B as Child
def run(x: object, Child: int) -> None:
    if isinstance(x, (str, Child)):
        reveal_type(x)
    else:
        reveal_type(x)
"""
        lib = "class B: pass\nvalue: int = 1\n"
        self.project({"lib.py": lib, "main.py": source}, unsupported=True,
                     oracle=True, reference="""main.py:3:22: error: Argument 2 to "isinstance" has incompatible type "tuple[type[str], int]"; expected "_ClassInfo"  [arg-type]
main.py:4:21: note: Revealed type is "str"
main.py:6:21: note: Revealed type is "object"
""")
        plain = source.replace(", Child: int", "")
        for case in (
            source, plain + "    Child = 1\n",
            plain.replace("str, Child", "Child, ns.B"),
            plain.replace("str, Child", "Child, ns.value"),
            plain.replace("str, Child", "Child, ns.Missing"),
            plain.replace("str, Child", "Child, (int, str)"),
            plain.replace("str, Child", "ns.B").replace("object", "object, ns: int"),
            plain.replace("str, Child", "Child").replace("object", "str"),
        ):
            with self.subTest(case=case):
                self.project({"lib.py": lib, "main.py": "import lib as ns\nbad: int = 'x'\n" + case},
                             unsupported=True)

    def test_checked_cli_paths(self):
        source = """import sys as runtime
from ops import total
def run(probe) -> None:
    if len(runtime.argv) != 2:
        print(total("short", 0))
        return
    try:
        n = float(runtime.argv[1])
        result = total(n, "parse")
    except ValueError:
        print(total("handler", 1))
        return
    print(f"{result:g}")
    probe.send(runtime, [total("nested", n)])
    value = probe.receive()
    assert value.text == "yes"
    total(n, "later")
if __name__ == "__main__":
    total("guard", 4)
"""
        errors = [(5, 21, 1), (9, 27, 2), (11, 21, 1), (14, 32, 1),
                  (17, 14, 2), (19, 11, 1)]
        expected = "".join(
            f'main.py:{row}:{col}: error: Argument {arg} to "total" has incompatible '
            'type "str"; expected "float"  [arg-type]\n'
            for row, col, arg in errors
        )
        api = "def total(x: float, y: float) -> float: return x + y"
        self.project({"main.py": source, "ops.py": api}, expected, oracle=True)

    def test_cli_success_paths_keep_precise_types(self):
        self.project({"main.py": """import sys
def parse() -> None:
    try:
        x = float(sys.argv[1])
    except ValueError:
        return
    try:
        y = x + 1
    except ValueError:
        print(x)
        return
    reveal_type(sys.argv)
    reveal_type(sys.argv[1])
    reveal_type(y)
"""}, 'main.py:12:17: note: Revealed type is "list[str]"\n'
      'main.py:13:17: note: Revealed type is "str"\n'
      'main.py:14:17: note: Revealed type is "float"\n', oracle=True)

    def test_sequence_bindings_across_handlers(self):
        self.project({"main.py": """def strict(xs: list[int]) -> None: pass
def use(xs: tuple | list, ys: list[int]) -> None:
    try:
        items = xs
    except TypeError:
        raise
    reveal_type(items)
    strict(items)
    try:
        values = ys
    except ValueError:
        values = ys
    reveal_type(values)
    strict(values)
"""}, """main.py:7:17: note: Revealed type is "tuple[Any, ...] | list[Any]"
main.py:8:12: error: Argument 1 to "strict" has incompatible type "tuple[Any, ...] | list[Any]"; expected "list[int]"  [arg-type]
main.py:13:17: note: Revealed type is "list[int]"
""", oracle=True)

    def test_try_continuations(self):
        self.project({"main.py": """def key(part: str) -> str:
    try:
        value = part
    except TypeError:
        raise TypeError("invalid key") from None
    reveal_type(value)
    return value
def either(n: int) -> int:
    try:
        value = n
    except LookupError:
        value = 0
    reveal_type(value)
    return value
def fallback(n: int) -> int:
    try:
        return n
    except IndexError:
        result = 0
    return result
def both(n: int) -> int:
    try:
        return n
    except RuntimeError:
        raise
"""}, 'main.py:6:17: note: Revealed type is "str"\n'
      'main.py:13:17: note: Revealed type is "int"\n', oracle=True)

    def test_try_errors(self):
        self.project({"main.py": """def take(n: int) -> int: return n
def check(n: int, s: str) -> int:
    try:
        take(s)
    except TypeError:
        n = s
        take(s)
    return s
def bad(s: str) -> int:
    try:
        return s
    except int:
        return s
def missing() -> int:
    try:
        return 1
    except Exception:
        pass
"""}, """main.py:4:14: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:6:13: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:7:14: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:8:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:11:16: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:12:12: error: Exception type must be derived from BaseException (or be a tuple of exception classes)  [misc]
main.py:13:16: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:14:1: error: Missing return statement  [return]
""", oracle=True)

    def test_try_unsupported_discards_reports(self):
        prefix = "bad: int = 'bad'\ndef run(n: int) -> None:\n    try:\n        "
        for case in (
            "pass\n    except Missing:\n        pass",
            "pass\n    except TypeError as err:\n        pass",
            "pass\n    except (TypeError, ValueError):\n        pass",
            "pass\n    except:\n        pass",
            "pass\n    except TypeError:\n        pass\n    finally:\n        pass",
            "pass\n    except TypeError:\n        pass\n    except Exception:\n        pass",
            "pass\n    except TypeError:\n        pass\n    TypeError = 1",
            "unknown()\n    except TypeError:\n        return",
            "pass\n    except TypeError:\n        unknown()",
            "pass\n    except TypeError:\n        raise TypeError() from n",
            "return\n    except TypeError:\n        return\n    print(n)",
            "x = n\n    except TypeError:\n        print(x)\n        return",
            "x = n\n    except TypeError:\n        x = 'text'",
            "pass\n    except TypeError:\n        x = n",
            "pass\n    except TypeError:",
        ):
            with self.subTest(case=case):
                self.project({"main.py": prefix + case}, unsupported=True)

    def test_cli_failures_discard_all_reports(self):
        prefix = """import sys
def run(probe) -> None:
    try:
        n = float(sys.argv[1])
"""
        handler = "    except ValueError:\n        return\n"
        for source in (
            prefix, prefix + handler.replace("return", "pass"),
            prefix + handler.replace("return", "print(n)\n        return"),
            prefix + handler + "        print(1)",
            prefix + handler + "    probe.send([unknown()])",
            prefix + handler + "    print(sys.path)",
            prefix + handler + "    print(sys.argv['index'])",
            prefix + handler + "    print(n + 'oops')",
            prefix.replace("probe", "ValueError") + handler,
            prefix.replace("probe", "sys") + handler,
            prefix.replace("probe", "probe: int") + handler + "    probe.send()",
            prefix.replace("probe", "probe: int") + handler + "    print(probe.text)",
            "if __name__ == '__main__':\n    unknown()",
            "__name__ = 'other'\nif __name__ == '__main__':\n    pass",
            "def run(probe):\n    probe.send()",
        ):
            with self.subTest(source=source):
                self.project({"first.py": "x: int = 'bad'", "main.py": source},
                             "", "first.py", "main.py", unsupported=True)

    def test_dynamic_receivers_and_sys_shadowing(self):
        for source in (
            "def f(p) -> None:\n    x: int = 1\n    x = p.value\n    x.send()",
            "def f(p) -> None:\n    x: int = 1\n    x = p.value\n    y: str = x",
            "from typing import Any\ndef f(p: Any) -> None:\n    p.send()",
            "def f(p) -> None:\n    p.send([missing])",
            "def f(p) -> None:\n    p.send(unknown.member())",
            "def f(p) -> None:\n    p.send(type(missing()).__name__)",
            "import sys as cli\ndef f(cli) -> None:\n    cli.argv()",
            "import sys\ndef f(sys) -> None:\n    print(sys.argv)",
            "import sys\ndef f(p, sys: int) -> None:\n    p.send(sys)",
        ):
            with self.subTest(source=source):
                self.project({"main.py": "bad: int = 'oops'\n" + source}, unsupported=True)
        for path in ("sys.py", "sys.pyi", "sys/__init__.py"):
            with self.subTest(path=path):
                self.project({"main.py": "import sys as cli\nprint(cli.argv)",
                              path: "argv: str = 'local'"}, unsupported=True)

    @unittest.skipUnless(os.getenv("TOMLI_W_ROOT"), "requires pinned Tomli-W checkout")
    def test_recursive_writer_slice(self):
        from hashlib import sha256
        from probe_callers import CALLERS, STUBS, diagnostic

        root = Path(os.environ["TOMLI_W_ROOT"])
        writer = "tomli_w/_writer.py"
        paths = (*CALLERS, "tests/__init__.py", "src/tomli_w/__init__.py", "src/" + writer)
        inputs = {path.removeprefix("src/"): (root / path).read_bytes() for path in paths}
        self.assertEqual(sha256(b"".join(inputs.values())).hexdigest(),
                         "9bf5d272097bf488a89f26f6f3915e520d636ff4b32dd5b70bf067d5ea66041f")
        files = STUBS | {path: data.decode() for path, data in inputs.items()}
        # Keep Context through the recursive generator verbatim; stand in for the helpers.
        source = files[writer]
        core = source[source.index("class Context:"):source.index("def format_literal(")]
        clean = ("from collections.abc import Generator, Mapping\nfrom typing import Any, Final, IO\n\n"
                 + core + """def is_aot(obj: Any) -> bool:
    return False
def is_suitable_inline_table(obj: Mapping, ctx: Context) -> bool:
    return False
def format_key_part(part: str) -> str:
    return part
def format_literal(obj: object, ctx: Context, *, nest_level: int = 0) -> str:
    return ""
""")
        start, end = clean.index("def dumps("), clean.index("def gen_table_chunks(")
        broken = clean[:start] + clean[start:end].replace("indent", "indent_width") + clean[end:]
        invalid = diagnostic(CALLERS[0], 22)
        style = diagnostic(CALLERS[1], 280) + diagnostic(CALLERS[1], 293)
        for callers, errors in ((CALLERS, style + invalid), (CALLERS[::-1], invalid + style)):
            for text, expected in ((clean, ""), (broken, errors), (clean, "")):
                files[writer] = text
                self.project(files, expected, "--check-untyped-defs", *callers, oracle=True)
        files[writer] = clean.replace("name=display_name", "name=1")
        self.project(files, f'{writer}:68:50: error: Argument "name" to "gen_table_chunks" has '
                     'incompatible type "int"; expected "str"  [arg-type]\n',
                     "--check-untyped-defs", *CALLERS, oracle=True)
        files[writer] += "\nint(1)\n"
        self.project(files, "", "--check-untyped-defs", *CALLERS, unsupported=True)

    def test_inferred_dictionary_through_reexport(self):
        # Isolated caller with Tomli-W's argument and call coordinates, not a project check.
        caller = "tests/test_style.py"
        files = {
            "tests/__init__.py": "",
            caller: (
                "import tomli_w\n" + "\n" * 275
                + "def test_array_indent_override():\n"
                '    data = {"k0": ["v1", "v2", ["v3", "v4"]]}\n'
                "    assert (\n"
                "        tomli_w.dumps(data, indent=2)\n"
                "        == 'formatted'\n"
                "    )\n" + "\n" * 9
                + "    assert (\n"
                "        tomli_w.dumps(data, indent=0)\n"
                "        == 'compact'\n"
                "    )\n"
            ),
            "tomli_w/__init__.py": 'from ._writer import dumps\n__all__ = ["dumps"]\n',
        }
        renamed = "".join(
            f'{caller}:{row}:9: error: Unexpected keyword argument "indent" for "dumps"  [call-arg]\n'
            f'{caller}:{row}:9: note: "dumps" defined in "tomli_w._writer"\n'
            for row in (280, 293)
        )
        wrong_value = "".join(
            f'{caller}:{row}:23: error: Argument 1 to "dumps" has incompatible type '
            '"dict[str, list[Sequence[str]]]"; expected "Mapping[str, int]"  [arg-type]\n'
            for row in (280, 293)
        )
        for value, name, expected in (
            ("Any", "indent", ""), ("Any", "indent_width", renamed),
            ("int", "indent", wrong_value),
        ):
            files["tomli_w/_writer.py"] = (
                "from typing import Mapping, Any\n"
                f"def dumps(obj: Mapping[str, {value}], /, *, {name}: int = 4) -> str:\n"
                "    return ''\n"
            )
            self.project(files, expected, "--check-untyped-defs", caller, oracle=True)
        self.project(files, "", caller, unsupported=True)

    def test_signed_keyword_through_reexport(self):
        # Tomli-W tests/test_invalid.py:22, isolated from the pytest context manager.
        caller = "tests/test_invalid.py"
        files = {
            "tests/__init__.py": "",
            caller: (
                "import tomli_w\n" + "\n" * 18
                + "def test_negative_indent():\n\n"
                '        tomli_w.dumps({"k": "v"}, indent=-1)\n'
            ),
            "tomli_w/__init__.py": 'from ._writer import dumps\n__all__ = ["dumps"]\n',
        }
        renamed = (
            f'{caller}:22:9: error: Unexpected keyword argument "indent" for "dumps"  [call-arg]\n'
            f'{caller}:22:9: note: "dumps" defined in "tomli_w._writer"\n'
        )
        wrong_type = (
            f'{caller}:22:42: error: Argument "indent" to "dumps" has incompatible type '
            '"int"; expected "str"  [arg-type]\n'
        )
        for param, expected in (
            ("indent: int = 4", ""),
            ("indent_width: int = 4", renamed),
            ("indent: str = '4'", wrong_type),
        ):
            files["tomli_w/_writer.py"] = (
                f"def dumps(data: dict[str, object], *, {param}) -> str:\n"
                "    return ''\n"
            )
            self.project(files, expected, "--check-untyped-defs", caller, oracle=True)

    def test_guarded_reexport_preserves_container_and_union_signature(self):
        files = {
            "api.py": (
                "from typing import TYPE_CHECKING\n"
                "if TYPE_CHECKING:\n"
                "    from core import pack\n"
                '__all__ = ["pack"]\n'
            ),
            "core.py": (
                "def pack(xs: list[int], limit: int | None = None) -> list[int]:\n"
                "    return xs\n"
            ),
            "main.py": "from api import *\nreveal_type(pack([1], None))\n",
        }
        self.project(files, 'main.py:2:13: note: Revealed type is "list[int]"\n', oracle=True)
        files["main.py"] = 'from api import *\npack(["bad"], None)\n'
        self.project(
            files,
            'main.py:2:7: error: List item 0 has incompatible type "str"; '
            'expected "int"  [list-item]\n',
            oracle=True,
        )

    def test_rename_through_package_reexport(self):
        files = {
            "paint/__init__.py": "from .core import draw\n",
            "main.py": (
                "import paint\nfrom paint import draw as render\n"
                'x: str = paint.draw("x", width=1)\n'
                'render(\n    "y",\n    width=2,\n    border=True,\n)\n'
                'paint.draw("z")\n'
            ),
        }
        errors = "".join(
            f'main.py:{loc}: error: Unexpected keyword argument "width" for "draw"  [call-arg]\n'
            f'main.py:{loc}: note: "draw" defined in "paint.core"\n'
            for loc in ("3:10", "4:1")
        )
        for parameter, output in (("width", ""), ("thickness", errors), ("width", "")):
            files["paint/core.py"] = (
                f"def draw(data: str, /, *, border: bool = False, {parameter}: int = 4) -> str:\n"
                "    return data\n"
            )
            self.project(files, output, oracle=True)

    def test_explicit_exports_keep_original_signature(self):
        files = {
            "paint/api.py": "from .core import draw as emit\n__all__ = ['emit']\n",
            "main.py": (
                "import paint\nfrom paint import render as run\nfrom paint import *\n"
                "x: str = render(width=1)\nrun(width=2)\npaint.render(width=3)\n"
            ),
        }
        errors = "".join(
            f'main.py:{loc}: error: Unexpected keyword argument "width" for "draw"  [call-arg]\n'
            f'main.py:{loc}: note: "draw" defined in "paint.core"\n'
            for loc in ("4:10", "5:1", "6:1")
        )
        for suffix, declaration in (("py", "(\n    'render',\n)"), ("pyi", '["render",]')):
            init = f"paint/__init__.{suffix}"
            files[init] = f"__all__ = {declaration}\nfrom .api import emit as render\n"
            for param, output in (("width", ""), ("thickness", errors), ("width", "")):
                files["paint/core.py"] = f"def draw(*, {param}: int = 1) -> str: return 'ok'\n"
                self.project(files, output, oracle=True)
            del files[init]

    def test_wildcard_filters_without_inventing_names(self):
        self.project(
            {
                "api.py": (
                    "def _send() -> None: pass\ndef hidden() -> None: pass\n"
                    "__all__ = ('_send', 'missing')\n"
                ),
                "main.py": (
                    "from api import *\nfrom api import hidden as direct\n"
                    "_send()\ndirect()\nhidden()\nmissing()\n"
                ),
            },
            'main.py:5:1: error: Name "hidden" is not defined  [name-defined]\n'
            'main.py:6:1: error: Name "missing" is not defined  [name-defined]\n',
            oracle=True,
        )
        for empty in ("()", "[]"):
            self.project(
                {
                    "api.py": f"x: int = 1\n__all__ = {empty}\n",
                    "main.py": "from api import *\nreveal_type(x)\n",
                },
                'main.py:2:13: error: Name "x" is not defined  [name-defined]\n'
                'main.py:2:13: note: Revealed type is "Any"\n',
                oracle=True,
            )

    def test_missing_and_private_exports(self):
        self.project(
            {
                "pkg/core.py": "def send() -> None: pass\n",
                "pkg/__init__.pyi": "from .core import send\n__all__ = ['missing']\n",
                "main.py": "from pkg import missing\nfrom pkg import send\nimport pkg\npkg.send()\n",
            },
            'main.py:1:1: error: Module "pkg" has no attribute "missing"  [attr-defined]\n'
            'main.py:2:1: error: Module "pkg" does not explicitly export attribute "send"  [attr-defined]\n'
            'main.py:4:1: error: Module "pkg" does not explicitly export attribute "send"  [attr-defined]\n',
            oracle=True,
        )

    def test_checked_source_star_order(self):
        files = {"north.py": "tag = 'abc'\n_private = 9", "south.py": "tag = 2"}
        prefix = "from north import *\nfrom south import *\n"
        self.project({**files, "main.py": prefix + "tag = 3\nreveal_type(tag)\n"},
                     'main.py:2:1: error: Incompatible import of "tag" (imported name has type "int", local name has type "str")  [assignment]\n'
                     'main.py:3:7: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n'
                     'main.py:4:13: note: Revealed type is "str"\n',
                     oracle=True)
        self.project({"api.py": "x = 1", "main.py": "from api import *"}, oracle=True)
        self.project({**files, "south.py": "tag = 'xyz'", "main.py": prefix}, oracle=True)
        for source in ["tag = 2\n" + prefix, prefix + "unknown()", prefix + "reveal_type(tag)\ntag = 3"]:
            self.project({**files, "main.py": source}, unsupported=True)
        self.project({"north.py": "a = 1\nb = 2", "south.py": "a = ''\nb = ''",
                      "main.py": prefix}, unsupported=True)

    def test_checked_forwarding_identity(self):
        files = {"leaf.py": "count = 1\ndef read() -> int: return 1\nclass Record: pass",
                 "left.py": "from leaf import count as size, read, Record",
                 "right.py": "from leaf import count as size, read, Record"}
        for names in ["*", "size, read, Record"]:
            source = f"from left import {names}\nfrom right import {names}\nreveal_type(size)\n"
            self.project({**files, "main.py": source},
                         'main.py:3:13: note: Revealed type is "int"\n', oracle=True)
            self.project({**files, "main.py": source, "leaf.py": files["leaf.py"] + "\nunknown()"},
                         unsupported=True)
        self.project({**files, "main.py": source, "right.py": files["right.py"] + "\nsize = 2"},
                     unsupported=True)

    def test_unsupported_exports_abort_project(self):
        for body in (
            "names = 'x'\n__all__ = names", "__all__ = ('x')", "__all__ = [1]",
            "__all__ = [x]", "__all__ = ['x'] + ['y']", "__all__ = ['not valid']",
            "__all__ = []\n__all__.append('x')", "__all__ = []\n__all__ = ()",
            "if bool():\n    __all__ = ['x']", "__all__ = []\nreveal_type(__all__)",
        ):
            with self.subTest(body=body):
                self.project(
                    {"main.py": "import api\n", "api.py": "x: int = 'bad'\n" + body},
                    unsupported=True,
                )
        self.project({"api.py": "x = 1\nif bool():\n    y = 2", "main.py": "from api import *"}, unsupported=True)
        self.project(
            {"api.py": "count = 1\n__all__ = ['count']", "main.py": "from api import counts"},
            unsupported=True,
        )

    def test_keyword_binding_from_stub(self):
        self.project(
            {
                "api.pyi": "def send(message: str, retries: int = ..., *, secure: bool) -> None: ...\n",
                "main.py": (
                    "from api import send\n"
                    'send(secure=True, message="ok")\n'
                    'send("ok", secure=1)\n'
                    'send("ok")\n'
                    'send("ok", message="duplicate", secure=True)\n'
                    'send("ok", 1, True)\n'
                    'send("ok", secure=True, retired=False) # type: ignore[call-arg]\n'
                ),
            },
            'main.py:3:19: error: Argument "secure" to "send" has incompatible type "int"; expected "bool"  [arg-type]\n'
            'main.py:4:1: error: Missing named argument "secure" for "send"  [call-arg]\n'
            'main.py:4:1: note: "send" defined in "api"\n'
            'main.py:5:1: error: "send" gets multiple values for keyword argument "message"  [misc]\n'
            'main.py:6:1: error: Too many positional arguments for "send"  [misc]\n',
            oracle=True,
        )

    def test_legacy_positional_only_and_dunder_names(self):
        self.project(
            {
                "main.py": (
                    "def consume(__item: int, __tag__: str) -> None: pass\n"
                    'consume(1, __tag__="a")\n'
                    'consume(__item=1, __tag__="a")\n'
                    'consume(__tag__="a")\n'
                    "def other(__data: int, /) -> None: pass\n"
                    "other(2)\nother()\n"
                ),
            },
            'main.py:3:1: error: Unexpected keyword argument "__item" for "consume"  [call-arg]\n'
            'main.py:4:1: error: Too few arguments for "consume"  [call-arg]\n'
            'main.py:7:1: error: Too few arguments for "other"  [call-arg]\n',
            oracle=True,
        )

    def test_keyword_suggestions_rank_types_then_spelling(self):
        self.project(
            {
                "main.py": (
                    "def choose(*, bells: int, balls: float, bulls: object, bills: int) -> None: pass\n"
                    "choose(bolls=1)\n"
                    "def send(*, address: int) -> None: pass\n"
                    "send(adress='bad')\n"
                    "def pick(*, colour: int, colors: str) -> None: pass\n"
                    "pick(color=1)\n"
                    "def label(code: int, /, *, mode: int = 0) -> None: pass\n"
                    "label(1, code=2)\n"
                ),
            },
            'main.py:2:1: error: Unexpected keyword argument "bolls" for "choose"; did you mean "balls", "bells", or "bills"?  [call-arg]\n'
            'main.py:4:1: error: Unexpected keyword argument "adress" for "send"; did you mean "address"?  [call-arg]\n'
            'main.py:6:1: error: Unexpected keyword argument "color" for "pick"; did you mean "colour"?  [call-arg]\n'
            'main.py:8:1: error: Unexpected keyword argument "code" for "label"  [call-arg]\n',
            oracle=True,
        )

    def test_required_parameter_rename(self):
        files = {
            "api.py": "def emit(payload: str) -> None: pass",
            "main.py": 'from api import emit\nemit(text="hello")\n',
        }
        self.project(
            files,
            'main.py:2:1: error: Unexpected keyword argument "text" for "emit"  [call-arg]\n'
            'main.py:2:1: note: "emit" defined in "api"\n',
            oracle=True,
        )

    def test_variadic_binding(self):
        self.project({"main.py": """def f(x:int, /,*a: int, flag:bool, **k:str)->None:
    reveal_type(a)
    reveal_type(k)
f(1,2,"x",flag=1,x=2,a=3,k=4)
f(1)
f(x=1,flag=True)
def g(**k:str)->None: pass
g(1)
def h(*a:int)->None: pass
h(a=1)
f(1, flag=True)
f(1, 2, 3, flag=True, a="ok", x="ok")
"""}, """main.py:2:17: note: Revealed type is "tuple[int, ...]"
main.py:3:17: note: Revealed type is "dict[str, str]"
main.py:4:7: error: Argument 3 to "f" has incompatible type "str"; expected "int"  [arg-type]
main.py:4:16: error: Argument "flag" to "f" has incompatible type "int"; expected "bool"  [arg-type]
main.py:4:20: error: Argument "x" to "f" has incompatible type "int"; expected "str"  [arg-type]
main.py:4:24: error: Argument "a" to "f" has incompatible type "int"; expected "str"  [arg-type]
main.py:4:28: error: Argument "k" to "f" has incompatible type "int"; expected "str"  [arg-type]
main.py:5:1: error: Missing named argument "flag" for "f"  [call-arg]
main.py:6:1: error: Too few arguments for "f"  [call-arg]
main.py:6:5: error: Argument "x" to "f" has incompatible type "int"; expected "str"  [arg-type]
main.py:8:1: error: Too many arguments for "g"  [call-arg]
main.py:10:1: error: Unexpected keyword argument "a" for "h"  [call-arg]
""", oracle=True)

    def test_duplicate_fixed_slot_still_checks_type(self):
        self.project({"main.py": """def f(x: int, *args: str, **kw: str) -> None: pass
f(1, x="bad")  # type: ignore[misc]
def g(*, flag: bool, **kw: int) -> None: pass
g(True, flag=1)
"""}, """main.py:2:8: error: Argument "x" to "f" has incompatible type "str"; expected "int"  [arg-type]
main.py:2:8: note: Error code "arg-type" not covered by "type: ignore" comment
main.py:4:1: error: "g" gets multiple values for keyword argument "flag"  [misc]
main.py:4:14: error: Argument "flag" to "g" has incompatible type "int"; expected "bool"  [arg-type]
""", oracle=True)

    def test_variadic_exports(self):
        caller = """from api import fun as send, A
send()
send(2, x=3)
send(2, "bad", y=3)
v = A()
v.f(2,3,label=4)
reveal_type(v.f(1, label="ok"))
"""
        for ext, body in (("py", "return a[0]"), ("pyi", "...")):
            api = f"""def fun(x: int = 0, *a: int, **k: str) -> int: {body}
class A:
    def f(self, *a: int, **kw: str) -> int: {body}
"""
            with self.subTest(ext=ext):
                self.project({"main.py": caller, f"api.{ext}": api}, """main.py:3:1: error: "fun" gets multiple values for keyword argument "x"  [misc]
main.py:4:9: error: Argument 2 to "fun" has incompatible type "str"; expected "int"  [arg-type]
main.py:4:18: error: Argument "y" to "fun" has incompatible type "int"; expected "str"  [arg-type]
main.py:6:15: error: Argument "label" to "f" of "A" has incompatible type "int"; expected "str"  [arg-type]
main.py:7:13: note: Revealed type is "int"
""", oracle=True)

    def test_variadic_body_and_context(self):
        self.project({"main.py": """def get(**kw: str) -> int:
    return kw["id"]
def take(*xs: list[int], **opts: list[str]) -> None: pass
take([], [1], a=[], b=["s"])
"""}, 'main.py:2:12: error: Incompatible return value type (got "str", expected "int")  [return-value]\n', oracle=True)

    def test_variadic_constructor(self):
        self.project({"main.py": """class A:
    def __init__(self, *xs: int, **kw: str) -> None:
        self.xs = xs
        self.kw = kw
v = A(1, 2, a="ok")
reveal_type(v.xs)
reveal_type(v.kw)
A("bad", b=2)
"""}, """main.py:6:13: note: Revealed type is "tuple[int, ...]"
main.py:7:13: note: Revealed type is "dict[str, str]"
main.py:8:3: error: Argument 1 to "A" has incompatible type "str"; expected "int"  [arg-type]
main.py:8:12: error: Argument "b" to "A" has incompatible type "int"; expected "str"  [arg-type]
""", oracle=True)

    def test_variadic_atomic_failure(self):
        prefix = """def f(*xs: int, **kw: str) -> None: pass
reveal_type(1)
f("bad")
"""
        for tail in ("def forward(*xs: int) -> None: f(*xs)",
                     "def forward(**kw: str) -> None: f(**kw)",
                     "f(*(1, 2))", 'f(**{"k": "v"})', "f(a=1, a=2)",
                     "def g(*a, *b): pass", "def g(**kw, x): pass",
                     "def g(*, **kw): pass", "def g(*a=1): pass",
                     "def g(* *kw): pass", "def g(**kw: Missing): pass",
                     "from typing import Callable\ncb: Callable[[int], None] = f"):
            with self.subTest(tail=tail):
                self.project({"main.py": prefix + tail}, unsupported=True)

        for expansion in ("*xs", "**kw"):
            self.project({
                "first.py": prefix,
                "api.pyi": "def f(*xs: int, **kw: str) -> None: ...",
                "main.py": f"from api import f\ndef forward(*xs: int, **kw: str) -> None: f({expansion})",
            }, "", "first.py", "main.py", unsupported=True)

    def test_unsupported_after_keyword_error_discards_notes(self):
        for call in ("f(**opts)", "f(*args)", "f(x=1, x=2)", "f(x=1, 2)", "f(x=unknown())"):
            with self.subTest(call=call):
                self.project(
                    {
                        "api.py": "def f(x: int) -> None: pass",
                        "main.py": f"from api import f\nf(old=1)\n{call}\n",
                    },
                    unsupported=True,
                )

    def test_postponed_signature_uses_later_import(self):
        self.project(
            {
                "models.py": "class Item: pass",
                "api.py": (
                    "from __future__ import annotations\n"
                    "def echo(x: t.Item) -> 't.Item': return x\n"
                    "import models as t\n"
                ),
                "main.py": "import api\nreveal_type(api.echo(1))",
            },
            'main.py:2:13: note: Revealed type is "models.Item"\n'
            'main.py:2:22: error: Argument 1 to "echo" has incompatible type "int"; expected "Item"  [arg-type]\n',
        )

    guarded_types = (
        "from __future__ import annotations\n"
        "TYPE_CHECKING = False\n"
        "if TYPE_CHECKING:\n"
        "    from typing import IO, Any, Final\n"
    )

    def test_guarded_dynamic_and_text_write(self):
        self.project(
            {
                "main.py": (
                    "from typing import TYPE_CHECKING as TC\n"
                    "if TC:\n"
                    "    from typing import (IO, Any, Final,)\n"
                    "def send(out: IO[str], data: Any) -> int:\n"
                    "    text: Final[str] = data\n"
                    "    reveal_type(data)\n"
                    "    reveal_type(out)\n"
                    "    return out.write(text)\n"
                ),
            },
            'main.py:6:17: note: Revealed type is "Any"\n'
            'main.py:7:17: note: Revealed type is "typing.IO[str]"\n',
            oracle=True,
        )

    def test_guarded_product_export(self):
        library = self.guarded_types + """class Layout:
    def __init__(self, enabled: bool, width: int):
        if width < 0:
            raise ValueError("negative width")
        self.enabled: Final = enabled
        self.cache: Final[dict[int, str]] = {}
        self.padding: Final = " " * width
"""
        main = "from layout import Layout\nx = Layout(True, 3)\nreveal_type(x.padding)\n"
        self.project(
            {"layout.py": library, "main.py": main},
            'main.py:3:13: note: Revealed type is "str"\n',
            oracle=True,
        )
        self.project({"layout.py": library + "        unknown()\n", "main.py": main}, unsupported=True)

    def test_guarded_stream_and_final_fields(self):
        library = self.guarded_types + (
            "class Packet:\n"
            "    def __init__(self, payload: bytes) -> None:\n"
            "        self.payload: Final = payload\n"
            "        self.labels: Final[dict[int, str]] = {}\n"
            "def emit(out: IO[bytes], packet: Packet) -> int:\n"
            "    count: Final[int] = out.write(packet.payload)\n"
            "    return count\n"
            "def convert(value: Any) -> bytes: return value\n"
        )
        caller = self.guarded_types + (
            "import lib\n"
            "def send(out: IO[bytes], value: str) -> int:\n"
            "    packet = lib.Packet(lib.convert(value))\n"
            "    return lib.emit(out, packet)\n"
        )
        self.project({"lib.py": library, "main.py": caller}, oracle=True)
        self.project(
            {"lib.py": library, "main.py": caller.replace("IO[bytes]", "IO[str]")},
            'main.py:8:21: error: Argument 1 to "emit" has incompatible type "IO[str]"; expected "IO[bytes]"  [arg-type]\n',
            oracle=True,
        )

    def test_guarded_final_keeps_original_name_across_imports(self):
        self.project(
            {
                "lib.py": self.guarded_types + "LIMIT: Final[int] = 1\n",
                "main.py": (
                    "import lib\n"
                    "from lib import LIMIT as value\n"
                    "value = 2\n"
                    "lib.LIMIT = 2\n"
                ),
            },
            'main.py:3:1: error: Cannot assign to final name "LIMIT"  [misc]\n'
            'main.py:4:1: error: Cannot assign to final name "LIMIT"  [misc]\n',
            oracle=True,
        )

    def test_guarded_body_errors(self):
        source = self.guarded_types + (
            "class Record:\n"
            "    def __init__(self, label: str) -> None:\n"
            "        self.label: Final = label\n"
            "        self.label = label\n"
            "        self.count: Final[int] = label\n"
            "def check(stream: IO[str], other: IO[bytes], raw: bytes) -> IO[str]:\n"
            "    size: Final[int] = 1\n"
            "    size = 2\n"
            "    stream.write(raw)\n"
            "    other.write('wrong')\n"
            "    return other\n"
        )
        self.project(
            {"main.py": source},
            'main.py:8:9: error: Cannot assign to final attribute "label"  [misc]\n'
            'main.py:9:34: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
            'main.py:12:5: error: Cannot assign to final name "size"  [misc]\n'
            'main.py:13:18: error: Argument 1 to "write" of "IO" has incompatible type "bytes"; expected "str"  [arg-type]\n'
            'main.py:14:5: error: No overload variant of "write" of "IO" matches argument type "str"  [call-overload]\n'
            'main.py:14:5: note: Possible overload variants:\n'
            'main.py:14:5: note:     def write(self, Buffer, /) -> int\n'
            'main.py:14:5: note:     def write(self, bytes, /) -> int\n'
            'main.py:15:12: error: Incompatible return value type (got "IO[bytes]", expected "IO[str]")  [return-value]\n',
            oracle=True,
        )
        self.project({"main.py": source + "unknown()\n"}, unsupported=True)

    def test_guarded_annotation_boundaries(self):
        for body in (
            "def f(x: IO) -> None: pass",
            "def f(x: IO[Any]) -> None: pass",
            "def f(x: IO[int]) -> None: pass",
            "def f(x: IO[str, bytes]) -> None: pass",
            "def f(x: Final[str]) -> None: pass",
            "def f(x: IO[str]) -> str: return x.read()",
            "def f(x: IO[bytes], data: Any) -> int: return x.write(data)",
            "def f(bytes: int) -> None:\n    x: IO[bytes]",
            "x: Final[int]",
            "x: Final[Final[int]] = 1",
            "IO = 1",
            "class Final: pass",
            "def f(Any: int) -> None: pass",
            "from typing import IO",
            "from typing import Final as F",
        ):
            with self.subTest(body=body):
                self.project({"main.py": self.guarded_types + body}, unsupported=True)
        self.project({"main.py": "def f(stream: IO[str]) -> None: pass"}, unsupported=True)
        self.project(
            {"typing.py": "IO = 1", "main.py": self.guarded_types + "x: Any = 1"},
            unsupported=True,
        )

    def test_typing_guard_preserves_imported_identity(self):
        for binding, guard in (
            ("TYPE_CHECKING = False", "TYPE_CHECKING"),
            ("from typing import TYPE_CHECKING", "TYPE_CHECKING"),
            ("from typing import (Any, TYPE_CHECKING as TC,)", "TC"),
            ("import typing", "typing.TYPE_CHECKING"),
            ("import typing as t", "t.TYPE_CHECKING"),
        ):
            with self.subTest(binding=binding):
                files = {
                    "pkg/__init__.py": "",
                    "pkg/models.py": "class Item: pass",
                    "pkg/api.py": (
                        "from __future__ import annotations\n"
                        f"{binding}\n"
                        "def echo(x: Model) -> 'm.Item': return x\n"
                        f"if {guard}:\n"
                        "    from .models import Item as Model\n"
                        "    import pkg.models as m\n"
                    ),
                    "main.py": (
                        "from pkg.api import echo\n"
                        "from pkg.models import Item\n"
                        "ok: Item = echo(Item())\n"
                    ),
                }
                self.project(files, oracle=True)
                files["main.py"] += "echo(1)\nbad: str = echo(Item())\n"
                self.project(
                    files,
                    'main.py:4:6: error: Argument 1 to "echo" has incompatible type "int"; expected "Item"  [arg-type]\n'
                    'main.py:5:12: error: Incompatible types in assignment (expression has type "Item", variable has type "str")  [assignment]\n',
                    oracle=True,
                )

    def test_mapping_requires_standard_imports(self):
        source = (
            "from collections.abc import Mapping\n"
            "from typing import Any\n"
            "def view(data: Mapping[str, Any]) -> int:\n    return len(data)\n"
        )
        for path in ("collections.py", "collections/__init__.pyi", "typing.py"):
            with self.subTest(path=path):
                self.project({"main.py": source, path: "pass"}, unsupported=True)

    def test_guard_alias_shadowed_by_parameter(self):
        self.project(
            {
                "models.py": "class Item: pass",
                "main.py": (
                    "from typing import TYPE_CHECKING as TC\n"
                    "if TC:\n    from models import Item\n"
                    "def f(TC: int) -> 'Item': return TC\n"
                ),
            },
            'main.py:4:34: error: Incompatible return value type (got "int", expected "Item")  [return-value]\n',
            oracle=True,
        )

    def test_guarded_private_import_location(self):
        self.project(
            {
                "models.pyi": "class Item: ...",
                "lib.pyi": "from models import Item",
                "main.py": (
                    "from typing import TYPE_CHECKING\n"
                    "if TYPE_CHECKING:\n    from lib import Item\n"
                ),
            },
            'main.py:3:5: error: Module "lib" does not explicitly export attribute "Item"  [attr-defined]\n',
            oracle=True,
        )

    def test_local_guard_requires_a_unique_module_sentinel(self):
        guard = "TYPE_CHECKING = False\nif TYPE_CHECKING:\n    from models import Item\n"
        for source in (
            "from flags import TYPE_CHECKING\n" + guard,
            "from typing import TYPE_CHECKING\n" + guard,
            "class TYPE_CHECKING: pass\n" + guard,
            "TYPE_CHECKING = True\n" + guard,
            guard + "(TYPE_CHECKING) = True",
            guard + "from flags import TYPE_CHECKING",
            guard + "else:\n    import flags",
            guard + "    x = 1",
            guard + "reveal_type(TYPE_CHECKING)",
            "TYPE_CHECKING = bool()\nif TYPE_CHECKING:\n    import models",
            "TYPE_CHECKING = False\nif TYPE_CHECKING and True:\n    import models",
            "flag = False\nif flag:\n    import models",
            "def f() -> None:\n    TYPE_CHECKING = False\n    if TYPE_CHECKING:\n        import models",
        ):
            with self.subTest(source=source):
                self.project(
                    {
                        "flags.py": "TYPE_CHECKING = False",
                        "models.py": "class Item: pass",
                        "main.py": "reveal_type(1)\nx: str = 1\n" + source,
                    },
                    unsupported=True,
                )

    def test_only_bound_typing_guards_authorize_import_suites(self):
        for prefix in (
            "if TYPE_CHECKING:",
            "TYPE_CHECKING = True\nif TYPE_CHECKING:",
            "from flags import TYPE_CHECKING\nif TYPE_CHECKING:",
            "import flags as typing\nif typing.TYPE_CHECKING:",
            "from typing import TYPE_CHECKING as TC\nTC = False\nif TC:",
            "import typing as t\nimport flags as t\nif t.TYPE_CHECKING:",
            "import typing as t\nclass t: pass\nif t.TYPE_CHECKING:",
            "import typing\nif typing.OTHER:",
            "import typing\nif typing.TYPE_CHECKING and True:",
            "if bool():",
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    pass",
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    if bool(): pass",
        ):
            with self.subTest(prefix=prefix):
                self.project(
                    {
                        "flags.py": "TYPE_CHECKING = False",
                        "models.py": "class Item: pass",
                        "main.py": f"x: str = 1\n{prefix}\n    from models import Item\n",
                    },
                    unsupported=True,
                )
        self.project(
            {
                "typing.py": "TYPE_CHECKING = False",
                "models.py": "class Item: pass",
                "main.py": "import typing\nif typing.TYPE_CHECKING:\n    import models",
            },
            unsupported=True,
        )

    def test_unknown_postponed_type_discards_earlier_diagnostics(self):
        self.project(
            {
                "main.py": (
                    "from __future__ import annotations\n"
                    "x: str = 1\nreveal_type(x)\ny: 'Missing'\n"
                ),
            },
            unsupported=True,
        )

    def test_multiline_reveal_from_stub(self):
        self.project(
            {
                "api.pyi": "class Item: ...\ndef get(n: int) -> Item: ...",
                "main.py": "import api\nx = api.get(\n    'bad', # type: ignore[arg-type]\n)\nreveal_type(\n    x\n)\n",
            },
            'main.py:6:5: note: Revealed type is "api.Item"\n',
        )

    def test_relative_alias_and_stub_precedence(self):
        package = "pkg" + secrets.token_hex(4)
        files = {
            "main.py": f"from {package}.sub import api as a\na.send(1)",
            f"{package}/__init__.py": "",
            f"{package}/sub/__init__.py": "",
            f"{package}/sub/api.py": "from ..lib import send",
            f"{package}/lib.py": "def send(n: int) -> None: pass",
        }
        self.project(files)
        files[f"{package}/lib.pyi"] = "def send(n: str) -> None: ..."
        self.project(
            files,
            'main.py:2:8: error: Argument 1 to "send" has incompatible type "int"; expected "str"  [arg-type]\n',
        )

    def test_nominal_identity_and_qualified_annotations(self):
        files = {
            "main.py": "import left, right\nleft.take(right.A())",
            "left.py": "class A: pass\ndef take(a: A) -> None: pass",
            "right.py": "class A: pass",
        }
        self.project(
            files,
            'main.py:2:11: error: Argument 1 to "take" has incompatible type "right.A"; expected "left.A"  [arg-type]\n',
        )
        files["main.py"] = (
            "from left import A as Item\nimport left as lib\nx: lib.A = Item()\nlib.take(x)"
        )
        self.project(files)

    def test_local_import_edges_order_reports(self):
        files = {
            "api.py": "def send(*, width: int = 0) -> None: pass\n",
            "red.py": "def run() -> None:\n    from api import send as emit\n    emit(old=1)\n",
            "blue.py": "def run() -> None:\n    from api import send\n    send(old=2)\n",
        }

        def block(path):
            return (
                f'{path}:3:5: error: Unexpected keyword argument "old" for "send"  [call-arg]\n'
                f'{path}:3:5: note: "send" defined in "api"\n'
            )

        files["api.py"] += "x: str = 1\n"
        dependency = 'api.py:2:10: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n'
        for first, second in (("red.py", "blue.py"), ("blue.py", "red.py")):
            self.project(files, dependency + block(second) + block(first),
                         "api.py", first, second, oracle=True)

    def test_shared_caller_reports_keep_definition_notes(self):
        files = {
            "api.py": "def send(*, width: int = 0) -> None: pass\n",
            "red.py": "from api import send\nsend(old=1)\n",
            "blue.py": "from api import send\nsend(old=1)\nsend(old=2)\n",
        }

        def block(path, row):
            return (
                f'{path}:{row}:1: error: Unexpected keyword argument "old" for "send"  [call-arg]\n'
                f'{path}:{row}:1: note: "send" defined in "api"\n'
            )

        red = block("red.py", 2)
        blue = block("blue.py", 2) + block("blue.py", 3)
        self.project(files, blue + red, "red.py", "blue.py", oracle=True)
        self.project(files, red + blue, "blue.py", "red.py", oracle=True)
        files["blue.py"] += "int(1)\n"
        self.project(files, "", "red.py", "blue.py", unsupported=True)

    def test_dependency_layers_and_breadth_first_discovery(self):
        imports = {
            "top": "import red, blue\n",
            "long": "import red\n",
            "red": "import base\n",
            "blue": "import base\n",
            "base": "",
            "free": "",
        }
        files = {f"{name}.py": prefix + "x: str = 1\n" for name, prefix in imports.items()}
        for roots, order in (
            ("top free", "base free blue red top"),
            ("top blue", "base red blue top"),
            ("blue top", "base red blue top"),
            ("long blue free", "base free red blue long"),
            ("blue long base", "base red blue long"),
        ):
            with self.subTest(roots=roots):
                expected = "".join(
                    f"{name}.py:{2 if imports[name] else 1}:10: error: Incompatible types "
                    'in assignment (expression has type "int", variable has type "str")  [assignment]\n'
                    for name in order.split()
                )
                self.project(files, expected, *(f"{name}.py" for name in roots.split()), oracle=True)

    def test_first_discovered_importer_keeps_help_when_printed_last(self):
        self.project(
            {"main.py": "import a, b", "a.py": "import unknown_a", "b.py": "import unknown_b"},
            'b.py:1:1: error: Cannot find implementation or library stub for module named "unknown_b"  [import-not-found]\n'
            'a.py:1:1: error: Cannot find implementation or library stub for module named "unknown_a"  [import-not-found]\n'
            "a.py:1:1: note: See https://mypy.readthedocs.io/en/stable/running_mypy.html#missing-imports\n",
            oracle=True,
        )

    def test_explicit_roots_and_diamond_checked_once(self):
        files = {
            "main.py": "import a, b",
            "a.py": "import shared",
            "b.py": "import shared",
            "shared.py": "x: str = 1",
            "extra.py": "x: int = 's'",
        }
        self.project(
            files,
            'shared.py:1:10: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n'
            'extra.py:1:10: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n',
            "main.py",
            "extra.py",
            "shared.py",
        )

    def test_source_and_test_roots(self):
        self.project(
            {
                "tests/client.py": "from app.api import send\nsend(1)",
                "src/app/__init__.py": "",
                "src/app/api.py": "def send(arg: str) -> None: pass",
            },
            'tests/client.py:2:6: error: Argument 1 to "send" has incompatible type "int"; expected "str"  [arg-type]\n',
            "tests/client.py",
            "src/app/api.py",
        )

    def test_package_entry_and_sibling(self):
        self.project(
            {
                "pkg/__init__.py": "",
                "pkg/entry.py": "from . import util\nx: int = util.read()",
                "pkg/util.pyi": "def read() -> int: ...",
            },
            "",
            "pkg/entry.py",
        )

    def test_imported_base_and_constructor(self):
        self.project(
            {
                "main.py": "import lib\nclass Child(lib.Base): pass\nx: lib.Base = Child(1)",
                "lib.py": "class Base:\n    def __init__(self, value: int): pass",
            }
        )

    def test_no_false_missing_stdlib_or_skipped_roots(self):
        self.project({"main.py": "import os"}, unsupported=True)
        self.project(
            {"main.py": "import lib", "lib.pyi": "", "lib.py": "x = [1]"},
            "",
            "main.py",
            "lib.py",
            unsupported=True,
        )

    def test_stub_visibility_and_qualified_references(self):
        files = {
            "main.py": "import facade as f\nreveal_type(f.public)\nreveal_type(f.internal)\nfrom facade import internal\nitem: f.model.Item",
            "facade.pyi": "from model import public as public, internal\nimport model",
            "model.pyi": "public: str\ninternal: int\nclass Item: ...",
        }
        self.project(
            files,
            'main.py:2:13: note: Revealed type is "str"\n'
            'main.py:3:13: error: Module "facade" does not explicitly export attribute "internal"  [attr-defined]\n'
            'main.py:3:13: note: Revealed type is "int"\n'
            'main.py:4:1: error: Module "facade" does not explicitly export attribute "internal"  [attr-defined]\n'
            'main.py:5:7: error: Name "f.model.Item" is not defined  [name-defined]\n',
        )
        files["facade.py"] = files.pop("facade.pyi")
        files["main.py"] = "from facade import internal\nvalue: int = internal"
        self.project(files)

    def test_missing_star_and_alias_keep_checking(self):
        source = """from absent_library import *
lost
import absent_other as ref
absent_other.run()
ref.label = ref.data
ref.label
1()
"""
        self.project({"main.py": source}, """main.py:1:1: error: Cannot find implementation or library stub for module named "absent_library"  [import-not-found]
main.py:1:1: note: See https://mypy.readthedocs.io/en/stable/running_mypy.html#missing-imports
main.py:2:1: error: Name "lost" is not defined  [name-defined]
main.py:3:1: error: Cannot find implementation or library stub for module named "absent_other"  [import-not-found]
main.py:4:1: error: Name "absent_other" is not defined  [name-defined]
main.py:7:1: error: "int" not callable  [operator]
""", oracle=True)
        self.project({"main.py": "import unavailable as ref  # type: ignore\nref.key = ref.data\nref.key\n"},
                     oracle=True)
        for tail in ("ref.key = int(1)", "ref.key = ref.data extra", "from os import *"):
            self.project({"main.py": source + tail}, unsupported=True)
        self.project({"main.py": source, "absent_library.py": "lost = 1"}, unsupported=True)

    def test_dotted_import_is_not_an_undefined_receiver(self):
        files = {"pkg/__init__.pyi": "from typing import Any\ndef __getattr__(key: str) -> Any: ...",
                 "main.py": "import pkg.child\npkg.child.run()"}
        self.project(files, unsupported=True)
        self.project({**files, "main.py": "import pkg.child\npkg"}, unsupported=True)

    def test_missing_import_note_belongs_to_first_importer(self):
        error = 'error: Cannot find implementation or library stub for module named "unknown_lib"  [import-not-found]\n'
        self.project(
            {
                "main.py": "import unknown_lib\nimport dep",
                "dep.py": "import unknown_lib",
            },
            "dep.py:1:1: "
            + error
            + "main.py:1:1: "
            + error
            + "main.py:1:1: note: See https://mypy.readthedocs.io/en/stable/running_mypy.html#missing-imports\n",
        )

    def test_dynamic_package_does_not_override_complete_children(self):
        self.project(
            {
                "main.py": "from pkg.dynamic import build\nbuild()\nimport pkg.fixed.missing",
                "pkg/__init__.pyi": "from typing import Any\ndef __getattr__(name: str) -> Any: ...",
                "pkg/fixed/__init__.pyi": "",
            },
            'main.py:3:1: error: Cannot find implementation or library stub for module named "pkg.fixed.missing"  [import-not-found]\n'
            "main.py:3:1: note: See https://mypy.readthedocs.io/en/stable/running_mypy.html#missing-imports\n",
        )

    def test_reveal_alias_and_local_shadow(self):
        files = {
            "main.py": "from typing_extensions import reveal_type as inspect\ninspect(False)"
        }
        self.project(files, 'main.py:2:9: note: Revealed type is "Literal[False]?"\n')
        files["typing_extensions.py"] = "def reveal_type(flag: bool) -> None: pass"
        self.project(files)

    def test_unmodeled_parent_and_external_stub_are_not_missing(self):
        self.project({"main.py": "import absent.sub"}, unsupported=True)
        files = {"main.py": "from ext import Thing"}
        result = evaluate(
            BINARY,
            dict(
                files=files,
                flags=[],
                stubs={"ext.pyi": "class Thing: ..."},
                cache=False,
                fixture="",
            ),
            "fixture",
        )
        self.assertEqual(result["exit"], 3)
        self.assertEqual(result["stderr"], "UNSUPPORTED\n")
        self.assertEqual(result["stdout"], "")

    def test_unsupported_is_atomic(self):
        for source in ("import other", "x = [1]", "from .. import invalid"):
            self.project(
                {
                    "main.py": "import other, bad",
                    "bad.py": "x: int = 'bad'",
                    "other.py": source,
                },
                unsupported=True,
            )


if __name__ == "__main__":
    unittest.main()
