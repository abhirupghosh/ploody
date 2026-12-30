"""Offline root resolution checks; opt in to mypy and its real typeshed."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from common import FLAGS, ROOT

COMPARE = os.environ.get("PLOODY_COMPARE_MYPY")
ROOT_FAILURE = "typing.pyi:543:1: unsupported typing declaration"

ORDERED_DICT = """from typing import TypeVar
_K = TypeVar("_K")
_V = TypeVar("_V")
class OrderedDict(dict[_K, _V]): ...
"""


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

    def check(self, source, output="", *, unsupported=False, oracle_code=None, oracle_clean=False, platform=None,
              installed_roots=False):
        self.write("main.py", source)
        target = ["--platform", platform] if platform is not None else []
        result = subprocess.run([ROOT.parent / "check", "--cli", *self.args, *target, "main.py"],
                                cwd=self.cwd, capture_output=True, text=True, timeout=10)
        code = int(": error: " in output)
        self.assertEqual((result.returncode, result.stderr, result.stdout),
                         (3, "UNSUPPORTED\n", "") if unsupported else (code, "SUPPORTED\n", output))
        if COMPARE and (not unsupported or oracle_code or oracle_clean):
            # A trailing path separator would treat the project as a site package.
            env = dict(os.environ, MYPYPATH="src:interfaces", PYTHONPATH=str(self.cwd / "site"))
            if installed_roots:
                env.update(MYPYPATH="src", PYTHONPATH=os.pathsep.join(str(self.cwd / root) for root in ("interfaces", "site")))
            ref = subprocess.run([sys.executable, "-m", "mypy", *FLAGS, *target, "--no-incremental", "main.py"],
                                 cwd=self.cwd, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(ref.stderr, "")
            if oracle_code:
                self.assertEqual(ref.returncode, 1)
                self.assertIn(f"[{oracle_code}]", ref.stdout)
            else:
                self.assertEqual((ref.returncode, ref.stdout), (code, output))

    def test_installed_stub_package(self):
        self.write("site/parcel/__init__.py", "def size(x): return 'runtime'\n")
        self.write("site/parcel-stubs/__init__.pyi", "from .core import size as size\n")
        self.write("site/parcel-stubs/core.pyi", "def size(x: int) -> int: ...\n")
        client = "from parcel import size\nreveal_type(size(1))\n"
        note = 'main.py:2:13: note: Revealed type is "int"\n'
        self.check(client, note)
        self.check(client.replace("parcel", "parcel.core"), note)
        self.check('from parcel import size\nsize("x")\n',
                   'main.py:2:6: error: Argument 1 to "size" has incompatible type "str"; expected "int"  [arg-type]\n')
        self.write("site/parcel-stubs/nested/__init__.pyi", "from ..core import size as size\n")
        self.check(client.replace("parcel", "parcel.nested"), note)
        self.write("site/parcel-stubs/py.typed", "")
        self.write("site/parcel/py.typed", "")
        self.check(client, note)
        self.write("src/parcel.py", "def size(x: int) -> str: return 'local'\n")
        self.check(client, note.replace('"int"', '"str"'))

    def test_installed_stub_across_roots(self):
        self.write("interfaces/parcel/__init__.py", "value = 'runtime'\n")
        self.write("site/parcel-stubs/__init__.pyi", "value: int\n")
        # Both roots model installed packages, not a MYPYPATH override.
        self.check("from parcel import value\nreveal_type(value)\n",
                   'main.py:2:13: note: Revealed type is "int"\n', installed_roots=True)
        self.write("interfaces/parcel-stubs/__init__.pyi", "value: str\n")
        self.check("reveal_type(1)\nimport parcel\n", unsupported=True)

    def test_installed_stub_obligations(self):
        self.write("site/parcel-stubs/__init__.pyi", "import helper\nvalue: int\n")
        self.write("site/helper.pyi", "import absent_provider\n")
        self.check("reveal_type(1)\nimport parcel\n", unsupported=True)
        self.write("site/helper.pyi", "x: int\n")
        self.check("from parcel import value\nx: int = value\n")
        self.write("site/parcel.pyi", "value: str\n")
        self.check("reveal_type(1)\nimport parcel\n", unsupported=True)

    def test_installed_stub_refusals(self):
        client = "reveal_type(1)\nimport parcel\n"
        self.write("site/parcel/__init__.py", "value = 1\n")
        self.check(client, unsupported=True, oracle_code="import-untyped")
        self.write("site/parcel-stubs/__init__.pyi", "value: int\n")
        self.write("site/parcel-stubs/py.typed", "partial\n")
        self.check(client, 'main.py:1:13: note: Revealed type is "Literal[1]?"\n',
                   unsupported=True, oracle_clean=True)
        (self.cwd / "site/parcel-stubs/__init__.pyi").unlink()
        self.check(client, unsupported=True)
        self.write("site/parcel-stubs/py.typed", "")
        self.check(client, unsupported=True)
        self.write("site/parcel-stubs/__init__.pyi", "value: int\n")
        self.write("site/parcel/extra.py", "value = 1\n")
        self.check(client.replace("import parcel", "import parcel.extra"), unsupported=True)
        for body in ("value: Unknown\n", "import absent_provider\n",
                     "from .extra import value as value\n", "from . import missing as missing\n"):
            with self.subTest(body=body):
                self.write("site/parcel-stubs/__init__.pyi", body)
                self.check(client, unsupported=True)

    def test_import_fallback(self):
        self.write("site/catalog/py.typed", "")
        self.write("site/catalog/data.py", """title: str = "alpha"
parts: tuple[int, int, str] = (1, 2, "alpha")
""")
        facade = """from __future__ import annotations
__all__ = ["label", "parts"]
try:
    from .data import title as label
    from .data import parts
except ImportError:
    label = "unknown"
    parts = (0, 0, "unknown")
"""
        path = "site/catalog/__init__.py"
        self.write(path, facade)
        source = "from catalog import label, parts\n"
        self.check(source + "reveal_type(label)\nreveal_type(parts)\nx: int = label\n",
                   'main.py:2:13: note: Revealed type is "str"\n'
                   'main.py:3:13: note: Revealed type is "tuple[int, int, str]"\n'
                   'main.py:4:10: error: Incompatible types in assignment '
                   '(expression has type "str", variable has type "int")  [assignment]\n')
        for change in (
            facade.replace("ImportError", "Exception"),
            facade.replace("label =", "other ="),
            facade.replace("label", "ImportError"),
            facade.replace("from .data import parts", "from .data import parts, parts"),
            facade.replace("from .data import parts", "from .missing import parts"),
            facade.replace("from .data import parts", "from .data import *"),
            facade.replace("label =", "label = 1\n    label ="),
            facade.replace("label =", "label = make_label() or"),
            facade.replace("(0, 0,", '(0, "bad",'),
            facade + "finally:\n    pass\n",
            facade + "label = 1\n",
        ):
            with self.subTest(change=change):
                self.write(path, change)
                self.check(source, unsupported=True)
        self.write(path, facade)
        for data in (
            "raise RuntimeError()\n",
            'from typing import Final\ntitle: Final[str] = "alpha"\n'
            'parts: tuple[int, int, str] = (1, 2, "alpha")\n',
        ):
            with self.subTest(data=data):
                self.write("site/catalog/data.py", data)
                self.check(source, unsupported=True)

    def test_verified_ordered_dict_callers(self):
        self.write("site/collections/__init__.pyi", ORDERED_DICT)
        self.check("""from collections import OrderedDict as OD
from typing import Mapping, OrderedDict as Alias
class Child(OD[str, int]): pass
def take(x: OD[str, int]) -> int:
    return x["a"]
def use(x: OD[str, int], z: dict[str, int], c: Child) -> Mapping[str, float]:
    take(Child())
    take(c)
    take(OD(z))
    a: Alias[str, int] = x
    take(a)
    d: dict[str, int] = c
    c["a"] = take(x)
    reveal_type(x)
    reveal_type(c["a"])
    return c
""", """main.py:14:17: note: Revealed type is "collections.OrderedDict[str, int]"
main.py:15:17: note: Revealed type is "int"
""")
        self.check("""from collections import OrderedDict as OD
class Child(OD[str, int]): pass
def take(x: OD[str, int]) -> int:
    return x["a"]
def use(x: OD[str, int], y: OD[str, bytes], z: dict[str, int], c: Child, narrower: OD[str, bool]) -> None:
    take(y)
    take(z)
    take(narrower)
    x["a"] = "bad"
    c["a"] = "bad"
    reveal_type(c[1])
    wrong: Child = x
""", """main.py:6:10: error: Argument 1 to "take" has incompatible type "OrderedDict[str, bytes]"; expected "OrderedDict[str, int]"  [arg-type]
main.py:7:10: error: Argument 1 to "take" has incompatible type "dict[str, int]"; expected "OrderedDict[str, int]"  [arg-type]
main.py:8:10: error: Argument 1 to "take" has incompatible type "OrderedDict[str, bool]"; expected "OrderedDict[str, int]"  [arg-type]
main.py:9:14: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:10:14: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:11:17: note: Revealed type is "int"
main.py:11:19: error: Invalid index type "int" for "Child"; expected type "str"  [index]
main.py:12:20: error: Incompatible types in assignment (expression has type "OrderedDict[str, int]", variable has type "Child")  [assignment]
""")

    def test_ordered_dict_target_reexport(self):
        self.write("site/collections/__init__.pyi", ORDERED_DICT)
        bridge = """from collections import OrderedDict as OrderedDict
class Child(OrderedDict[str, int]): ...
def take(x: OrderedDict[str, int]) -> int: ...
"""
        self.write("interfaces/bridge.pyi", bridge)
        self.check("""from bridge import Child, take, OrderedDict
def use(x: OrderedDict[str, int], y: Child) -> int:
    take(x)
    return take(y)
""")
        self.write("interfaces/bridge.pyi", bridge.replace(" as OrderedDict", ""))
        self.check("from bridge import OrderedDict",
                   'main.py:1:1: error: Module "bridge" does not explicitly export attribute "OrderedDict"  [attr-defined]\n')

    def test_ordered_dict_target_boundaries(self):
        path = "site/collections/__init__.pyi"
        direct = "reveal_type(1)\nfrom collections import OrderedDict as OD\n"
        alias = direct.replace("from collections", "from typing")
        self.check(direct, unsupported=True)
        for stub in (
            "", "class OrderedDict: ...", "OrderedDict = _Alias()",
            ORDERED_DICT.replace("dict[", "Mapping["),
            ORDERED_DICT.replace("_K, _V", "_K, _K"),
            ORDERED_DICT.replace("_K, _V", "_K, Unknown"),
            ORDERED_DICT.replace('"_V"', '"_K"'),
            ORDERED_DICT.replace('"_V"', '"_V", covariant=True'),
            ORDERED_DICT.replace("from typing ", "from other "),
            ORDERED_DICT.replace(": ...", ":\n    def __getitem__(self, k: _K) -> bytes: ..."),
            ORDERED_DICT + "class Extra: ...\n",
            ORDERED_DICT + "OrderedDict = dict\n",
            ORDERED_DICT + "# type: ignore\n",
        ):
            with self.subTest(stub=stub):
                self.write(path, stub)
                self.check(direct, unsupported=True)
                self.check(alias, unsupported=True)
        self.write(path, ORDERED_DICT)
        for conflict in ("interfaces/collections.pyi", "src/collections.py", "site/collections.pyi",
                         "site/typing.pyi", "interfaces/builtins.pyi"):
            with self.subTest(conflict=conflict):
                self.write(conflict, ORDERED_DICT)
                self.check(direct, unsupported=True)
                (self.cwd / conflict).unlink()
        for source in ("class OD: pass", "class Bad(OD[str]): pass",
                       "def f(OD: int) -> None:\n    x: OD[str, int]",
                       "class Bad(OD[str, int]):\n    def keys(self) -> int: return 1",
                       "def f(x: OD[str, int]) -> None: x.move_to_end('a')",
                       "from typing import _Alias", "from collections import Unknown"):
            with self.subTest(source=source):
                self.check(direct + source, unsupported=True)

    def test_specialized_dicts(self):
        self.write("interfaces/kinds.pyi", """from typing import Counter as Counter, DefaultDict as DefaultDict, OrderedDict as OrderedDict
""")
        self.write("interfaces/api.pyi", """from kinds import Counter as Counter, DefaultDict as DefaultDict, OrderedDict as OrderedDict
def counts(x: Counter[str]) -> Counter[str]: ...
def defaults(x: DefaultDict[str, int]) -> None: ...
def ordered(x: OrderedDict[str, int]) -> None: ...
""")
        self.check("""from api import Counter as C, DefaultDict as D, OrderedDict as O, counts, defaults, ordered
from typing import Mapping
import typing as t
def accept(x: dict[str, int]) -> None: pass
def valid(c: t.Counter[str], d: t.DefaultDict[str, int], o: t.OrderedDict[str, int], x: dict[str, int]) -> Mapping[str, float]:
    c["a"] = len(o)
    d["b"] = c["a"]
    o["c"] = d["b"]
    accept(c)
    accept(d)
    accept(o)
    counts(C("abc"))
    defaults(D(int, x))
    ordered(O(x))
    return counts(c)
""")
        self.check("""from api import Counter as C, DefaultDict as D, OrderedDict as O, counts, defaults, ordered
def f(c: C[str], d: D[str, int], o: O[str, int], x: dict[str, int], v: D[str, bool]) -> None:
    reveal_type(C(x))
    reveal_type(D(int, x))
    reveal_type(O(x))
    reveal_type(counts(c)[1])
    c[1] = "s"
    d[1] = "s"
    o[1] = "s"
    counts(d)
    counts(x)
    defaults(o)
    defaults(v)
    ordered(c)
    bad: dict[str, float] = c
    for k in c:
        reveal_type(k)
""", """main.py:3:17: note: Revealed type is "collections.Counter[str]"
main.py:4:17: note: Revealed type is "collections.defaultdict[str, int]"
main.py:5:17: note: Revealed type is "collections.OrderedDict[str, int]"
main.py:6:17: note: Revealed type is "int"
main.py:6:27: error: Invalid index type "int" for "Counter[str]"; expected type "str"  [index]
main.py:7:7: error: Invalid index type "int" for "Counter[str]"; expected type "str"  [index]
main.py:7:12: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:8:7: error: Invalid index type "int" for "defaultdict[str, int]"; expected type "str"  [index]
main.py:8:12: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:9:7: error: Invalid index type "int" for "OrderedDict[str, int]"; expected type "str"  [index]
main.py:9:12: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:10:12: error: Argument 1 to "counts" has incompatible type "defaultdict[str, int]"; expected "Counter[str]"  [arg-type]
main.py:11:12: error: Argument 1 to "counts" has incompatible type "dict[str, int]"; expected "Counter[str]"  [arg-type]
main.py:12:14: error: Argument 1 to "defaults" has incompatible type "OrderedDict[str, int]"; expected "defaultdict[str, int]"  [arg-type]
main.py:13:14: error: Argument 1 to "defaults" has incompatible type "defaultdict[str, bool]"; expected "defaultdict[str, int]"  [arg-type]
main.py:14:13: error: Argument 1 to "ordered" has incompatible type "Counter[str]"; expected "OrderedDict[str, int]"  [arg-type]
main.py:15:29: error: Incompatible types in assignment (expression has type "Counter[str]", variable has type "dict[str, float]")  [assignment]
main.py:17:21: note: Revealed type is "str"
""")
        self.write("interfaces/kinds.pyi", "from typing import Counter, DefaultDict, OrderedDict\n")
        for name in ("Counter", "DefaultDict", "OrderedDict"):
            self.check(f"from kinds import {name}",
                       f'main.py:1:1: error: Module "kinds" does not explicitly export attribute "{name}"  [attr-defined]\n')

    def test_specialized_dict_boundaries(self):
        prefix = "from typing import Counter as C, DefaultDict as D, OrderedDict as O\nreveal_type(1)\n"
        for source, code in (
            ("class C: pass", "no-redef"),
            ("def f(D: int) -> None:\n    x: D[str, int]", "valid-type"),
            ("def f(x: C[str, int]) -> None: pass", "type-arg"),
            ("def f(x: D[str]) -> None: pass", "type-arg"),
            ("def f(x: O[int]) -> None: pass", "type-arg"),
            ("def f(x: C[str]) -> None: x.most_common('bad')", "arg-type"),
            ("def f(x: O[str, int]) -> None: x.move_to_end(1)", "arg-type"),
            ("def f(x: D[str, int]) -> None: x.default_factory = str", "assignment"),
        ):
            with self.subTest(source=source):
                self.check(prefix + source, unsupported=True, oracle_code=code)
        for source in (
            "class Custom(C[str]): pass",
            "def f(x: dict[str, str]) -> None: C(x)",
            "def f(x: dict[str, str]) -> None: D(int, x)",
            "def f(x: C[int]) -> None: x + x",
            "def f(x: D[str, list[int]]) -> None: pass",
            "def f(x: C[str]) -> None:\n    x[1] = 'bad'\n    x.clear()",
            "def f(int: str, x: dict[str, int]) -> None: D(int, x)",
            "def f(x: O[str, int]) -> None: O()",
        ):
            with self.subTest(source=source):
                self.check(prefix + source, unsupported=True)
        self.write("interfaces/bad.pyi", "from typing import Counter as Counter\ndef unused(x: Missing) -> int: ...")
        self.check("reveal_type(1)\nfrom bad import Counter", unsupported=True)
        for module in ("typing", "builtins"):
            self.write(f"interfaces/{module}.pyi", "class Counter: ...")
            self.check(prefix + "def f(c: C[str]) -> int: return c['a']", unsupported=True)
            (self.cwd / f"interfaces/{module}.pyi").unlink()

    def test_identity_cache(self):
        self.check("""from typing import Final
class State:
    def __init__(self) -> None:
        self.cache: Final[dict[int, str]] = {}
def read(x: list[int], s: State) -> str:
    key = id(x)
    if key in s.cache:
        return s.cache[key]
    s.cache[key] = "new"
    return "new"
""")
        self.check("""from collections.abc import Mapping
def read(x: object, cache: Mapping[int, str]) -> str:
    if id(x) not in cache:
        return "missing"
    return cache[id(x)]
""")
        self.check("""def update(x: object, cache: dict[int, str]) -> None:
    key = id(x)
    reveal_type(key)
    cache[key] = 1
    reveal_type(cache["bad"])
""", """main.py:3:17: note: Revealed type is "int"
main.py:4:18: error: Incompatible types in assignment (expression has type "int", target has type "str")  [assignment]
main.py:5:17: note: Revealed type is "str"
main.py:5:23: error: Invalid index type "str" for "dict[int, str]"; expected type "int"  [index]
""")

    def test_identity_boundaries(self):
        self.check("""from typing import Callable
def apply(id: Callable[[object], str], value: object) -> str:
    return id(value)
""")
        for source in (
            "id()", "id(1, 2)", "id(obj=1)", "id(missing)",
            "def f(id: int) -> int: return id(1)",
            "def f() -> int:\n    key = id(1)\n    id = 1\n    return key",
            "def f(x: object, d: dict[int, str]) -> None:\n    if x in d:\n        reveal_type(x)",
            "def f(d: dict[int, str] | None) -> bool: return 1 in d",
        ):
            with self.subTest(source=source):
                self.check("reveal_type(1)\n" + source, unsupported=True)

    def test_mapping_proxy(self):
        self.check("""from types import MappingProxyType as Proxy
from typing import Mapping
p = Proxy({"one": 1, "two": 2})
reveal_type(p)
reveal_type(p["x"])
a: Proxy[object, float] = p
b: Mapping[str, float] = p
c: dict[str, int] = p
p[2] = 3
p[2]
p.clear()
""", """main.py:4:13: note: Revealed type is "types.MappingProxyType[str, int]"
main.py:5:13: note: Revealed type is "int"
main.py:8:21: error: Incompatible types in assignment (expression has type "MappingProxyType[str, int]", variable has type "dict[str, int]")  [assignment]
main.py:9:1: error: Unsupported target for indexed assignment ("MappingProxyType[str, int]")  [index]
main.py:10:3: error: Invalid index type "int" for "MappingProxyType[str, int]"; expected type "str"  [index]
main.py:11:1: error: "MappingProxyType[str, int]" has no attribute "clear"  [attr-defined]
""")
        self.write("src/views.py", "from types import MappingProxyType as Proxy\n")
        self.check(r"""from views import Proxy
from collections.abc import Mapping
def wrap(table: Mapping[str, int]) -> Proxy[str, int]:
    return Proxy(mapping=table)
p = Proxy(
    {
        "\u0008": "\\b",
        "\u000A": "\\n",
    }
)
def escape(ch: str) -> str:
    if ch in p:
        return p[ch]
    return ch
""")

    def test_mapping_proxy_boundaries(self):
        prefix = 'from types import MappingProxyType as P\np = P({"k": 1})\nbad: str = 1\n'
        for expr in ("P()", "P({})", "P(1)", "P(p, p)", "P(other=p)", "p.copy()",
                     "reveal_type(P)", "from types import FunctionType",
                     "from typing import ChainMap\nChainMap(p)",
                     "def f(P: int) -> None:\n    x: P[str, int]"):
            with self.subTest(expr=expr):
                self.check(prefix + expr, unsupported=True)

    @unittest.skipIf(COMPARE, "mypy rejects user modules shadowing types")
    def test_mapping_proxy_provider_precedence(self):
        self.write("interfaces/types.pyi", "def MappingProxyType(x: int) -> str: ...\n")
        source = "from types import MappingProxyType\nreveal_type(MappingProxyType(1))"
        self.check(source, 'main.py:2:13: note: Revealed type is "str"\n')
        self.write("interfaces/types.pyi", "invalid !\n")
        self.check("bad: str = 1\nfrom types import MappingProxyType", unsupported=True)

    def test_chain_map(self):
        self.write("interfaces/kinds.pyi", "from typing import ChainMap as ChainMap\n")
        self.write("interfaces/api.pyi", """from kinds import ChainMap as ChainMap
def use(x: ChainMap[str, int]) -> ChainMap[str, int]: ...
""")
        self.check("""from api import ChainMap as C, use
from typing import Mapping
import typing as t
def valid(x: t.ChainMap[str, int], d: dict[str, int]) -> Mapping[str, float]:
    x["a"] = len(x)
    use(C(d, x))
    return use(x)
""")
        self.check("""from api import ChainMap as C, use
def f(x: C[str, int], d: dict[str, int], v: C[str, bool], k: C[int, int]) -> None:
    reveal_type(C(d))
    reveal_type(use(x)["k"])
    reveal_type(x[1])
    x[1] = "s"
    use(d)
    use({"x": 1})
    use(v)
    use(k)
    y: dict[str, int] = x
    for i in x:
        reveal_type(i)
""", """main.py:3:17: note: Revealed type is "collections.ChainMap[str, int]"
main.py:4:17: note: Revealed type is "int"
main.py:5:17: note: Revealed type is "int"
main.py:5:19: error: Invalid index type "int" for "ChainMap[str, int]"; expected type "str"  [index]
main.py:6:7: error: Invalid index type "int" for "ChainMap[str, int]"; expected type "str"  [index]
main.py:6:12: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:7:9: error: Argument 1 to "use" has incompatible type "dict[str, int]"; expected "ChainMap[str, int]"  [arg-type]
main.py:8:9: error: Argument 1 to "use" has incompatible type "dict[str, int]"; expected "ChainMap[str, int]"  [arg-type]
main.py:9:9: error: Argument 1 to "use" has incompatible type "ChainMap[str, bool]"; expected "ChainMap[str, int]"  [arg-type]
main.py:10:9: error: Argument 1 to "use" has incompatible type "ChainMap[int, int]"; expected "ChainMap[str, int]"  [arg-type]
main.py:11:25: error: Incompatible types in assignment (expression has type "ChainMap[str, int]", variable has type "dict[str, int]")  [assignment]
main.py:13:21: note: Revealed type is "str"
""")
        self.write("interfaces/kinds.pyi", "from typing import ChainMap\n")
        self.check("from kinds import ChainMap",
                   'main.py:1:1: error: Module "kinds" does not explicitly export attribute "ChainMap"  [attr-defined]\n')

    def test_chain_map_boundaries(self):
        prefix = "from typing import ChainMap as C\nreveal_type(1)\n"
        for source, code in (
            ("class C: pass", "no-redef"),
            ("def f(C: int) -> None:\n    x: C[str, int]", "valid-type"),
            ("def f(x: C[int]) -> None: pass", "type-arg"),
            ("def f(x: C[str, int, bool]) -> None: pass", "type-arg"),
        ):
            with self.subTest(source=source):
                self.check(prefix + source, unsupported=True, oracle_code=code)
        for source in (
            "def f(x: C[str, list[int]]) -> None: pass",
            "def f(x: C[str, int]) -> None: x.new_child()",
            "def f(x: dict[str, int], y: dict[int, int]) -> None: C(x, y)",
            "def f(x: C[str, int], y: dict[str, bool]) -> None: C(x, y)",
            "def f(x: C[str, int]) -> None: C(x, {})",
            "C({})",
            "def f(x: C[str, int]) -> None: x[1] = 's'\nC()",
        ):
            with self.subTest(source=source):
                self.check(prefix + source, unsupported=True)
        self.write("interfaces/api.pyi", "from typing import ChainMap as ChainMap\ndef unused(x: Missing) -> int: ...")
        self.check("reveal_type(1)\nfrom api import ChainMap", unsupported=True)
        for module in ("typing", "builtins"):
            self.write(f"interfaces/{module}.pyi", "class ChainMap: ...")
            self.check(prefix + "def f(x: C[str, int]) -> int: return x['a']", unsupported=True)
            (self.cwd / f"interfaces/{module}.pyi").unlink()

    def test_anystr_inference(self):
        self.write("interfaces/kinds.pyi", "from typing import AnyStr as AnyStr\n")
        self.write("interfaces/lib.pyi", """from kinds import AnyStr as AnyStr
def choose(a: AnyStr, b: AnyStr) -> AnyStr: ...
def identity(x: AnyStr) -> AnyStr: ...
""")
        self.check("""from lib import AnyStr as S, choose as pick, identity
from typing import Any
import typing as t
def keep(x: S) -> S: return x
def same(x: t.AnyStr) -> t.AnyStr: return x
def dyn(x: Any) -> None:
    reveal_type(pick(x, "s"))
    reveal_type(pick(b"b", x))
    reveal_type(identity(x))
reveal_type(pick("a", "b"))
reveal_type(pick(b"a", b"b"))
reveal_type(keep(b"b"))
reveal_type(same("s"))
bad: str = identity(b"b")
reveal_type(pick("a", b"b"))
pick(b"a", "b")
keep(1)
same(None)
def wrong(x: S) -> S: return "s"
def other(x: S) -> S: return 1
""", """main.py:7:17: note: Revealed type is "Any"
main.py:8:17: note: Revealed type is "Any"
main.py:9:17: note: Revealed type is "Any"
main.py:10:13: note: Revealed type is "str"
main.py:11:13: note: Revealed type is "bytes"
main.py:12:13: note: Revealed type is "bytes"
main.py:13:13: note: Revealed type is "str"
main.py:14:12: error: Incompatible types in assignment (expression has type "bytes", variable has type "str")  [assignment]
main.py:15:13: error: Value of type variable "AnyStr" of "choose" cannot be "Sequence[object]"  [type-var]
main.py:15:13: note: Revealed type is "typing.Sequence[object]"
main.py:16:1: error: Value of type variable "AnyStr" of "choose" cannot be "Sequence[object]"  [type-var]
main.py:17:1: error: Value of type variable "S" of "keep" cannot be "int"  [type-var]
main.py:18:1: error: Value of type variable "t.AnyStr" of "same" cannot be "None"  [type-var]
main.py:19:30: error: Incompatible return value type (got "str", expected "bytes")  [return-value]
main.py:20:30: error: Incompatible return value type (got "int", expected "str")  [return-value]
main.py:20:30: error: Incompatible return value type (got "int", expected "bytes")  [return-value]
""")
        self.write("interfaces/kinds.pyi", "from typing import AnyStr\n")
        self.check("from kinds import AnyStr",
                   'main.py:1:1: error: Module "kinds" does not explicitly export attribute "AnyStr"  [attr-defined]\n')

    def test_anystr_boundaries(self):
        prefix = "from typing import AnyStr as S\nreveal_type(1)\n"
        for source, code in (
            ("class S: pass", "no-redef"),
            ("def f(S: int) -> None:\n    x: S", "valid-type"),
            ("def f(x: S) -> S: return x\nf([1])", "type-var"),
            ("def f(x: S) -> S: return x\nf()", "call-arg"),
            ("x: S", "valid-type"),
            ("def f() -> S: return 'x'", "type-var"),
        ):
            with self.subTest(source=source):
                self.check(prefix + source, unsupported=True, oracle_code=code)
        for source in (
            "def f(x: S) -> S: return x + x",
            "from typing import AnyStr as T\ndef f(x: S, y: T) -> S: return x",
            "def f(x: list[S]) -> list[S]: return x",
            "def f(*x: S) -> S: return x[0]",
        ):
            with self.subTest(source=source):
                self.check(prefix + source, unsupported=True)
        self.write("interfaces/lib.pyi", "from typing import AnyStr as AnyStr\ndef unused(x: Missing) -> AnyStr: ...")
        self.check("reveal_type(1)\nfrom lib import AnyStr", unsupported=True)
        for module in ("typing", "builtins"):
            self.write(f"interfaces/{module}.pyi", "class AnyStr: ...")
            self.check(prefix + "def f(x: S) -> S: return x", unsupported=True)
            (self.cwd / f"interfaces/{module}.pyi").unlink()

    def test_typing_reexports(self):
        names = "Any Mapping Generator Final List Optional Literal Callable TYPE_CHECKING".split()
        exports = ", ".join(f"{name} as {name}" for name in names)
        self.write("interfaces/kinds.pyi", f"from typing import ({exports},)\n")
        self.write("interfaces/api.pyi", f"from kinds import {exports}\n"
                   "def read(x: Mapping[str, Any]) -> Any: ...\n")
        self.check("""from api import Any, Mapping, List, Literal, Optional, Final, read
def inspect(x: Mapping[str, Any], y: Any) -> str:
    reveal_type(y)
    reveal_type(read(x))
    return y
items: List[int] = [1]
flag: Literal[1] = 1
value: Optional[int] = None
total: Final[int] = 2
read(42)
""", """main.py:3:17: note: Revealed type is "Any"
main.py:4:17: note: Revealed type is "Any"
main.py:10:6: error: Argument 1 to "read" has incompatible type "int"; expected "Mapping[str, Any]"  [arg-type]
""")
        self.check("""import api
def f(x: api.Any) -> int:
    reveal_type(x)
    return x
""", 'main.py:3:17: note: Revealed type is "Any"\n')
        self.write("interfaces/kinds.pyi", "from typing import Any, Mapping\n")
        self.check("from kinds import Any, Mapping\n",
                   'main.py:1:1: error: Module "kinds" does not explicitly export attribute "Any"  [attr-defined]\n'
                   'main.py:1:1: error: Module "kinds" does not explicitly export attribute "Mapping"  [attr-defined]\n')

    def test_typing_parameter_namespace(self):
        self.write("src/api.py", "from typing import TextIO as TextIO, Counter as Counter\n")
        for imports, name, typ in (
            ("from typing import Mapping", "Mapping", "Mapping[str, int]"),
            ("from typing import Optional as Opt", "Opt", "Opt[int]"),
            ("import typing as t", "t", "t.List[str]"),
            ("from api import TextIO as Stream", "Stream", "Stream"),
            ("from api import Counter as Counts", "Counts", "Counts[str]"),
        ):
            with self.subTest(typ=typ):
                self.check(f"{imports}\ndef f({name}: {typ}) -> {typ}: return {name}\n"
                           f"def g({name}: int) -> None: pass\ndef h(v: {typ}) -> {typ}: return v\n")
        self.check("""from typing import List as L, Counter as Counts, Optional as Maybe
def f(L: L[int]) -> L[int]:
    reveal_type(L)
    return L
def g(L: int) -> str: return L
def h(Counts: Counts[str]) -> Counts[str]:
    reveal_type(Counts)
    return Counts
def i(Maybe: int, v: Maybe[str]) -> int:
    x: int = Maybe
    return x
""", """main.py:3:17: note: Revealed type is "list[int]"
main.py:5:30: error: Incompatible return value type (got "int", expected "str")  [return-value]
main.py:7:17: note: Revealed type is "collections.Counter[str]"
""")

    def test_typing_parameter_hides_local_type(self):
        for statement, code in (
            ("x: L[int] = v", "valid-type"),
            ("x = v  # type: L[int]", "valid-type"),
            ("x: t.List[int] = v", "name-defined"),
        ):
            with self.subTest(statement=statement):
                self.check("from typing import List as L\nimport typing as t\nreveal_type(1)\n"
                           "def f(L: int, t: int, v: list[int]) -> None:\n"
                           f"    {statement}\n", unsupported=True, oracle_code=code)
        self.check("from typing import Mapping, Any\nreveal_type(1)\n"
                   "def guard(Mapping: int, a: Any) -> None:\n    if isinstance(a, Mapping): pass\n",
                   unsupported=True, oracle_code="arg-type")

    def test_typing_class_bindings_in_source_order(self):
        self.write("src/api.py", "from typing import TextIO as TextIO, AbstractSet as AbstractSet\n")
        for imports, name, typ in (
            ("from typing import Mapping", "Mapping", "Mapping[str, int]"),
            ("from typing import Generator", "Generator", "Generator[int, None, None]"),
            ("from api import TextIO as Stream", "Stream", "Stream"),
            ("from api import AbstractSet as View", "View", "View[int]"),
        ):
            with self.subTest(typ=typ):
                prefix = f"{imports}\nclass C:\n"
                self.check(prefix + f"    {name}: int\n    x: {typ}\n",
                           unsupported=True, oracle_code="valid-type")
                self.check(prefix + f"    def {name}(self) -> int: return 1\n"
                           f"    def f(self, x: {typ}) -> None: pass\n",
                           unsupported=True, oracle_code="valid-type")
                self.check(prefix + f"    x: {typ}\n    {name}: int\n")

    def test_qualified_typing_source_shadowing(self):
        self.write("src/api.py", "from typing import Any as Any, TextIO as TextIO, Counter as Counter\n")
        self.check("from api import Any, TextIO, Counter\n"
                   "def f(x: TextIO, counts: Counter[str]) -> Any: return x\n")
        for typ in ("a.Any", "a.TextIO", "a.Counter[str]"):
            with self.subTest(typ=typ):
                prefix = "import api as a\n"
                self.check(prefix + f"def f(a: {typ}) -> {typ}: return a\n")
                self.check(prefix + f"class C:\n    def f(self, x: {typ}) -> None: pass\n    a: int\n")
                for source in (
                    f"def f(a: int, v: {typ}) -> None:\n    x: {typ} = v",
                    f"class C:\n    def __init__(self, a: int, v: {typ}) -> None:\n        self.x: {typ} = v",
                    f"class C:\n    a: int\n    def f(self, x: {typ}) -> None: pass",
                    f"def f(v: {typ}) -> None:\n    a = 1\n    x: {typ} = v",
                ):
                    self.check(prefix + "reveal_type(1)\n" + source + "\n",
                               unsupported=True, oracle_code="name-defined")
                self.check(prefix + f"def f(v: {typ}) -> None:\n    x: {typ} = v\n    a = 1\n",
                           unsupported=True, oracle_clean=True)
        self.check("from typing import TypeVar\nT = TypeVar('T')\n"
                   "def f(T: int, v: T) -> None:\n    x: T = v\n",
                   unsupported=True, oracle_code="valid-type")

    def test_typing_reexport_cycle(self):
        self.write("interfaces/kinds.pyi", "from typing import Any as Any\nfrom api import Item\n"
                   "def read(x: Item) -> Any: ...\n")
        self.write("interfaces/api.pyi", "from kinds import Any as Any\nclass Item: ...\n"
                   "def value() -> Any: ...\n")
        self.check("from api import Any, value\nx: Any = value()\nreveal_type(x)\n",
                   'main.py:3:13: note: Revealed type is "Any"\n')
        self.write("interfaces/kinds.pyi", "from typing import Any as Any\nfrom api import Item\n"
                   "def unused(x: Missing) -> Any: ...\n")
        self.check("reveal_type(1)\nfrom api import Any", unsupported=True)

    def test_typing_reexport_boundaries(self):
        self.write("interfaces/api.pyi", "from typing import Any as Any\n")
        prefix = "reveal_type(1)\nfrom api import Any\n"
        for source, code in (
            ("class Any: pass", "no-redef"),
            ("def f(Any: int) -> None:\n    x: Any", "valid-type"),
        ):
            with self.subTest(source=source):
                self.check(prefix + source, unsupported=True, oracle_code=code)
        for source in ("from typing import Any as A", "from api import Any as A",
                       "from api import Any\ndef f(x: Any[int]) -> None: pass",
                       "from api import Any\nfrom typing import Any",
                       "from api import Any\nfrom api import Any"):
            with self.subTest(source=source):
                self.check("reveal_type(1)\n" + source, 'main.py:1:13: note: Revealed type is "Literal[1]?"\n',
                           unsupported=True, oracle_clean=True)
        self.write("interfaces/other.pyi", "class Any: ...")
        self.check("reveal_type(1)\nfrom other import Any\ndef f(x: Any) -> int: return x",
                   unsupported=True, oracle_code="return-value")
        self.check("from other import Any\nfrom api import Any", unsupported=True, oracle_code="assignment")
        self.write("interfaces/typing.pyi", "class Any: ...")
        self.check(prefix, unsupported=True)

    def test_type_alias_callers(self):
        self.write("interfaces/kinds.pyi", "from typing import Type as Type\n")
        self.write("interfaces/api.pyi", """from kinds import Type as Type
import typing as t
class Base:
    def __init__(self, label: str) -> None: ...
class Child(Base): ...
class Other: ...
def accept(cls: Type[Base]) -> Base: ...
def narrow(cls: t.Type[Child]) -> Child: ...
def get() -> Type[Child]: ...
def instance(b: Base) -> None: ...
""")
        self.check("""import api as a
from api import accept, Base, Child, Type as F
from typing import Type
class Local(Child): pass
def make(c: Type[Child]) -> F[Base]:
    x: F[Base] = a.Child
    y: type[Base] = c
    accept(cls=Local)
    accept(Base)
    accept(a.Child)
    accept(y)
    return Child
""")
        self.check("""from api import Type as Factory, accept, narrow, get, instance, Base, Child, Other
import typing as t
from typing import Type
def check(c: Factory[Child], b: t.Type[Base], o: Type[Other], x: Base) -> type[Child]:
    reveal_type(get())
    reveal_type(accept(Child))
    reveal_type(c("ok"))
    accept(c)
    accept(Other)
    accept(x)
    accept(Child("hi"))
    narrow(Base)
    narrow(b)
    accept(o)
    instance(Child)
    c(42)
    a: Factory[Base] = Other
    bad: type[Child] = b
    return Base
""", """main.py:5:17: note: Revealed type is "type[api.Child]"
main.py:6:17: note: Revealed type is "api.Base"
main.py:7:17: note: Revealed type is "api.Child"
main.py:9:12: error: Argument 1 to "accept" has incompatible type "type[Other]"; expected "type[Base]"  [arg-type]
main.py:10:12: error: Argument 1 to "accept" has incompatible type "Base"; expected "type[Base]"  [arg-type]
main.py:11:12: error: Argument 1 to "accept" has incompatible type "Child"; expected "type[Base]"  [arg-type]
main.py:12:12: error: Argument 1 to "narrow" has incompatible type "type[Base]"; expected "type[Child]"  [arg-type]
main.py:13:12: error: Argument 1 to "narrow" has incompatible type "type[Base]"; expected "type[Child]"  [arg-type]
main.py:14:12: error: Argument 1 to "accept" has incompatible type "type[Other]"; expected "type[Base]"  [arg-type]
main.py:15:14: error: Argument 1 to "instance" has incompatible type "type[Child]"; expected "Base"  [arg-type]
main.py:16:7: error: Argument 1 to "Child" has incompatible type "int"; expected "str"  [arg-type]
main.py:17:24: error: Incompatible types in assignment (expression has type "type[Other]", variable has type "type[Base]")  [assignment]
main.py:18:24: error: Incompatible types in assignment (expression has type "type[Base]", variable has type "type[Child]")  [assignment]
main.py:19:12: error: Incompatible return value type (got "type[Base]", expected "type[Child]")  [return-value]
""")
        self.check("""from api import Base, Child, accept, Type as T
def check(Child: Base, c: T[Child]) -> None:
    accept(Child)
    wrong: Base = Base
    reveal_type(c)
""", """main.py:3:12: error: Argument 1 to "accept" has incompatible type "Base"; expected "type[Base]"  [arg-type]
main.py:4:19: error: Incompatible types in assignment (expression has type "type[Base]", variable has type "Base")  [assignment]
main.py:5:17: note: Revealed type is "type[api.Child]"
""")
        self.check("""from typing import Type
def take(c: Type[int]) -> None: pass
take(bool)
take(int)
take(str)
take(True)
take(1)
x: Type[int] = str
""", """main.py:5:6: error: Argument 1 to "take" has incompatible type "type[str]"; expected "type[int]"  [arg-type]
main.py:6:6: error: Argument 1 to "take" has incompatible type "bool"; expected "type[int]"  [arg-type]
main.py:7:6: error: Argument 1 to "take" has incompatible type "int"; expected "type[int]"  [arg-type]
main.py:8:16: error: Incompatible types in assignment (expression has type "type[str]", variable has type "type[int]")  [assignment]
""")
        self.check("""from api import Base, Child, Type
def f(x: Type[Base]) -> None:
    x = Child
    reveal_type(x)
""", 'main.py:4:17: note: Revealed type is "def (label: str) -> api.Child"\n',
                   unsupported=True, oracle_clean=True)

    def test_type_alias_boundaries(self):
        prefix = "from typing import Type as T\nreveal_type(1)\n"
        for body, code in (
            ("x: T[int, str]", "valid-type"),
            ("x: T[Missing]", "name-defined"),
            ("class T: pass", "no-redef"),
            ("def f(T: int) -> None:\n    x: T[int]", "valid-type"),
            ("def f(int: str) -> None:\n    x: T[int]", "valid-type"),
            ("class C:\n    T: int\n    x: T[int]", "valid-type"),
        ):
            with self.subTest(body=body):
                self.check(prefix + body + "\n", unsupported=True, oracle_code=code)
        for body in ("x: T", "x: T[list[int]]", "def f(x: T[int]) -> int: return x()"):
            self.check(prefix + body + "\n", 'main.py:2:13: note: Revealed type is "Literal[1]?"\n',
                       unsupported=True, oracle_clean=True)
        self.check("import typing as t\nt = 1\nx: t.Type[int]\n", unsupported=True)
        self.check("from typing_extensions import Type\nx: Type[int]\n", unsupported=True)

    def test_type_alias_dependencies(self):
        source = "reveal_type(1)\nfrom kinds import Type as T\nx: T[int] = bool\n"
        export = "from typing import Type as Type\n"
        for body in ("class Type: ...", export + "class Type: ...", export + "Type = bytes"):
            self.write("interfaces/kinds.pyi", body + "\n")
            self.check(source, unsupported=True)
        self.write("interfaces/kinds.pyi", "from typing import Type\n")
        self.check("from kinds import Type\n",
                   'main.py:1:1: error: Module "kinds" does not explicitly export attribute "Type"  [attr-defined]\n')
        self.write("interfaces/kinds.pyi", export)
        self.check("from kinds import Type as T\nclass T: pass\n", unsupported=True)
        for path in ("src/typing.py", "interfaces/typing.pyi", "site/builtins.pyi"):
            with self.subTest(path=path):
                self.write(path, "class Type: ...\nclass type: ...\n")
                self.check(source, unsupported=True)
                self.check("import typing as t\nx: t.Type[int]\n", unsupported=True)
                (self.cwd / path).unlink()

    def test_text_alias_callers(self):
        self.write("interfaces/kinds.pyi", "from typing import Text as Text\n")
        self.write("interfaces/api.pyi", """from kinds import Text as Text
import typing as t
def echo(x: Text) -> t.Text: ...
def raw(x: bytes) -> bytes: ...
def many(x: list[Text]) -> list[str]: ...
""")
        self.check("""from typing import Text
from api import Text as Label, echo, many
import typing as t
def check(x: str, y: Text, z: t.Text) -> str:
    plain: str = y
    name: Label = plain
    pair: tuple[Text, Label] = (z, x)
    names: list[Text] = many([x, name])
    return echo(name)
""")
        self.check("""import typing as t
from typing import Text as Name
from api import Text as Label, echo, raw, many
import kinds
def check(x: Name, y: t.Text, z: kinds.Text, data: bytes) -> Label:
    reveal_type(echo(x))
    reveal_type(many([z]))
    reveal_type(Label(42))
    echo(data)
    raw(y)
    a: Name = data
    b: bytes = echo(z)
    return data
""", """main.py:6:17: note: Revealed type is "str"
main.py:7:17: note: Revealed type is "list[str]"
main.py:8:17: note: Revealed type is "str"
main.py:9:10: error: Argument 1 to "echo" has incompatible type "bytes"; expected "str"  [arg-type]
main.py:10:9: error: Argument 1 to "raw" has incompatible type "str"; expected "bytes"  [arg-type]
main.py:11:15: error: Incompatible types in assignment (expression has type "bytes", variable has type "str")  [assignment]
main.py:12:16: error: Incompatible types in assignment (expression has type "str", variable has type "bytes")  [assignment]
main.py:13:12: error: Incompatible return value type (got "bytes", expected "str")  [return-value]
""")
        self.check("""from typing import Text as T, FrozenSet
import typing as t
def check(x: FrozenSet[T], d: dict[t.Text, str], p: tuple[T, ...]) -> frozenset[str]:
    a: dict[str, str] = d
    b: tuple[str, ...] = p
    return x
""")
        self.write("interfaces/kinds.pyi", "class Text: ...\n")
        self.check('from api import echo\necho("word")\n',
                   'main.py:2:6: error: Argument 1 to "echo" has incompatible type "str"; expected "Text"  [arg-type]\n')

    def test_text_alias_scope(self):
        prefix = "from typing import Text as T\nreveal_type(1)\n"
        for body, code in (
            ("def f(T: int) -> None:\n    x: T", "valid-type"),
            ("def f(T: int) -> None: T(1)", "operator"),
            ("class C:\n    T: int\n    x: T", "valid-type"),
            ("class T: pass", "no-redef"),
            ("x: T[int]", "type-arg"),
        ):
            with self.subTest(body=body):
                self.check(prefix + body + "\n", unsupported=True, oracle_code=code)
        self.check("import typing as t\nt = 1\nx: t.Text\n", unsupported=True)
        self.write("interfaces/kinds.pyi", "from typing import Text\n")
        self.check("from kinds import Text\n",
                   'main.py:1:1: error: Module "kinds" does not explicitly export attribute "Text"  [attr-defined]\n')

    def test_text_alias_dependencies(self):
        source = "reveal_type(1)\nfrom kinds import Text as T\nx: T = 'ok'\n"
        export = "from typing import Text as Text\n"
        for change in ("Text = bytes", "class Text: ...", "from typing import Unknown"):
            with self.subTest(change=change):
                self.write("interfaces/kinds.pyi", export + change + "\n")
                self.check(source, unsupported=True)
        self.write("interfaces/kinds.pyi", export)
        for path, body in (("src/typing.py", "Text = bytes"),
                           ("interfaces/typing.pyi", "class Text: ..."),
                           ("site/builtins.pyi", "class str: ...")):
            with self.subTest(path=path):
                self.write(path, body + "\n")
                self.check(source, unsupported=True)
                self.check("import typing as t\nx: t.Text\n", unsupported=True)
                (self.cwd / path).unlink()
        self.check("from typing_extensions import Text\nx: Text\n", unsupported=True)

    def test_frozen_set_callers(self):
        self.write("interfaces/kind.pyi", """from typing import FrozenSet as FrozenSet, Set as Set
""")
        self.write("interfaces/api.pyi", """from kind import FrozenSet as Keys
from typing import AbstractSet
def flags() -> Keys[bool]: ...
def numbers() -> frozenset[int]: ...
def read(x: Keys[int]) -> None: ...
def view(x: AbstractSet[int]) -> None: ...
def write(x: set[int]) -> None: ...
def narrow(x: Keys[bool]) -> None: ...
""")
        self.check("""from api import read, view, flags, numbers
from typing import FrozenSet as Frozen, AbstractSet
from kind import Set as Mutable
import kind
import typing as t
def widen(x: Frozen[bool], y: Mutable[bool]) -> frozenset[float]:
    read(x)
    view(x)
    view(y)
    return x
def freeze(x: set[int]) -> kind.FrozenSet[int]:
    return t.FrozenSet(x)
def size(x: frozenset[int]) -> int:
    return len(x)
a: Frozen[int] = flags()
b: AbstractSet[float] = numbers()
read(frozenset([True]))
read(kind.FrozenSet([1]))
""")
        self.check("""from api import flags, numbers, read, view, write, narrow
from kind import FrozenSet as Keys
import typing as t
def check(x: Keys[str], y: set[bool], z: t.AbstractSet[int]) -> frozenset[bool]:
    reveal_type(flags())
    reveal_type(numbers())
    for flag in flags():
        reveal_type(flag)
    narrow(numbers())
    read(x)
    read(y)
    read(z)
    write(numbers())
    write(y)
    bad: t.FrozenSet[str] = flags()
    return numbers()
reveal_type(frozenset([1,2]))
reveal_type(Keys(["word"]))
""", """main.py:5:17: note: Revealed type is "frozenset[bool]"
main.py:6:17: note: Revealed type is "frozenset[int]"
main.py:8:21: note: Revealed type is "bool"
main.py:9:12: error: Argument 1 to "narrow" has incompatible type "frozenset[int]"; expected "frozenset[bool]"  [arg-type]
main.py:10:10: error: Argument 1 to "read" has incompatible type "frozenset[str]"; expected "frozenset[int]"  [arg-type]
main.py:11:10: error: Argument 1 to "read" has incompatible type "set[bool]"; expected "frozenset[int]"  [arg-type]
main.py:12:10: error: Argument 1 to "read" has incompatible type "AbstractSet[int]"; expected "frozenset[int]"  [arg-type]
main.py:13:11: error: Argument 1 to "write" has incompatible type "frozenset[int]"; expected "set[int]"  [arg-type]
main.py:14:11: error: Argument 1 to "write" has incompatible type "set[bool]"; expected "set[int]"  [arg-type]
main.py:15:29: error: Incompatible types in assignment (expression has type "frozenset[bool]", variable has type "frozenset[str]")  [assignment]
main.py:16:12: error: Incompatible return value type (got "frozenset[int]", expected "frozenset[bool]")  [return-value]
main.py:17:13: note: Revealed type is "frozenset[int]"
main.py:18:13: note: Revealed type is "frozenset[str]"
""")
        self.check("""from api import read, view
from typing import FrozenSet
def check(xs: list[str], ys: set[bool]) -> FrozenSet[int]:
    read(frozenset(xs))
    view(frozenset(["foo"]))
    read(frozenset(["foo"]))
    a: FrozenSet[int] = frozenset(["foo"])
    b: frozenset[int] = frozenset()
    read(frozenset())
    return FrozenSet(["bar"])
""", """main.py:4:20: error: Argument 1 to "frozenset" has incompatible type "list[str]"; expected "Iterable[int]"  [arg-type]
main.py:5:21: error: List item 0 has incompatible type "str"; expected "int"  [list-item]
main.py:6:21: error: List item 0 has incompatible type "str"; expected "int"  [list-item]
main.py:7:36: error: List item 0 has incompatible type "str"; expected "int"  [list-item]
main.py:10:23: error: List item 0 has incompatible type "str"; expected "int"  [list-item]
""")
        self.check("""from typing import FrozenSet, Set
def change(a: FrozenSet[int], b: Set[int]) -> None:
    b.add(True)
    b.add("s")
    a.add(1)
""", """main.py:4:11: error: Argument 1 to "add" of "set" has incompatible type "str"; expected "int"  [arg-type]
main.py:5:5: error: "frozenset[int]" has no attribute "add"  [attr-defined]
""")
        self.check("from api import Keys\n",
                   'main.py:1:1: error: Module "api" does not explicitly export attribute "Keys"  [attr-defined]\n')

    def test_frozen_set_builtin_ownership(self):
        self.check("from typing import FrozenSet as F\nF(1)\n", """main.py:2:1: error: No overload variant of "frozenset" matches argument type "int"  [call-overload]
main.py:2:1: note: Possible overload variants:
main.py:2:1: note:     def [_T_co] frozenset() -> frozenset[_T_co]
main.py:2:1: note:     def [_T_co] frozenset(Iterable[_T_co], /) -> frozenset[_T_co]
""")
        self.write("interfaces/builtins.pyi", "class chr: ...\nclass range: ...\n")
        for call in ("chr(1)", "range(2)", "frozenset('abc')"):
            with self.subTest(call=call):
                self.check(f"bad: str = 1\nx = {call}\n", unsupported=True)

    def test_frozen_set_boundaries(self):
        prefix = "from typing import FrozenSet as F\nreveal_type(1)\n"
        for body, code in (
            ("x: F[int, str]", "type-arg"),
            ("x: F[Missing]", "name-defined"),
            ("class F: pass", "no-redef"),
            ("def f(F: int) -> None:\n    x: F[int]", "valid-type"),
            ("def f(frozenset: int) -> None:\n    x: frozenset[int]", "valid-type"),
            ("def f(int: str) -> None:\n    x: F[int]", "valid-type"),
            ("class C:\n    F: int\n    x: F[int]", "valid-type"),
            ("def f(x: F[int]) -> None: x.remove(1)", "attr-defined"),
        ):
            with self.subTest(body=body):
                self.check(prefix + body + "\n", unsupported=True, oracle_code=code)
        for body in ("x: F", "x: F[list[int]]", "x: F[int] = F({1})",
                     "def f(x: F[int]) -> None: x | x", "F[int]()"):
            with self.subTest(body=body):
                self.check(prefix + body + "\n", 'main.py:2:13: note: Revealed type is "Literal[1]?"\n',
                           unsupported=True, oracle_clean=True)
        self.write("interfaces/kind.pyi", "from typing import FrozenSet as FrozenSet\n")
        self.check("from kind import FrozenSet as F\nclass F: pass\n", unsupported=True)
        self.check("import typing as t\nt = 1\nx: t.FrozenSet[int]\n", unsupported=True)
        for path in ("src/typing.py", "interfaces/typing.pyi", "site/builtins.pyi"):
            with self.subTest(path=path):
                self.write(path, "class FrozenSet: ...\nclass frozenset: ...\n")
                self.check("from kind import FrozenSet as F\nx: F[int]\n", unsupported=True)
                if "builtins" in path:
                    self.check("x: frozenset[int]\n", unsupported=True)
                    self.check("reveal_type(frozenset([1]))\n", unsupported=True)
                (self.cwd / path).unlink()

    def test_forward_ref_values(self):
        self.write("interfaces/names.pyi", "from typing import ForwardRef as ForwardRef\n")
        self.write("interfaces/facade.pyi", "from names import ForwardRef as ForwardRef\n")
        self.write("interfaces/api.pyi", """from facade import ForwardRef as Ref
def build() -> Ref: ...
def accept(ref: Ref) -> Ref: ...
def text(s: str) -> None: ...
stored: Ref
""")
        self.check("""from typing import ForwardRef
from facade import ForwardRef as Alias
from api import build, accept, stored
import typing as t
import facade
def make(name: str) -> t.ForwardRef:
    return accept(Alias(name))
r: ForwardRef = make("NoSuchName")
x: Alias = accept(build())
y: facade.ForwardRef = accept(stored)
z: object = accept(facade.ForwardRef(arg="1/0"))
""")
        self.check("""from api import build, accept, text
from facade import ForwardRef as R
import typing as t
import facade
def f(r: t.ForwardRef) -> facade.ForwardRef:
    reveal_type(r)
    reveal_type(build())
    reveal_type(accept(R("Widget")))
    reveal_type(t.ForwardRef("not valid syntax!"))
    text(r)
    accept("Widget")
    accept(42)
    x: R = "Widget"
    R(42)
    R()
    return "Widget"
""", """main.py:6:17: note: Revealed type is "typing.ForwardRef"
main.py:7:17: note: Revealed type is "typing.ForwardRef"
main.py:8:17: note: Revealed type is "typing.ForwardRef"
main.py:9:17: note: Revealed type is "typing.ForwardRef"
main.py:10:10: error: Argument 1 to "text" has incompatible type "ForwardRef"; expected "str"  [arg-type]
main.py:11:12: error: Argument 1 to "accept" has incompatible type "str"; expected "ForwardRef"  [arg-type]
main.py:12:12: error: Argument 1 to "accept" has incompatible type "int"; expected "ForwardRef"  [arg-type]
main.py:13:12: error: Incompatible types in assignment (expression has type "str", variable has type "ForwardRef")  [assignment]
main.py:14:7: error: Argument 1 to "ForwardRef" has incompatible type "int"; expected "str"  [arg-type]
main.py:15:5: error: Missing positional argument "arg" in call to "ForwardRef"  [call-arg]
main.py:16:12: error: Incompatible return value type (got "str", expected "ForwardRef")  [return-value]
""")
        self.check("""from typing import ForwardRef as Ref
from api import accept
class Widget: pass
def resolve(x: "Widget") -> Widget:
    return x
def keep(ref: "Ref") -> Ref:
    return ref
def test(w: Widget, r: Ref) -> None:
    reveal_type(resolve(w))
    reveal_type(keep(r))
    accept(w)
    resolve(r)
    accept(Ref(arg="Widget"))
""", """main.py:9:17: note: Revealed type is "main.Widget"
main.py:10:17: note: Revealed type is "typing.ForwardRef"
main.py:11:12: error: Argument 1 to "accept" has incompatible type "Widget"; expected "ForwardRef"  [arg-type]
main.py:12:13: error: Argument 1 to "resolve" has incompatible type "ForwardRef"; expected "Widget"  [arg-type]
""")
        self.check("""from typing import ForwardRef as Ref
class ForwardRef: pass
def f(x: Ref) -> ForwardRef:
    return x
def g(x: ForwardRef) -> Ref:
    return x
""", """main.py:4:12: error: Incompatible return value type (got "typing.ForwardRef", expected "main.ForwardRef")  [return-value]
main.py:6:12: error: Incompatible return value type (got "main.ForwardRef", expected "typing.ForwardRef")  [return-value]
""")
        self.check("from api import Ref\n",
                   'main.py:1:1: error: Module "api" does not explicitly export attribute "Ref"  [attr-defined]\n')

    def test_forward_ref_boundaries(self):
        prefix = "from typing import ForwardRef as R\n"
        for source, code in (
            ("class R: pass", "no-redef"),
            ("x: R[int]", "type-arg"),
            ("def f(R: int) -> None:\n    x: R", "valid-type"),
            ('def f(R: int) -> None: R("X")', "operator"),
            ("class C:\n    R: int\n    x: R", "valid-type"),
            ('x: "R(1)"', "valid-type"),
            ('R(other="T")', "call-arg"),
        ):
            with self.subTest(source=source):
                self.check(prefix + "reveal_type(1)\n" + source + "\n",
                           unsupported=True, oracle_code=code)
        for source in ('R("T", True)', 'R("T", is_class=True)', 'R("T", module="m")',
                       'def read(x: R) -> str: return x.__forward_arg__'):
            with self.subTest(source=source):
                self.check(prefix + source + "\n", unsupported=True, oracle_clean=True)
        for source in ("reveal_type(R)", 'x = R("T")\nx._evaluate({}, {}, set())',
                       'class Child(R): pass', 'x: "1/0"'):
            with self.subTest(source=source):
                self.check(prefix + "bad: int = 'wrong'\n" + source + "\n", unsupported=True)

    def test_forward_ref_dependencies(self):
        self.write("interfaces/api.pyi", "from typing import ForwardRef as ForwardRef\n")
        self.check('from api import ForwardRef as F\nclass F: pass\n', unsupported=True)
        self.check('import typing as t\nt = 1\nx: t.ForwardRef\n', unsupported=True)
        self.check('from typing_extensions import ForwardRef as F\nx = F("T")\n', unsupported=True)
        for path in ("src/typing.py", "interfaces/typing.pyi", "site/builtins.pyi"):
            with self.subTest(path=path):
                self.write(path, "class ForwardRef: ...\n")
                for source in ('from api import ForwardRef as F\nx = F("T")',
                               'import typing as t\nx: t.ForwardRef'):
                    self.check("reveal_type(1)\n" + source + "\n", unsupported=True)
                (self.cwd / path).unlink()

    def test_deque_imports_and_callers(self):
        self.write("interfaces/types_api.pyi", "from typing import Deque as Deque\n")
        self.write("interfaces/facade.pyi", "from types_api import Deque as Deque\n")
        self.write("interfaces/api.pyi", """from facade import Deque as Queue
def get() -> Queue[int]: ...
def consume(q: Queue[int]) -> None: ...
def wide(q: Queue[object]) -> None: ...
def seq(q: list[int]) -> None: ...
""")
        self.check("""from api import get, consume
from typing import Deque as Queue
from facade import Deque
import typing as t
import facade
def forward(q: Queue[int]) -> facade.Deque[int]:
    consume(q)
    return q
def size(q: t.Deque[int]) -> int:
    return len(q)
items: Deque[int] = forward(get())
size(items)
""")
        self.check("""from api import get, consume, wide, seq
from facade import Deque as Q
import typing as t
import facade
def check(q: Q[bool], items: list[int], r: t.Deque[str]) -> facade.Deque[object]:
    reveal_type(get())
    reveal_type(q)
    for item in q:
        reveal_type(item)
    consume(q)
    consume(items)
    consume([1])
    consume(r)
    seq(get())
    wide(get())
    bad: Q[float] = get()
    return get()
""", """main.py:6:17: note: Revealed type is "collections.deque[int]"
main.py:7:17: note: Revealed type is "collections.deque[bool]"
main.py:9:21: note: Revealed type is "bool"
main.py:10:13: error: Argument 1 to "consume" has incompatible type "deque[bool]"; expected "deque[int]"  [arg-type]
main.py:11:13: error: Argument 1 to "consume" has incompatible type "list[int]"; expected "deque[int]"  [arg-type]
main.py:12:13: error: Argument 1 to "consume" has incompatible type "list[int]"; expected "deque[int]"  [arg-type]
main.py:13:13: error: Argument 1 to "consume" has incompatible type "deque[str]"; expected "deque[int]"  [arg-type]
main.py:14:9: error: Argument 1 to "seq" has incompatible type "deque[int]"; expected "list[int]"  [arg-type]
main.py:15:10: error: Argument 1 to "wide" has incompatible type "deque[int]"; expected "deque[object]"  [arg-type]
main.py:16:21: error: Incompatible types in assignment (expression has type "deque[int]", variable has type "deque[float]")  [assignment]
main.py:17:12: error: Incompatible return value type (got "deque[int]", expected "deque[object]")  [return-value]
""")
        self.check("from api import Queue\n",
                   'main.py:1:1: error: Module "api" does not explicitly export attribute "Queue"  [attr-defined]\n')

    def test_deque_boundaries(self):
        prefix = "from typing import Deque as Q\nreveal_type(1)\n"
        for body, error in (
            ("x: Q[int, str]", "type-arg"),
            ("x: Q[Missing]", "name-defined"),
            ("class Q: pass", "no-redef"),
            ("def f(Q: int) -> None:\n    x: Q[int]", "valid-type"),
            ("def f(int: str) -> None:\n    x: Q[int]", "valid-type"),
            ("class C:\n    Q: int\n    x: Q[int]", "valid-type"),
            ("def f(x: Q[int]) -> None: x.missing()", "attr-defined"),
        ):
            with self.subTest(body=body):
                self.check(prefix + body + "\n", unsupported=True, oracle_code=error)
        for body in ("x: Q", "x: Q[list[int]]", "x: Q[int] = Q()",
                     "def f(x: Q[int]) -> int: return x.popleft()",
                     "def f(x: Q[int]) -> None: x.append(1)"):
            with self.subTest(body=body):
                self.check(prefix + body + "\n", 'main.py:2:13: note: Revealed type is "Literal[1]?"\n',
                           unsupported=True, oracle_clean=True)
        self.write("interfaces/api.pyi", "from typing import Deque as Deque\n")
        self.check("from api import Deque as Local\nclass Local: pass\n", unsupported=True)
        self.check("import typing as t\nt = 1\nx: t.Deque[int]\n", unsupported=True)

    def test_deque_dependency_identity(self):
        self.write("interfaces/api.pyi", "from typing import Deque as Deque\n")
        for path in ("src/typing.pyi", "site/builtins.pyi", "interfaces/collections.pyi",
                     "src/collections/__init__.py"):
            with self.subTest(path=path):
                self.write(path, "class deque: ...\nclass Deque: ...\n")
                for source in ("from api import Deque as D\nx: D[int]",
                               "import typing as t\nx: t.Deque[int]"):
                    self.check("reveal_type(1)\n" + source + "\n", unsupported=True)
                (self.cwd / path).unlink()
        self.write("interfaces/api.pyi", "class Deque: ...\n")
        self.check("from api import Deque\nx: Deque[int]\n", unsupported=True, oracle_code="type-arg")

    def test_abstract_set_stub(self):
        self.write("interfaces/groups.pyi", """from typing import AbstractSet as Set
def keys() -> Set[int]: ...
def read(x: Set[int]) -> None: ...
def narrow(x: Set[bool]) -> None: ...
""")
        self.write("interfaces/views.pyi", "from typing import AbstractSet as AbstractSet\n")
        self.check("""from groups import keys, read
from views import AbstractSet as View
import typing as t
def visit(items: View[bool]) -> int:
    read(items)
    return len(items)
def promote(items: t.AbstractSet[int]) -> View[float]:
    return items
def widen(items: View[bytes]) -> View[object]:
    return items
read(keys())
""")
        self.check("""from groups import keys, narrow, read
from typing import AbstractSet as S
def visit(items: S[bool]) -> int:
    read(items)
    for i in items:
        reveal_type(i)
    return len(items)
reveal_type(keys())
narrow(keys())
read(1)
read([1, 2])
wrong: S[str] = keys()
def wrong_result(x: S[str]) -> S[int]: return x
""", """main.py:6:21: note: Revealed type is "bool"
main.py:8:13: note: Revealed type is "typing.AbstractSet[int]"
main.py:9:8: error: Argument 1 to "narrow" has incompatible type "AbstractSet[int]"; expected "AbstractSet[bool]"  [arg-type]
main.py:10:6: error: Argument 1 to "read" has incompatible type "int"; expected "AbstractSet[int]"  [arg-type]
main.py:11:6: error: Argument 1 to "read" has incompatible type "list[int]"; expected "AbstractSet[int]"  [arg-type]
main.py:12:17: error: Incompatible types in assignment (expression has type "AbstractSet[int]", variable has type "AbstractSet[str]")  [assignment]
main.py:13:47: error: Incompatible return value type (got "AbstractSet[str]", expected "AbstractSet[int]")  [return-value]
""")
        self.check("from groups import Set\n",
                   'main.py:1:1: error: Module "groups" does not explicitly export attribute "Set"  [attr-defined]\n')

    def test_abstract_set_boundaries(self):
        prefix = "from typing import AbstractSet as Keys\n"
        for source, error in (
            ("def f(x: Keys[int, str]) -> None: pass", "type-arg"),
            ("def f(x: Keys[Missing]) -> None: pass", "name-defined"),
            ("def f(x: Keys[int]) -> None: x.add(1)", "attr-defined"),
            ("def f(int: str) -> None:\n    y: Keys[int]", "valid-type"),
            ("class Keys: pass", "no-redef"),
            ("def f(Keys: int) -> None:\n    x: Keys[int]", "valid-type"),
        ):
            with self.subTest(source=source):
                self.check(prefix + "reveal_type(1)\n" + source + "\n",
                           unsupported=True, oracle_code=error)
        for source in (
            "def f(x: Keys) -> None: pass",
            "def f(x: Keys[list[int]]) -> None: pass",
            "def f(x: Keys[int]) -> None:\n    x.add(2)",
            "def f(x: Keys[int]) -> None:\n    y = x[0]",
            "def f(x: Keys[int]) -> None:\n    y = x | x",
        ):
            with self.subTest(source=source):
                self.check(prefix + "bad: int = 'bad'\n" + source + "\n", unsupported=True)
        self.check("def f(x: AbstractSet[int]) -> None: pass\n", unsupported=True,
                   oracle_code="name-defined")
        self.write("interfaces/groups.pyi", prefix + "def keys() -> Keys[int]: ...\n")
        self.write("src/typing.pyi", "class AbstractSet: ...\n")
        self.check("import groups\n", unsupported=True)

    def test_abstract_set_entire_dependency(self):
        self.write("interfaces/groups.pyi", """from typing import AbstractSet
import nested
def keys() -> AbstractSet[int]: ...
""")
        self.write("interfaces/nested.pyi", "def invalid() -> Missing: ...\n")
        self.check("from groups import keys\nreveal_type(keys())\n", unsupported=True)
        self.write("interfaces/nested.pyi", "class Valid: ...\n")
        self.write("src/builtins.pyi", "class int: ...\n")
        self.check("import groups\n", unsupported=True)

    def test_stream_stub_calls(self):
        self.write("interfaces/api.pyi", """from typing import (IO as IO, TextIO as Text, BinaryIO as BinaryIO)
def text() -> Text: ...
def raw() -> BinaryIO: ...
def take(s: IO[str], b: IO[bytes]) -> None: ...
def named(s: Text, b: BinaryIO) -> None: ...
def plain() -> IO[str]: ...
""")
        self.check("""from api import IO, BinaryIO as Raw, text, raw, take
def send(s: IO[str], b: Raw, packet: bytes) -> None:
    s.write("ok")
    b.write(packet)
    take(s, b)
take(text(), raw())
""")
        self.check("""import api
s = api.text()
b = api.raw()
reveal_type(s)
reveal_type(b)
s.write(1)
b.write("a")
api.take(s, b)
api.take(b, s)
api.named(api.plain(), b)
reveal_type(api.plain())
""", """main.py:4:13: note: Revealed type is "typing.TextIO"
main.py:5:13: note: Revealed type is "typing.BinaryIO"
main.py:6:9: error: Argument 1 to "write" of "IO" has incompatible type "int"; expected "str"  [arg-type]
main.py:7:1: error: No overload variant of "write" of "IO" matches argument type "str"  [call-overload]
main.py:7:1: note: Possible overload variants:
main.py:7:1: note:     def write(self, Buffer, /) -> int
main.py:7:1: note:     def write(self, bytes, /) -> int
main.py:9:10: error: Argument 1 to "take" has incompatible type "BinaryIO"; expected "IO[str]"  [arg-type]
main.py:9:13: error: Argument 2 to "take" has incompatible type "TextIO"; expected "IO[bytes]"  [arg-type]
main.py:10:11: error: Argument 1 to "named" has incompatible type "IO[str]"; expected "TextIO"  [arg-type]
main.py:11:13: note: Revealed type is "typing.IO[str]"
""")
        self.check("import api\ndef f(x: api.Text) -> None: pass\n",
                   unsupported=True, oracle_code="name-defined")
        self.check("from api import Text\n",
                   'main.py:1:1: error: Module "api" does not explicitly export attribute "Text"  [attr-defined]\n')

    def test_stream_identity_and_iteration(self):
        self.write("interfaces/api.pyi", """from typing import TextIO, BinaryIO
def text() -> TextIO: ...
def raw() -> BinaryIO: ...
""")
        self.check("""from api import text, raw
def read() -> None:
    for line in text():
        reveal_type(line)
    for data in raw():
        reveal_type(data)
""", """main.py:4:21: note: Revealed type is "str"
main.py:6:21: note: Revealed type is "bytes"
""")
        self.check("""from api import text
class TextIO: pass
x: TextIO = text()
""", 'main.py:3:13: error: Incompatible types in assignment (expression has type "typing.TextIO", variable has type "main.TextIO")  [assignment]\n')

    def test_stream_rejections(self):
        self.write("interfaces/nested.pyi", "def invalid() -> Missing: ...\n")
        for stub in (
            "from typing import IO as Other",
            "from typing import BinaryIO, TextIO as BinaryIO",
            "from typing import TextIO as T\nclass T: ...",
            "from typing import TextIO\ndef bad(TextIO: int) -> None: ...",
            "from typing import TextIO\ndef bad() -> TextIO[int]: ...",
            "from typing import BinaryIO\ndef bad() -> Unknown: ...",
            "from typing import IO as IO\nimport nested",
        ):
            with self.subTest(stub=stub):
                self.write("interfaces/api.pyi", stub + "\n")
                self.check("import api\n", unsupported=True)
        self.write("interfaces/api.pyi", "from typing import TextIO\ndef text() -> TextIO: ...\n")
        self.check("from api import text\ns = text()\ns.unknown()\n", unsupported=True)
        self.write("src/typing.pyi", "class TextIO: ...\n")
        self.check("import api\n", unsupported=True)

    def test_generic_class_calls(self):
        self.write("src/boxes.py", """import typing as t
T = t.TypeVar('T')
class Box(t.Generic[T]):
    def __init__(self, x: T) -> None:
        self.x = x
    def get(self) -> T: return self.x
    def put(self, x: T) -> None:
        self.x = x
""")
        self.check("""from boxes import Box as B
x = B(1)
y = B[str]("s")
reveal_type(x)
reveal_type(y.get())
x.put("s")
y.x = 1
b: B[object] = B(1)
bad: B[object] = x
B[str](1)
""", """main.py:4:13: note: Revealed type is "boxes.Box[int]"
main.py:5:13: note: Revealed type is "str"
main.py:6:7: error: Argument 1 to "put" of "Box" has incompatible type "str"; expected "int"  [arg-type]
main.py:7:7: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:9:18: error: Incompatible types in assignment (expression has type "Box[int]", variable has type "Box[object]")  [assignment]
main.py:10:8: error: Argument 1 to "Box" has incompatible type "int"; expected "str"  [arg-type]
""")

        self.check("""from boxes import Box
def take(x: Box[object]) -> None: pass
take(Box(1))
def read(x: Box[int]) -> int: return x.get()
read(Box("oops"))
""", """main.py:5:10: error: Argument 1 to "Box" has incompatible type "str"; expected "int"  [arg-type]
""")

    def test_generic_class_inheritance(self):
        self.write("interfaces/lib.pyi", """from typing import Generic as G, TypeVar
K = TypeVar("K")
V = TypeVar("V")
class Pair(G[K, V]):
    first: K
    def __init__(self, key: K, value: V) -> None: ...
    def get(self) -> V: ...
    def put(self, val: V) -> None: ...
class Swap(Pair[V, K], G[K, V]): ...
class Key: ...
def make() -> Pair[Key, int]: ...
""")
        self.write("src/bridge.py", "from lib import Swap, Pair, Key, make\n")
        self.check("""import bridge
class C(bridge.Swap[str, int]): pass
p = C(1, "s")
reveal_type(p.get())
reveal_type(p.first)
p.put(1)
x: bridge.Pair[int, str] = p
y: bridge.Pair[str, int] = p
reveal_type(bridge.make())
q = bridge.Pair[bridge.Key, int](bridge.Key(), 1)
reveal_type(q)
""", """main.py:4:13: note: Revealed type is "str"
main.py:5:13: note: Revealed type is "int"
main.py:6:7: error: Argument 1 to "put" of "Pair" has incompatible type "int"; expected "str"  [arg-type]
main.py:8:28: error: Incompatible types in assignment (expression has type "C", variable has type "Pair[str, int]")  [assignment]
main.py:9:13: note: Revealed type is "lib.Pair[lib.Key, int]"
main.py:11:13: note: Revealed type is "lib.Pair[lib.Key, int]"
""")
        self.check("""from lib import Swap
class Child(Swap[str, int]):
    def get(self) -> str: return "ok"
""")
        self.check("""from lib import Swap
class Child(Swap[str, int]):
    def get(self) -> int: return 1
""", unsupported=True, oracle_code="override")

    def test_generic_class_variance(self):
        self.write("interfaces/lib.pyi", """from typing import Generic, TypeVar
T = TypeVar('T', covariant=True)
U = TypeVar('U', contravariant=True)
class Source(Generic[T]):
    @property
    def value(self) -> T: ...
class Sink(Generic[U]):
    def put(self, x: U) -> None: ...
""")
        self.check("""from lib import Source, Sink
class A: pass
class B(A): pass
source: Source[B]
sink: Sink[A]
wide: Source[A] = source
narrow: Sink[B] = sink
bad: Source[B] = wide
other: Sink[A] = narrow
reveal_type(source.value)
narrow.put(A())
""", """main.py:8:18: error: Incompatible types in assignment (expression has type "Source[A]", variable has type "Source[B]")  [assignment]
main.py:9:18: error: Incompatible types in assignment (expression has type "Sink[B]", variable has type "Sink[A]")  [assignment]
main.py:10:13: note: Revealed type is "main.B"
main.py:11:12: error: Argument 1 to "put" of "Sink" has incompatible type "A"; expected "B"  [arg-type]
""")

    def test_generic_class_invalid_positions(self):
        self.check("""from typing import Generic, TypeVar
T = TypeVar("T", covariant=True)
U = TypeVar("U", contravariant=True)
class A(Generic[T]):
    def __init__(self, x: T) -> None: pass
    def f(self, x: T) -> None: pass
class B(Generic[U]):
    def g(self) -> U: raise ValueError()
class C(A[U]): pass
""", """main.py:6:20: error: Cannot use a covariant type variable as a parameter  [misc]
main.py:8:20: error: Cannot use a contravariant type variable as return type  [misc]
main.py:9:1: error: Variance of TypeVar "U" incompatible with variance in parent type  [type-var]
""")

    def test_multiple_generic_paths_are_atomic(self):
        self.write("interfaces/api.pyi", """from typing import Generic, TypeVar
T = TypeVar("T")
class Box(Generic[T]):
    def read(self) -> T: ...
class Left(Box[int]): ...
class Right(Box[int]): ...
class Diamond(Left, Right): ...
""")
        self.check("from api import Diamond\nx: str = 1\nreveal_type(Diamond().read())\n",
                   unsupported=True, oracle_code="assignment")

    def test_generic_class_atomic(self):
        prefix = """from typing import Generic, TypeVar
T = TypeVar('T')
U = TypeVar('U')
class Box(Generic[T]): pass
"""
        for suffix, code in (
            ("class C(Generic[T, T]): pass", "misc"),
            ("class C(Generic[int]): pass", "misc"),
            ("class C(Box[T], Generic[U]): pass", "misc"),
            ("x: Box[int, str]", "type-arg"),
            ("x: Box[T]", "valid-type"),
            ("x: Box[list[int]]", None),
            ("x: Box[Box[int]]", None),
            ("class C(Generic[T]):\n    x: U", "valid-type"),
            ("V = TypeVar('V', covariant=True, contravariant=True)", "misc"),
            ("V = TypeVar('V', covariant=True)\nclass C(Generic[V]):\n    value: V", None),
        ):
            with self.subTest(suffix=suffix):
                if code:
                    self.check(prefix + 'reveal_type(1)\n' + suffix + '\n', unsupported=True,
                               oracle_code=code)
                else:
                    self.check(prefix + suffix + '\n', unsupported=True, oracle_clean=True)
        self.write("interfaces/typing.pyi", "Generic: int\nTypeVar: int\n")
        self.check(prefix + 'x: Box[int]\n', unsupported=True)

    def test_generic_calls(self):
        self.write("src/lib.py", """from typing import TypeVar as TV
T = TV("T")
U = TV("U")
def choose(x: T, y: T) -> T: return x
def second(x: T, y: U) -> U: return y
def keep(x: T, count: int) -> T: return x
def identity(x: T) -> T: return x
""")
        self.check("""import lib
from lib import identity as echo, choose, second
class Base: pass
class A(Base): pass
class B(Base): pass
reveal_type(choose(A(), B()))
reveal_type(choose(1, "a"))
reveal_type(choose(1, 1.0))
reveal_type(second(y="ok", x=1))
reveal_type(echo([1, 2]))
reveal_type(lib.identity(second("", 1)))
""", """main.py:6:13: note: Revealed type is "main.Base"
main.py:7:13: note: Revealed type is "object"
main.py:8:13: note: Revealed type is "float"
main.py:9:13: note: Revealed type is "str"
main.py:10:13: note: Revealed type is "list[int]"
main.py:11:13: note: Revealed type is "int"
""")
        self.check("""import lib
from lib import second, choose
a: str = second("x", 1)
b: int = choose(1, "s")
c: str = lib.keep("hello", "oops")
""", """main.py:3:10: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:4:10: error: Incompatible types in assignment (expression has type "object", variable has type "int")  [assignment]
main.py:5:28: error: Argument 2 to "keep" has incompatible type "str"; expected "int"  [arg-type]
""")

    def test_generic_scope(self):
        self.write("interfaces/lib.pyi", """from typing import TypeVar
T = TypeVar("T")
def identity(x: T) -> T: ...
""")
        self.write("src/other.py", "import typing as t\nT = t.TypeVar('T')")
        self.write("src/bridge.py", """from lib import T, identity
from other import T as S
def select(x: T, y: S) -> S:
    temp: S = identity(y)
    return temp
""")
        self.check("""from bridge import select
reveal_type(select(1, 'ok'))
reveal_type(select('a', 7))
""", """main.py:2:13: note: Revealed type is "str"
main.py:3:13: note: Revealed type is "int"
""")
        self.check("""from lib import T
from other import T as S
def wrong(x: T, y: S) -> S: return x
""", 'main.py:3:36: error: Incompatible return value type (got "T", expected "S")  [return-value]\n')

    def test_generic_factory_tuple_and_literal_calls(self):
        self.write("interfaces/api.pyi", """from typing import Literal, Self, TypeVar
T = TypeVar("T")
class Base:
    @classmethod
    def make(cls) -> Self: ...
class Child(Base): ...
def digits() -> tuple[int, ...]: ...
def tag(x: T, label: Literal["ok"]) -> T: ...
""")
        caller = """from api import Child, digits, tag
reveal_type(tag(Child.make(), "ok"))
reveal_type(tag(digits(), "ok"))
reveal_type(tag(1, "no"))
"""
        self.check(caller, """main.py:2:13: note: Revealed type is "api.Child"
main.py:3:13: note: Revealed type is "tuple[int, ...]"
main.py:4:13: note: Revealed type is "int"
main.py:4:20: error: Argument 2 to "tag" has incompatible type "Literal['no']"; expected "Literal['ok']"  [arg-type]
""")
        self.write("interfaces/typing.pyi", "TypeVar: int\n")
        self.check("bad: str = 1\n" + caller, unsupported=True)

    def test_legacy_and_modern_generic_dependencies(self):
        for shape, key in (("tuple[int, ...]", "int | Literal['x']"),
                           ("Items[int, ...]", "t.Union[int, Literal['x']]"),
                           ("t.Tuple[int, ...]", "Union[int, Literal['x']]")):
            with self.subTest(shape=shape):
                self.write("interfaces/api.pyi", f"""import typing as t
from typing import TypeVar, Tuple as Items, Union, Literal
T = TypeVar("T")
def items() -> {shape}: ...
def pick(value: T, key: {key}) -> T: ...
""")
                caller = """from api import items, pick
reveal_type(pick(items(), "x"))
reveal_type(pick(1, "z"))
"""
                self.check(caller, """main.py:2:13: note: Revealed type is "tuple[int, ...]"
main.py:3:13: note: Revealed type is "int"
main.py:3:21: error: Argument 2 to "pick" has incompatible type "Literal['z']"; expected "int | Literal['x']"  [arg-type]
""")
                for module in ("typing", "builtins"):
                    path = f"interfaces/{module}.pyi"
                    self.write(path, "Tuple: int\n")
                    self.check("bad: int = 'x'\n" + caller, unsupported=True)
                    (self.cwd / path).unlink()

    def test_upper_bound_identity(self):
        self.write("interfaces/models.pyi", "class Base: ...\nclass Derived(Base): ...\n")
        self.write("interfaces/variables.pyi", """from typing import TypeVar
from models import Base as Parent
T = TypeVar("T", bound=Parent)
""")
        self.write("interfaces/api.pyi", """from variables import T as Alias
def keep(x: Alias) -> Alias: ...
""")
        self.write("interfaces/front.pyi", "from api import keep as keep\n")
        caller = """from models import Derived
from front import keep
class Base: pass
reveal_type(keep(Derived()))
keep(Base())
"""
        self.check(caller, """main.py:4:13: note: Revealed type is "models.Derived"
main.py:5:1: error: Value of type variable "Alias" of "keep" cannot be "Base"  [type-var]
""")
        self.write("interfaces/models.pyi", "class Base: ...\nclass Derived: ...\n")
        self.check(caller, """main.py:4:13: error: Value of type variable "Alias" of "keep" cannot be "Derived"  [type-var]
main.py:4:13: note: Revealed type is "models.Derived"
main.py:5:1: error: Value of type variable "Alias" of "keep" cannot be "Base"  [type-var]
""")

    def test_paramspec_import(self):
        source = """from collections.abc import Callable as Fn
from typing import ParamSpec, TypeVar
P = ParamSpec("P")
T = TypeVar("T")
def wrap(fn: Fn[P, T], /) -> Fn[P, T]: ...
def label(x: int, /, *, flag: str) -> str: ...
"""
        self.write("interfaces/api.pyi", source)
        self.write("interfaces/facade.pyi", "from api import wrap as wrap, label as label\n")
        prefix = "from facade import wrap as keep, label as show\n"
        self.check(prefix + 's: str = keep(show)(1, flag="ok")\n')
        self.check(prefix + 'g = keep(show)\ng(1, flag=1)\ng(x=1, flag="ok")\n',
                   'main.py:3:11: error: Argument "flag" has incompatible type "int"; expected "str"  [arg-type]\n'
                   'main.py:4:1: error: Unexpected keyword argument "x"  [call-arg]\n')
        for old, new in (
            ('TypeVar("T")', 'TypeVar("T", bound=int)'),
            ('ParamSpec("P")', 'ParamSpec("Q")'),
            ('ParamSpec("P")', 'TypeVar("P")'),
            ('-> Fn[P, T]', '-> Fn[T, P]'),
            ('-> Fn[P, T]', '-> Fn[P, int]'),
            ('def wrap', 'Q = ParamSpec("Q")\ndef wrap'),
            ('def wrap', 'U = TypeVar("U")\ndef wrap'),
            ('def wrap', 'def unrelated(x: Unknown) -> int: ...\ndef wrap'),
        ):
            with self.subTest(change=new):
                changed = source.replace(old, new)
                if new.startswith("Q ="):
                    changed = changed.replace("-> Fn[P, T]", "-> Fn[Q, T]")
                if new.startswith("U ="):
                    changed = changed.replace("-> Fn[P, T]", "-> Fn[P, U]")
                self.write("interfaces/api.pyi", changed)
                self.check('bad: str = 1\n' + prefix + 'keep(show)()\n', unsupported=True)

    def test_upper_bound_projections(self):
        self.write("interfaces/api.pyi", """from collections.abc import Callable
from typing import Any, TypeVar
F = TypeVar("F", bound=Callable[..., Any])
C = TypeVar("C", bound=type[Base])
class Base: ...
def wrap(x: F) -> F: ...
def select(x: C, enabled: bool = False) -> C: ...
""")
        prefix = """from api import Base, wrap, select
class Child(Base): pass
class Other: pass
def label(x: int) -> str: return "ok"
"""
        self.check(prefix + """a: type[Child] = select(Child)
b: Child = select(Child)()
c: str = wrap(label)(x=2)
d: Child = wrap(Child)()
e: Child = select(Child, enabled=True)()
""")
        self.check(prefix + """reveal_type(wrap(label))
reveal_type(select(Child))
f = wrap(label)
k = select(Child)
reveal_type(f(1))
reveal_type(k())
wrap(1)
select(Other)
select(Child())
wrap(label)("bad")
""", """main.py:5:13: note: Revealed type is "def (x: int) -> str"
main.py:6:13: note: Revealed type is "def () -> main.Child"
main.py:9:13: note: Revealed type is "str"
main.py:10:13: note: Revealed type is "main.Child"
main.py:11:1: error: Value of type variable "F" of "wrap" cannot be "int"  [type-var]
main.py:12:1: error: Value of type variable "C" of "select" cannot be "type[Other]"  [type-var]
main.py:13:1: error: Value of type variable "C" of "select" cannot be "Child"  [type-var]
main.py:14:13: error: Argument 1 to "label" has incompatible type "str"; expected "int"  [arg-type]
""")

        self.check(prefix + """def optional(x: int = 1) -> str: return "ok"
class Required(Base):
    def __init__(self, n: int) -> None: pass
f = wrap(optional)
s: str = f()
k = select(Required)
k("bad")
k()
""", """main.py:11:3: error: Argument 1 has incompatible type "str"; expected "int"  [arg-type]
main.py:12:1: error: Too few arguments  [call-arg]
""")

    def test_upper_bound_refusal(self):
        caller = "bad: str = 1\nfrom api import echo\necho(1)\n"
        for bound, extra in (
            ("Missing", ""), ("type[Missing]", ""), ("type[Base]", "type = 1"),
            ("type[Base]", "class type: ..."), ("Base", "Base = 1"),
            ("Callable[..., Any]", "class Callable: ..."), ("Callable[..., Any]", ""),
            ("Base", "U = TypeVar('U', bound=Missing)"), ("T", ""),
            ("Base, str", ""), ("Base, covariant=True", ""),
        ):
            with self.subTest(bound=bound, extra=extra):
                self.write("interfaces/api.pyi", f"""from typing import TypeVar, Any
class Base: ...
T = TypeVar("T", bound={bound})
def echo(x: T) -> T: ...
{extra}
""")
                self.check(caller, unsupported=True)
        self.write("interfaces/api.pyi", """from typing import TypeVar, Any
from collections.abc import Callable
T = TypeVar("T", bound=Callable[..., Any])
def echo(x: T) -> T: ...
""")
        self.write("src/collections/__init__.pyi", "")
        self.check(caller, unsupported=True)
        (self.cwd / "src/collections/__init__.pyi").unlink()
        self.check("from api import echo\necho(1)\n", """main.py:2:1: error: Value of type variable "T" of "echo" cannot be "int"  [type-var]
""")

    def test_generic_atomic(self):
        prefix = "from typing import TypeVar\n"
        self.check(prefix + "T = TypeVar('T', bound=int)\ndef f(x: T) -> T: return x\n")
        self.check(prefix + "T = TypeVar('T', bound=Later)\nclass Later: pass\n",
                   unsupported=True, oracle_code="used-before-def")
        self.check(prefix + """T = TypeVar('T', int, str)
def echo(x: T) -> T: return x
reveal_type(echo(True))
reveal_type(echo("ok"))
echo(1.5)
""", """main.py:4:13: note: Revealed type is "int"
main.py:5:13: note: Revealed type is "str"
main.py:6:1: error: Value of type variable "T" of "echo" cannot be "float"  [type-var]
""")
        prefix += "T = TypeVar('T')\n"
        self.check(prefix + """value: T
def f() -> T: raise ValueError()
U = TypeVar('Other')
""", """main.py:3:8: error: Type variable "main.T" is unbound  [valid-type]
main.py:3:8: note: (Hint: Use "Generic[T]" or "Protocol[T]" base class to bind "T" inside a class)
main.py:3:8: note: (Hint: Use "T" in function signature to bind "T" inside a function)
main.py:4:12: error: A function returning TypeVar should receive at least one argument containing the same TypeVar  [type-var]
main.py:5:1: error: String argument 1 "Other" to TypeVar(...) does not match variable name "U"  [misc]
""")
        for source in ("U = TypeVar('Other')\nx: U", "value: T\nreveal_type(value)",
                       "T = 1", "def f(x: list[T]) -> T: return x[0]",
                       "def f(x: T) -> T: return x\nf([])"):
            with self.subTest(source=source):
                self.check("bad: str = 1\n" + prefix + source,
                           unsupported=True, oracle_code="assignment")
        self.write("interfaces/typing.pyi", "TypeVar: int")
        self.check("bad: str = 1\n" + prefix + "def f(x: T) -> T: return x",
                   unsupported=True)

    def test_grouped_cycle(self):
        self.write("interfaces/front.pyi", """from back import (
    make as make,
    Item as Item,
)
class Key: ...
""")
        self.write("interfaces/back.pyi", """from front import (Key as K,)
class Item: ...
def make(k: K) -> Item: ...
""")
        self.check("""from front import (Key, Item, make)
def f(k: Key) -> Item:
    reveal_type(make(k))
    make(1)
    return make(k)
""", """main.py:3:17: note: Revealed type is "back.Item"
main.py:4:10: error: Argument 1 to "make" has incompatible type "int"; expected "Key"  [arg-type]
""")

    def test_verified_typing_facade(self):
        api = """from typing_extensions import Self as Result, TypeAlias as Alias
class Ticket:
    def __new__(cls, code: Code) -> Result: ...
class Code: ...
Data: Alias = Ticket | Code
def save(value: Data) -> None: ...
"""
        source = """from api import Ticket, Code, save
class Kid(Ticket): pass
reveal_type(Kid(Code()))
save(Code())
save(1)
Kid("bad")
"""
        expected = """main.py:3:13: note: Revealed type is "main.Kid"
main.py:5:6: error: Argument 1 to "save" has incompatible type "int"; expected "Ticket | Code"  [arg-type]
main.py:6:5: error: Argument 1 to "Kid" has incompatible type "str"; expected "Code"  [arg-type]
"""
        self.write("interfaces/api.pyi", api)
        self.check(source, expected)
        # A MYPYPATH replacement of a library module is a shadow, not a
        # dependency. Compare the actual forwarding stub as a typeshed overlay.
        facade = "from typing import (Self as Self, TypeAlias as TypeAlias, Text as Text,)\n"
        guarded = """import sys
if sys.version_info >= (3, 13):
    from typing import TypeIs as TypeIs
elif sys.version_info >= (3, 12):
    from typing import (Self as Self,)
else:
    from typing import Any as Any
from typing import TypeAlias as TypeAlias
"""
        missing = 'interfaces/api.pyi:1:1: error: Module "typing_extensions" has no attribute "Self"  [attr-defined]\n'
        private = 'interfaces/api.pyi:1:1: error: Module "typing_extensions" does not explicitly export attribute "Self"  [attr-defined]\n'
        if COMPARE:
            import shutil
            import mypy
            overlay = self.cwd / "typeshed"
            shutil.copytree(Path(mypy.__file__).parent / "typeshed", overlay)
        for stub, extra in (
            (facade, ""),
            (facade.replace("Self as Self", "Self"), private),
            (guarded, ""),
            (guarded.replace(">= (3, 12)", "> (3, 12)"), missing),
            (guarded.replace("Self as Self", "Self"), private),
            ("import sys\nif sys.version_info < (3, 12):\n    from typing import Any as Any\n"
             "else:\n    " + facade, ""),
        ):
            with self.subTest(stub=stub):
                self.write("site/typing_extensions.pyi", stub)
                if extra:
                    self.check(source, unsupported=True)
                else:
                    self.check("from api import Ticket, Code, save\nsave(Ticket(Code()))\n")
                    self.check(source, expected)
                if COMPARE:
                    (overlay / "stdlib/typing_extensions.pyi").write_text(stub)
                    ref = subprocess.run([sys.executable, "-m", "mypy", *FLAGS, "--custom-typeshed-dir",
                                          overlay, "--no-incremental", "main.py"], cwd=self.cwd,
                                         env=dict(os.environ, MYPYPATH="src:interfaces"),
                                         capture_output=True, text=True, timeout=30)
                    self.assertEqual((ref.returncode, ref.stdout, ref.stderr), (1, extra + expected, ""))

        self.write("site/typing_extensions.pyi",
                   guarded.replace("sys.version_info >= (3, 12)", 'sys.platform == "win32"'))
        self.check(source, expected, platform="win32")
        self.check(source, unsupported=True, platform="linux")
        self.check(source, unsupported=True)

    def test_version_facade_boundaries(self):
        caller = "bad: str = 1\nfrom api import Ticket\nreveal_type(Ticket(1))\n"
        self.write("interfaces/api.pyi", """from typing_extensions import Self
class Ticket:
    def __new__(cls, code: int) -> Self: ...
""")
        path = "site/typing_extensions.pyi"
        valid = """import sys
if sys.version_info >= (3, 12):
    from typing import Self as Self
"""
        self.write(path, valid.replace("3, 12", "3, 8"))
        self.check("from api import Ticket\nTicket(1)\n")
        for stub in (
            valid.replace("import sys\n", ""), valid.replace("import sys", "import other as sys"),
            valid.replace("import sys", "import sys\nsys = 1"), valid.replace("12", "limit"),
            valid.replace("12", "12, 0"), valid.replace("version_info", "platform"),
            valid.replace("Self as Self", "Any as Self"), valid.replace("Self as Self", "Self as sys"),
            valid + "    from typing import Unknown as Unknown",
            valid + "    from typing import ClassVar as Hidden",
            valid + "    from typing import Text", valid + "    from typing import Any as Text",
            valid + "    from typing import Self as Self",
            valid + "    class Extra: ...", valid + "from elsewhere import Anything",
            valid + "else:\n    from typing import (TypeIs as ,)",
            valid + "else:\n    class Extra: ...", valid + "else:\n    from typing import Self as Wrong",
            valid + "elif sys.version_info >= (3, limit):\n    from typing import Any as Any",
            valid + "import sys", "import sys\nfrom typing import Self as Self",
        ):
            with self.subTest(stub=stub):
                self.write(path, stub)
                self.check(caller, unsupported=True)
        self.write(path, valid)
        for name in ("src/sys.pyi", "interfaces/sys.pyi", "site/typing.pyi"):
            with self.subTest(name=name):
                self.write(name, "version_info: str\n")
                self.check(caller, unsupported=True)
                (self.cwd / name).unlink()

    def test_unproven_typing_facades(self):
        caller = 'bad: str = 1\nfrom api import Ticket\nreveal_type(Ticket(1))\n'
        api = """from typing_extensions import Self
class Ticket:
    def __new__(cls, code: int) -> Self: ...
"""
        self.write("interfaces/api.pyi", api)
        path = "interfaces/typing_extensions.pyi"
        valid = "from typing import Self as Self\n"
        self.write(path, valid + "#" * (256 * 1024))
        self.check(caller, unsupported=True)
        for stub in ("", "Self: int", "class Self: ...", "from typing import Self",
                     "from typing import Any as Self", "from typing import TypeAlias as TypeAlias",
                     "from typing_extensions import Self as Self", "from other import Self as Self",
                     valid + "class Extra: ...", valid + "Self: str", valid + "from typing import Unknown",
                     valid + "from typing import TypeAlias as Other", valid + "# type: ignore\n",
                     valid + "from typing import Text", valid + "from typing import Any as Text",
                     valid + "if False:\n    class Extra: ...",
                     valid + "from unknown import name", valid + valid):
            with self.subTest(stub=stub):
                self.write(path, stub)
                self.check(caller, unsupported=True)
        self.write(path, valid)
        for name in ("src/typing_extensions.pyi", "site/typing_extensions.pyi",
                     "interfaces/typing_extensions/__init__.pyi", "site/typing.pyi", "src/builtins.pyi"):
            with self.subTest(name=name):
                self.write(name, valid)
                self.check(caller, unsupported=True)
                (self.cwd / name).unlink()
        for member in ("TypeAlias", "deprecated", "disjoint_base", "Missing"):
            self.write("interfaces/api.pyi", api.replace("import Self", f"import Self, {member}"))
            self.check(caller, unsupported=True)

    def test_grouped_reexports(self):
        self.write("interfaces/tools/_core.pyi", """class Key: ...
def lookup(key: Key, limit: int) -> str: ...
LIMIT: int
""")
        self.write("interfaces/tools/__init__.pyi", """from ._core import (
    Key as Key,
    lookup as lookup,
    LIMIT as LIMIT,
)
""")
        self.check("""from tools import (
    Key as Token,
    lookup as find,
    LIMIT as size,
)
import tools as api
def f(k: Token) -> None:
    reveal_type(find(k, size))
    reveal_type(api.lookup(k, api.LIMIT))
    find(1, size)
    find(k, limit="bad")
    bad: str = size
""", """main.py:8:17: note: Revealed type is "str"
main.py:9:17: note: Revealed type is "str"
main.py:10:10: error: Argument 1 to "lookup" has incompatible type "int"; expected "Key"  [arg-type]
main.py:11:19: error: Argument "limit" to "lookup" has incompatible type "str"; expected "int"  [arg-type]
main.py:12:16: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
""")

    def test_grouped_private(self):
        self.write("interfaces/inner.pyi", "def read(x: int) -> str: ...\nVALUE: int\n")
        self.write("interfaces/api.pyi", "from inner import (read as fetch, VALUE)\n")
        self.check("""from api import (
    fetch as get,
    VALUE,
)
reveal_type(get(VALUE))
get("bad")
""", """main.py:1:1: error: Module "api" does not explicitly export attribute "fetch"  [attr-defined]
main.py:1:1: error: Module "api" does not explicitly export attribute "VALUE"  [attr-defined]
main.py:5:13: note: Revealed type is "str"
main.py:6:5: error: Argument 1 to "read" has incompatible type "str"; expected "int"  [arg-type]
""")

    def test_grouped_missing(self):
        self.write("interfaces/api.pyi", '__all__ = ["size"]\nsize: int\n')
        self.check("""from api import (
    unknown as a,
    size,
    absent,
)
reveal_type(size)
""", """main.py:1:1: error: Module "api" has no attribute "unknown"  [attr-defined]
main.py:1:1: error: Module "api" has no attribute "absent"  [attr-defined]
main.py:6:13: note: Revealed type is "int"
""")

    def test_grouped_unresolved_module(self):
        self.check("""from nowhere_xyz import (
    limit as count,
    read,
)
reveal_type(count)
""", """main.py:1:1: error: Cannot find implementation or library stub for module named "nowhere_xyz"  [import-not-found]
main.py:1:1: note: See https://mypy.readthedocs.io/en/stable/running_mypy.html#missing-imports
main.py:5:13: note: Revealed type is "Any"
""")

    def test_grouped_local(self):
        self.write("interfaces/api.pyi", "def read(x: int) -> str: ...\n")
        self.check("""def f(i: int) -> str:
    from api import (
        read as fetch,
    )
    fetch("bad")
    return fetch(i)
""", """main.py:5:11: error: Argument 1 to "read" has incompatible type "str"; expected "int"  [arg-type]
""")

    def test_grouped_shadowing(self):
        self.write("interfaces/api.pyi", "def read(x: int) -> str: ...\nsize: int\n")
        prefix = "from api import (read as get,)\n"
        self.check(prefix + """def f(get: int) -> None:
    reveal_type(get)
reveal_type(get(1))
""", """main.py:3:17: note: Revealed type is "int"
main.py:4:13: note: Revealed type is "str"
""")
        self.check(prefix + "def f(get: int) -> None:\n    get(1)\n",
                   unsupported=True, oracle_code="operator")
        self.check(prefix + "get = 1\nget(1)\n", unsupported=True, oracle_code="assignment")
        self.check("from api import (read as int,)\nx: int = 1\n",
                   unsupported=True, oracle_code="valid-type")
        self.write("interfaces/typing_extensions.pyi", "Self: int\n")
        self.write("interfaces/lib.pyi", "from typing_extensions import (Self,)\nclass Key: ...\n")
        self.check("from lib import (Key,)\n", unsupported=True)

    def test_grouped_boundaries(self):
        malformed = "from api import (\n    size as ,\n)"
        self.write("interfaces/api.pyi", "size: int\nlimit: int\n")
        for stmt in ("from api import ()", "from api import (*)", "import (api)",
                     "from api import (size),", "from api import (size,,limit)",
                     "from api import size,", "from api import ((size))",
                     "from api import (size as n, limit as n)",
                     "def f() -> None:\n    from api import (size, limit)",
                     malformed):
            with self.subTest(stmt=stmt):
                self.check("bad: str = 1\n" + stmt + "\n", unsupported=True)
        self.write("main.py", "bad: str = 1\n" + malformed + "\n")
        run = subprocess.run([ROOT.parent / "check", "--cli", "--explain-unsupported",
                              *self.args, "main.py"], cwd=self.cwd, capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout, run.stderr),
                         (3, "", "UNSUPPORTED\nmain.py:3:13: expected identifier\n"))

    def test_datetime_intrinsic(self):
        self.check("""from datetime import date, datetime, time
def check(obj: object, stamp: datetime) -> None:
    day: date = stamp
    reveal_type(stamp.year)
    reveal_type(stamp.minute)
    if isinstance(obj, (int, float, date, datetime)):
        reveal_type(obj)
    if isinstance(obj, time):
        reveal_type(obj)
        reveal_type(obj.tzinfo)
    bad: time = stamp
""", """main.py:4:17: note: Revealed type is "int"
main.py:5:17: note: Revealed type is "int"
main.py:7:21: note: Revealed type is "int | float | datetime.date"
main.py:9:21: note: Revealed type is "datetime.time"
main.py:10:21: note: Revealed type is "datetime.tzinfo | None"
main.py:11:17: error: Incompatible types in assignment (expression has type "datetime", variable has type "time")  [assignment]
""")
        self.write("src/events.py", "from datetime import datetime as Stamp\n")
        self.check("""from events import Stamp
from datetime import date as Day, tzinfo
def read(t: Stamp) -> Day:
    zone: tzinfo | None = t.tzinfo
    reveal_type(t)
    return t
""", 'main.py:5:17: note: Revealed type is "datetime.datetime"\n')

    def test_optional_member_paths(self):
        self.check("""from datetime import time, tzinfo
def read(x: object, other: time) -> None:
    if isinstance(x, time):
        if x.tzinfo:
            reveal_type(x.tzinfo)
            reveal_type(other.tzinfo)
        else:
            reveal_type(x.tzinfo)
        reveal_type(x.tzinfo)
def zone(x: time) -> tzinfo:
    if not x.tzinfo:
        raise ValueError
    return x.tzinfo
def bad(x: time) -> tzinfo:
    if x.tzinfo:
        return x.tzinfo
    return x.tzinfo
""", """main.py:5:25: note: Revealed type is "datetime.tzinfo"
main.py:6:25: note: Revealed type is "datetime.tzinfo | None"
main.py:8:25: note: Revealed type is "datetime.tzinfo | None"
main.py:9:21: note: Revealed type is "datetime.tzinfo | None"
main.py:17:12: error: Incompatible return value type (got "tzinfo | None", expected "tzinfo")  [return-value]
""")

    def test_optional_member_atomic(self):
        prefix = """from datetime import time
bad: str = 1
def f(x: time, y: time) -> None:
    reveal_type(x)
"""
        for stmt in ("if x.tzinfo.missing:\n        pass", "if x.hour:\n        pass",
                     "if x.tzinfo:\n        pass\n    x = y",
                     "if x.tzinfo:\n        pass\n    x.tzinfo = None"):
            with self.subTest(stmt=stmt):
                self.check(prefix + "    " + stmt, unsupported=True)

    def test_datetime_read_only_components(self):
        self.check("""from datetime import datetime, time
def change(x: time, y: datetime) -> None:
    x.hour = 4
    y.year = 2020
""", """main.py:3:5: error: Property "hour" defined in "time" is read-only  [misc]
main.py:4:5: error: Property "year" defined in "date" is read-only  [misc]
""")

    def test_datetime_time_constructor(self):
        self.write("src/events.py", """from datetime import date, datetime, time
def record(value: time) -> time:
    return value
""")
        self.check("""from datetime import time as Clock, timezone as Zone, tzinfo
from events import record
import datetime as dt
def build(zone: tzinfo | None) -> Clock:
    utc: tzinfo = Zone.utc
    record(Clock())
    record(Clock(0, 1, 2, 3, None, fold=1))
    record(Clock(hour=True, tzinfo=zone))
    reveal_type(dt.timezone.utc)
    reveal_type(dt.time(tzinfo=utc))
    return record(Clock(23, 59, 59, tzinfo=Zone.utc))
""", """main.py:9:17: note: Revealed type is "datetime.timezone"
main.py:10:17: note: Revealed type is "datetime.time"
""")
        self.check("""from datetime import time, timezone
time(tzinfo="x")
time(0, 0, 0, 0, 1)
time("x", fold="a")
time(1, hour=2)
time(1, 2, 3, 4, timezone.utc, 0)
time(foo=1)
""", """main.py:2:13: error: Argument "tzinfo" to "time" has incompatible type "str"; expected "tzinfo | None"  [arg-type]
main.py:3:18: error: Argument 5 to "time" has incompatible type "int"; expected "tzinfo | None"  [arg-type]
main.py:4:6: error: Argument 1 to "time" has incompatible type "str"; expected "SupportsIndex"  [arg-type]
main.py:4:16: error: Argument "fold" to "time" has incompatible type "str"; expected "int"  [arg-type]
main.py:5:1: error: "time" gets multiple values for keyword argument "hour"  [misc]
main.py:6:1: error: Too many positional arguments for "time"  [misc]
main.py:7:1: error: Unexpected keyword argument "foo" for "time"  [call-arg]
main.py:7:1: note: "time" defined in "datetime"
""")

    def test_datetime_atomic(self):
        prefix = 'from datetime import date, time, timezone\nbad: str = 1\nreveal_type(1)\n'
        for stmt in ("date()", "timezone()", "class Child(time): pass", "reveal_type(date)", "class Child(date): pass",
                     "def f(x: date) -> None:\n    x.isoformat()", "time(tzinfo=timezone.max)",
                     "from datetime import nonexistent", "import datetime as dt\ndt.timedelta()",
                     "def f(x: object) -> None:\n    time(x)"):
            with self.subTest(stmt=stmt):
                self.check(prefix + stmt, unsupported=True)

    def test_datetime_provider_precedence(self):
        self.write("interfaces/datetime.pyi", "class date:\n    year: str\n")
        self.check("""from datetime import date
def read(day: date) -> str:
    return day.year
""")
        self.write("interfaces/datetime.pyi", """from typing import ClassVar
class timezone:
    utc: ClassVar[str]
class time:
    def __init__(self, *, tzinfo: str) -> None: ...
""")
        self.check("""from datetime import time, timezone
reveal_type(timezone.utc)
time(tzinfo=timezone.utc)
""", 'main.py:2:13: note: Revealed type is "str"\n')
        self.write("interfaces/datetime.pyi", "@unknown\nclass date: ...\n")
        self.check("from datetime import date", unsupported=True)
        self.check("from datetime import time, timezone\ntime(tzinfo=timezone.utc)", unsupported=True)

    def test_grouped_intrinsics(self):
        self.write("interfaces/api.pyi", """from abc import (ABC, abstractmethod as required,)
from typing_extensions import (Self,)
class Ticket:
    def __new__(cls, code: int) -> Self: ...
class Base(ABC):
    @required
    def clone(self) -> str: ...
""")
        self.check("""from api import (Base, Ticket)
def f(x: Base) -> None:
    reveal_type(x.clone())
Base()
reveal_type(Ticket(1))
""", """main.py:3:17: note: Revealed type is "str"
main.py:4:1: error: Cannot instantiate abstract class "Base" with abstract attribute "clone"  [abstract]
main.py:5:13: note: Revealed type is "api.Ticket"
""")

    def test_dependency_failure_before_intrinsic_shadow(self):
        self.write("interfaces/typing.pyi", "x: int\n")
        self.write("interfaces/resource.pyi", "@unknown\nclass Resource: ...\n")
        source = "from typing import Any\ndef f() -> None:\n    from resource import Resource\n"
        for message in ("interfaces/resource.pyi:1:1: unsupported declaration",
                        "interfaces/typing.pyi: interface shadows intrinsic typing"):
            self.check(source, unsupported=True)
            run = subprocess.run([ROOT.parent / "check", "--cli", "--explain-unsupported",
                                  *self.args, "main.py"], cwd=self.cwd, capture_output=True, text=True)
            self.assertEqual((run.returncode, run.stdout, run.stderr), (3, "", f"UNSUPPORTED\n{message}\n"))
            self.write("interfaces/resource.pyi", "class Resource: ...\n")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_real_local_decimal_lookup(self):
        import mypy
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        self.write("main.py", "from typing import Any\ndef f() -> None:\n    from decimal import Decimal\n")
        for args, expected in (
            ([], (0, "", "SUPPORTED\n")),
            (["--dependency-root", stdlib, "--platform", "linux"],
             (3, "", f"UNSUPPORTED\n{stdlib}/{ROOT_FAILURE}\n")),
        ):
            run = subprocess.run([ROOT.parent / "check", "--cli", "--explain-unsupported",
                                  *args, "main.py"], cwd=self.cwd, capture_output=True, text=True)
            self.assertEqual((run.returncode, run.stdout, run.stderr), expected)

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_real_types_lookup(self):
        import mypy
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        self.write("main.py", "from types import FunctionType\n")
        run = subprocess.run([ROOT.parent / "check", "--cli", "--explain-unsupported",
                              "--dependency-root", stdlib, "--platform", "linux", "main.py"], cwd=self.cwd,
                             capture_output=True, text=True, timeout=10)
        self.assertEqual((run.returncode, run.stdout, run.stderr),
                         (3, "", f"UNSUPPORTED\n{stdlib}/{ROOT_FAILURE}\n"))

    def test_repeated_tuples(self):
        self.write("interfaces/api.pyi", """from typing import Any
class Parts:
    digits: tuple[int, ...]
    @property
    def cells(self) -> tuple[Cell, ...] | None: ...
class Cell: ...
def cells() -> tuple[Cell, ...]: ...
def any_items() -> tuple[Any, ...]: ...
def take(xs: tuple[int, ...]) -> tuple[int, ...]: ...
def pair(xs: tuple[int, int]) -> None: ...
""")
        self.check("""from api import Parts, Cell, cells, any_items, take, pair
def f(p: Parts, i: int, xs: tuple[bool, ...], mixed: tuple[int, str]) -> tuple[int, ...]:
    take(())
    take((1,))
    take((1, True, 2))
    take(xs)
    take(mixed)
    take((1, "bad"))
    pair(p.digits)
    reveal_type(p.digits)
    reveal_type(p.cells)
    reveal_type(take(xs)[-999])
    reveal_type(len(xs))
    for n in xs:
        reveal_type(n)
    items = cells()
    reveal_type(items)
    reveal_type(items[i])
    reveal_type(any_items()[i])
    pair(any_items())
    return mixed
def forward(x: tuple[Cell, ...]) -> tuple[Cell, ...]:
    take(x)
    take((x[0],))
    return cells()
def short(x: tuple[int], empty: tuple[()], y: tuple[int, ...]) -> tuple[int, ...]:
    take(x)
    take(empty)
    a: tuple[int] = y
    reveal_type(y[True])
    return (3,)
""", """main.py:7:10: error: Argument 1 to "take" has incompatible type "tuple[int, str]"; expected "tuple[int, ...]"  [arg-type]
main.py:8:10: error: Argument 1 to "take" has incompatible type "tuple[int, str]"; expected "tuple[int, ...]"  [arg-type]
main.py:9:10: error: Argument 1 to "pair" has incompatible type "tuple[int, ...]"; expected "tuple[int, int]"  [arg-type]
main.py:10:17: note: Revealed type is "tuple[int, ...]"
main.py:11:17: note: Revealed type is "tuple[api.Cell, ...] | None"
main.py:12:17: note: Revealed type is "int"
main.py:13:17: note: Revealed type is "int"
main.py:15:21: note: Revealed type is "bool"
main.py:17:17: note: Revealed type is "tuple[api.Cell, ...]"
main.py:18:17: note: Revealed type is "api.Cell"
main.py:19:17: note: Revealed type is "Any"
main.py:21:12: error: Incompatible return value type (got "tuple[int, str]", expected "tuple[int, ...]")  [return-value]
main.py:23:10: error: Argument 1 to "take" has incompatible type "tuple[Cell, ...]"; expected "tuple[int, ...]"  [arg-type]
main.py:24:10: error: Argument 1 to "take" has incompatible type "tuple[Cell]"; expected "tuple[int, ...]"  [arg-type]
main.py:29:21: error: Incompatible types in assignment (expression has type "tuple[int, ...]", variable has type "tuple[int]")  [assignment]
main.py:30:17: note: Revealed type is "int"
""")

    def test_repeated_tuple_metadata_and_factories(self):
        self.write("interfaces/records.pyi", """from typing import Self
class Record:
    @property
    def __closure__(self) -> tuple[Cell, ...] | None: ...
    @classmethod
    def make(cls, values: tuple[int, ...]) -> Self: ...
    @classmethod
    def fixed(cls) -> Record: ...
    @classmethod
    def cells(cls) -> tuple[Cell, ...]: ...
class Cell: ...
""")
        self.write("interfaces/api.pyi", "from records import Record\nclass Child(Record): ...\n")
        self.check("""from api import Child
x = Child.make((1, 2))
reveal_type(x)
reveal_type(x.__closure__)
reveal_type(Child.fixed())
reveal_type(Child.cells()[0])
""", """main.py:3:13: note: Revealed type is "api.Child"
main.py:4:13: note: Revealed type is "tuple[records.Cell, ...] | None"
main.py:5:13: note: Revealed type is "records.Record"
main.py:6:13: note: Revealed type is "records.Cell"
""")

    def test_repeated_tuple_source_dependency(self):
        self.write("src/source.py", """def identity(nums: tuple[int, ...]) -> tuple[int, ...]:
    return nums
def bad(nums: tuple[int, ...]) -> str:
    return nums[0]
""")
        self.check("""from source import identity
output = identity((1, 2, 3))
reveal_type(output)
""", """src/source.py:4:12: error: Incompatible return value type (got "int", expected "str")  [return-value]
main.py:3:13: note: Revealed type is "tuple[int, ...]"
""")

    def test_repeated_tuple_operations(self):
        self.write("interfaces/api.pyi", """from abc import ABC, abstractmethod
class Parts(ABC):
    digits: tuple[int, ...]
    @abstractmethod
    def convert(self, xs: tuple[int, ...]) -> tuple[str, ...]: ...
""")
        self.check("""from typing import Any
from api import Parts
def f(p: Parts, xs: tuple[Any, ...], nums: tuple[int, ...], item: Any) -> None:
    reveal_type(p.digits[99])
    reveal_type(p.convert((1, 2))[-1])
    nums = xs
    reveal_type(nums)
    nums = (item, 1)
    reveal_type(nums)
""", """main.py:4:17: note: Revealed type is "int"
main.py:5:17: note: Revealed type is "str"
main.py:7:17: note: Revealed type is "tuple[int, ...]"
main.py:9:17: note: Revealed type is "tuple[int, int]"
""")

    def test_repeated_tuple_boundaries(self):
        caller = "from api import items\nreveal_type(items())\n"
        for typ in ("tuple[Missing, ...]", "tuple[Any, ...]", "tuple[int, ..., str]",
                    "tuple[int, str, ...]", "tuple[..., int]", "tuple[list[int], ...]"):
            with self.subTest(typ=typ):
                self.write("interfaces/api.pyi", f"def items() -> {typ}: ...")
                self.check(caller, unsupported=True)
        stub = "def items() -> tuple[int, ...]: ...\n"
        self.write("interfaces/api.pyi", stub)
        self.check(caller, 'main.py:2:13: note: Revealed type is "tuple[int, ...]"\n')
        self.check(caller + "bad: str = items()[0]\nitems()[1:]\n", unsupported=True)
        self.write("interfaces/api.pyi", "tuple: int\n" + stub)
        self.check(caller, unsupported=True)
        self.write("interfaces/api.pyi", stub)
        self.write("interfaces/builtins.pyi", "class tuple: ...")
        self.check(caller, unsupported=True)

    def test_instance_owners_across_imports(self):
        self.write("src/labels.py", "class Item:\n    value: str\n")
        self.write("src/counts.py", "class Item:\n    value: int\n")
        self.write("src/api.py", "from labels import Item as Label\n")
        self.check('''from api import Label
from counts import Item
class Child(Label): pass
def show(a: Child, b: Item) -> str:
    reveal_type(a.value)
    reveal_type(b.value)
    return f"{a.value:>{b.value}}"
''', 'main.py:5:17: note: Revealed type is "str"\n'
     'main.py:6:17: note: Revealed type is "int"\n')
        self.check('from counts import Item\na = Item()\nreveal_type(a.value)\nx = f"{a.nope}"',
                   unsupported=True, oracle_code="attr-defined")

    def test_function_local_bindings(self):
        self.write("src/sizes.py", "amount: int = 1\ndef read(n: int) -> int: return n\n")
        self.write("interfaces/words.pyi", "amount: str\n")
        self.check("""def first() -> int:
    from sizes import amount as item
    return item
def second() -> str:
    from words import amount as item
    return item
def third() -> int:
    import sizes as s
    return s.read(s.amount)
def wrong() -> int:
    from sizes import read as parse
    return parse("bad")
def outside() -> None:
    reveal_type(item)
reveal_type(parse)
""", 'main.py:12:18: error: Argument 1 to "read" has incompatible type "str"; expected "int"  [arg-type]\n'
     'main.py:14:17: error: Name "item" is not defined  [name-defined]\n'
     'main.py:14:17: note: Revealed type is "Any"\n'
     'main.py:15:13: error: Name "parse" is not defined  [name-defined]\n'
     'main.py:15:13: note: Revealed type is "Any"\n')

    def test_function_local_nominal_import(self):
        self.write("src/models.py", "class Record: pass\n")
        prefix = """TYPE_CHECKING = False
if TYPE_CHECKING:
    from models import Record
def build() -> Record:
    from models import Record
"""
        self.check(prefix + "    return Record()")
        self.check(prefix + "    return 1",
                   'main.py:6:12: error: Incompatible return value type (got "int", expected "Record")  [return-value]\n')
        self.write("src/api.py", '__all__ = ["build"]\ndef build() -> object:\n'
                   '    from models import Record\n    return Record()\n')
        self.check("from api import Record",
                   'main.py:1:1: error: Module "api" has no attribute "Record"  [attr-defined]\n')

    def test_function_local_missing(self):
        self.check("""def read() -> None:
    from absent_module_xyz import item
    reveal_type(item)
def run() -> None:
    import absent_package_xyz as pkg
    reveal_type(pkg.read())
""", 'main.py:2:1: error: Cannot find implementation or library stub for module named "absent_module_xyz"  [import-not-found]\n'
     'main.py:2:1: note: See https://mypy.readthedocs.io/en/stable/running_mypy.html#missing-imports\n'
     'main.py:3:17: note: Revealed type is "Any"\n'
     'main.py:5:1: error: Cannot find implementation or library stub for module named "absent_package_xyz"  [import-not-found]\n'
     'main.py:6:17: note: Revealed type is "Any"\n')

    def test_function_local_rejections(self):
        self.write("src/sizes.py", "amount: int = 1\ndef read(n: int) -> int: return n\n")
        for source, code in [
            ("def f(amount: str) -> None:\n    from sizes import amount", "assignment"),
            ('def f() -> None:\n    amount: str = ""\n    from sizes import amount', "assignment"),
            ('def f() -> None:\n    from sizes import amount\n    amount = ""', "assignment"),
            ("def f() -> None:\n    from sizes import amount\n    from sizes import read as amount", "assignment"),
            ("def f() -> None:\n    x = read(1)\n    from sizes import read", None),
            ("def f() -> None:\n    x = s.read(1)\n    import sizes as s", None),
            ("def f() -> None:\n    x = f'{amount}'\n    from sizes import amount", None),
            ("def f() -> None:\n    from decimal import Context", None),
            ("def f(flag: bool) -> None:\n    if flag:\n        import sizes", None),
            ("def f() -> None:\n    from sizes import amount, read", None),
        ]:
            with self.subTest(source=source):
                self.check(source, unsupported=True, oracle_code=code, oracle_clean=not code)
                self.check("bad: str = 1\n" + source, unsupported=True)
        self.check("def f() -> None:\n    from absent_module_xyz import item\n    int(1)",
                   unsupported=True, oracle_code="import-not-found")
        self.check("def f() -> None:\n    from sizes import *", unsupported=True)

    def test_local_type_checking_sentinel(self):
        self.write("src/models.py", "class Record: pass")
        prefix = ("seed: int = 0\nTYPE_CHECKING = False\n"
                  "if TYPE_CHECKING:\n    from models import Record\n")
        self.check(prefix + "def broken(TYPE_CHECKING: int) -> Record: return TYPE_CHECKING",
                   'main.py:5:50: error: Incompatible return value type (got "int", expected "Record")  [return-value]\n')
        self.check(prefix + "TYPE_CHECKING = 1", unsupported=True, oracle_code="assignment")
        self.check(prefix + "reveal_type(Record())\nbad: str = 1\nint(1)",
                   unsupported=True, oracle_code="assignment")

    def test_platform_selection(self):
        self.write("interfaces/transport.pyi", """import sys
if sys.version_info < (3, 12):
    from unavailable import Old
elif sys.platform == "win32":
    def send(value: str) -> None: ...
elif sys.platform.startswith('lin'):
    def send(value: int) -> None: ...
else:
    def send(value: bytes) -> None: ...
class Packet:
    if sys.platform != "win32":
        size: int
    else:
        size: str
""")
        source = "from transport import send as emit, Packet as P\nemit(1)\np = P()\nreveal_type(p.size)"
        self.check(source, unsupported=True)
        for platform, argument, field in (("win32", "str", "str"), ("linux", "int", "int"),
                                          ("darwin", "bytes", "int")):
            with self.subTest(platform=platform):
                error = ('main.py:2:6: error: Argument 1 to "send" has incompatible type '
                         f'"int"; expected "{argument}"  [arg-type]\n') if argument != "int" else ""
                self.check(source, error + f'main.py:4:13: note: Revealed type is "{field}"\n',
                           platform=platform)

    def test_platform_refusals(self):
        source = "from transport import value\nreveal_type(value)"
        guard = 'if sys.platform == "linux":\n    value: int\n'
        valid = "import sys\n" + guard
        for stub in (guard, "import other as sys\n" + guard, "import sys\nsys = 1\n" + guard,
                     valid.replace("sys", "runtime").replace("import runtime", "import sys as runtime"),
                     valid.replace('"linux"', "runtime"), valid.replace("==", ">="),
                     valid.replace(' == "linux"', '.startswith(prefix)'),
                     valid + "elif sys.platform == unknown:\n    value: str\n",
                     valid + "    unrelated: Unknown\n",
                     "import sys\nvalue: int\nclass C:\n    sys: str\n    if sys.platform == 'linux':\n        x: int\n",
                     "import sys\nvalue: int\nclass C:\n    def sys(self) -> str: ...\n    if sys.platform == 'linux':\n        x: int\n"):
            with self.subTest(stub=stub):
                self.write("interfaces/transport.pyi", stub)
                self.check(source, unsupported=True, platform="linux")
        self.write("interfaces/transport.pyi", valid)
        for root in ("interfaces", "src", "site"):
            self.write(f"{root}/sys.pyi", "platform: str\n")
            self.check(source, unsupported=True, platform="linux")
            (self.cwd / root / "sys.pyi").unlink()
        self.check(source, 'main.py:2:13: note: Revealed type is "int"\n', platform="linux")
        self.args.extend(["--platform", "linux"])
        self.check(source, unsupported=True, platform="win32")

    def test_version_comparisons(self):
        for condition, active in ((">= (3, 12)", True), ("> (3, 12)", False),
                                  ("< (3, 13)", True), ("<= (3, 9)", False),
                                  ("== (3, 12)", True), ("!= (3, 12)", False),
                                  ("> (2, 99)", True), (">= (4, 0)", False)):
            with self.subTest(condition=condition):
                self.write("interfaces/transport.pyi", f"""import sys
if sys.version_info {condition}:
    def send(value: str) -> None: ...
else:
    def send(value: int) -> None: ...
""")
                self.check("from transport import send\nsend(1)",
                           'main.py:2:6: error: Argument 1 to "send" has incompatible type "int"; expected "str"  [arg-type]\n'
                           if active else "")

    def test_version_declarations(self):
        self.write("interfaces/transport.pyi", """import sys
if sys.version_info >= (3, 13):
    from unavailable import Future
elif sys.version_info >= (3, 10):
    __all__ = ("Packet",)
    class Packet:
        if sys.version_info < (3, 12):
            size: str
        else:
            size: int
elif sys.version_info >= (3, 9):
    class Packet: pass
else:
    class Packet: pass
""")
        self.check("from transport import Packet\np = Packet()\nreveal_type(p.size)",
                   'main.py:3:13: note: Revealed type is "int"\n')

    def test_version_body(self):
        self.write("site/vendor/py.typed", "")
        self.write("site/vendor/__init__.py", """import sys
if sys.version_info < (3, 12):
    def value() -> int: return 1
else:
    def value() -> str: return "ok"
""")
        self.check("from vendor import value\nreveal_type(value())",
                   'main.py:2:13: note: Revealed type is "str"\n')
        self.write("site/vendor/__init__.py", """import sys
if sys.version_info >= (3, 12):
    def value() -> int: return int(1)
""")
        self.check("bad: str = 1\nimport vendor", unsupported=True, oracle_code="assignment")

    def test_version_rejections(self):
        guard = "if sys.version_info >= (3, 12):\n    x: int\n"
        for stub in (guard, "import other as sys\n" + guard, "import sys\nsys = 1\n" + guard,
                     "import sys\n" + guard.replace("12", "limit"),
                     "import sys\n" + guard.replace("12", "12, 1"),
                     "import sys\n" + guard + "    y: Unknown\n",
                     "import sys\nclass C:\n    sys: int\n    if sys.version_info >= (3, 12):\n        x: int"):
            with self.subTest(stub=stub):
                self.write("interfaces/transport.pyi", stub)
                self.check("bad: str = 1\nimport transport", unsupported=True)
        self.write("interfaces/transport.pyi", "import sys\n" + guard)
        for root in ("src", "interfaces"):
            self.write(f"{root}/sys.pyi", "version_info: str")
            self.check("import transport", unsupported=True)
            (self.cwd / root / "sys.pyi").unlink()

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

    def test_decimal_intrinsic(self):
        self.check("""def classify(x: object) -> bool:
    from decimal import Decimal as Number
    if isinstance(x, Number):
        reveal_type(x)
        return x.is_nan()
    return False
""", 'main.py:4:21: note: Revealed type is "decimal.Decimal"\n')
        self.check("""TYPE_CHECKING = False
if TYPE_CHECKING:
    from decimal import Decimal
def build() -> Decimal:
    from decimal import Decimal
    return Decimal("1.25")
x = build()
reveal_type(x)
reveal_type(x.is_signed())
bad: str = x
""", """main.py:8:13: note: Revealed type is "decimal.Decimal"
main.py:9:13: note: Revealed type is "bool"
main.py:10:12: error: Incompatible types in assignment (expression has type "Decimal", variable has type "str")  [assignment]
""")
        self.write("src/money.py", "from decimal import Decimal as Amount\n")
        self.check("""from money import Amount
x: Amount = Amount()
y = Amount(value=1.5)
z = Amount(Amount(1))
valid: bool = x.is_finite()
z.is_nan(1)
""", 'main.py:6:1: error: Too many arguments for "is_nan" of "Decimal"  [call-arg]\n')
        for expr in ("Amount(None)", "Amount(context=None)", "Amount(1, None)",
                     "x.quantize(x)", "x + x", "reveal_type(Amount)", "class Child(Amount): pass"):
            with self.subTest(expr=expr):
                self.check("from money import Amount\nx = Amount(0)\nbad: str = 1\n" + expr, unsupported=True)

    def test_decimal_provider_precedence(self):
        self.write("interfaces/decimal.pyi", "class Decimal:\n    def is_nan(self) -> str: ...\n")
        source = "from decimal import Decimal\nx = Decimal()\nreveal_type(x.is_nan())"
        self.check(source, 'main.py:3:13: note: Revealed type is "str"\n')
        self.write("interfaces/decimal.pyi", "class Decimal: ...\ninvalid !\n")
        self.check("bad: str = 1\n" + source, unsupported=True)

    def test_unavailable(self):
        self.check("from decimal import Context", unsupported=True)
        self.check("import no_such_typed_module",
                   'main.py:1:1: error: Cannot find implementation or library stub for module named "no_such_typed_module"  [import-not-found]\n'
                   'main.py:1:1: note: See https://mypy.readthedocs.io/en/stable/running_mypy.html#missing-imports\n')
        self.args.extend(["--source-root", "absent"])
        self.check("x = 1", unsupported=True)

    def test_container_declarations(self):
        self.write("interfaces/items.pyi", "values: list[int]")
        self.check("from items import values\nreveal_type(values)",
                   'main.py:2:13: note: Revealed type is "list[int]"\n')
        self.write("src/items.py", "values: list[int]")
        self.check("from items import values\nreveal_type(values)",
                   'main.py:2:13: note: Revealed type is "list[int]"\n')
        self.write("src/items.py", "from typing import List\nclass Item: pass\nvalues: List[Item]")
        self.check("from items import values\nreveal_type(values)",
                   'main.py:2:13: note: Revealed type is "list[items.Item]"\n')
        self.check("from items import values\nvalues.append(1)",
                   'main.py:2:15: error: Argument 1 to "append" of "list" has incompatible type '
                   '"int"; expected "Item"  [arg-type]\n')
        self.write("src/items.py", "values: list[Missing]")
        self.check("from items import values", unsupported=True)

    def test_external_classes(self):
        self.write("interfaces/shapes.pyi", """class Point:
    def __init__(self, x: int) -> None: ...
class Circle: ...
def area(c: Circle) -> float: ...
""")
        self.check('from shapes import Point, area\narea(Point(1))',
                   'main.py:2:6: error: Argument 1 to "area" has incompatible type "Point"; expected "Circle"  [arg-type]\n')
        self.check('from shapes import Point\nPoint("x")',
                   'main.py:2:7: error: Argument 1 to "Point" has incompatible type "str"; expected "int"  [arg-type]\n')
        self.check("from shapes import Point\nPoint(1).draw()", unsupported=True)
        self.write("interfaces/shapes.pyi", "class Point:\n    def draw(self) -> None: ...")
        self.check("from shapes import Point\np = Point()\np.draw()")
        for declaration in ("class Point(Unknown): ...", "class Point:\n    def draw(self): ...",
                            "class Point: ...\n@decorator\nclass Other: ...",
                            "class Point: ...\nif flag:\n    class Other: ..."):
            with self.subTest(declaration=declaration):
                self.write("interfaces/shapes.pyi", declaration)
                self.check("from shapes import Point\nPoint()", unsupported=True)

    def test_abstract_interfaces(self):
        self.write("interfaces/ports.pyi", """from abc import ABC, abstractmethod as required
class Port(ABC):
    @required
    def write(self, x: int) -> None: ...
    @required
    def read(self) -> str: ...
class Reader(Port):
    def write(self, x: int) -> None: ...
    @required
    def read(self) -> str: ...
""")
        self.write("src/api.py", "from ports import Port as Source, Reader\n")
        prefix = """from api import Source, Reader
class Partial(Source):
    def write(self, x: int) -> None: pass
class Ready(Partial):
    def read(self) -> str: return 'ok'
class Child(Ready): pass
"""
        self.check(prefix + "x: Source = Child()\ny: str = x.read()\nx.write(1)")
        self.check(prefix + "Source()\nPartial()\nReader()",
                   'main.py:7:1: error: Cannot instantiate abstract class "Port" with abstract attributes "read" and "write"  [abstract]\n'
                   'main.py:8:1: error: Cannot instantiate abstract class "Partial" with abstract attribute "read"  [abstract]\n'
                   'main.py:9:1: error: Cannot instantiate abstract class "Reader" with abstract attribute "read"  [abstract]\n')
        self.check(prefix + "Source()\nint(1)", unsupported=True)
        self.check(prefix + "Source()  # type: ignore[abstract]\nReady()")
        self.check(prefix + "class Invalid(Reader):\n    def read(self) -> int: return 1\nInvalid()",
                   unsupported=True, oracle_code="override")
        self.check(prefix + "def broken(Source: int) -> None: Source()",
                   unsupported=True, oracle_code="operator")

    def test_stub_must_explicitly_redeclare_abstract_methods(self):
        self.write("interfaces/events.pyi", """from abc import abstractmethod
class Event:
    @abstractmethod
    def run(self) -> None: ...
class Pending(Event): ...
""")
        self.check("from events import Pending\nPending()",
                   'interfaces/events.pyi:5:1: error: Class events.Pending has abstract attributes "run"  [misc]\n'
                   "interfaces/events.pyi:5:1: note: If it is meant to be abstract, add 'abc.ABCMeta' as an explicit metaclass\n"
                   'main.py:2:1: error: Cannot instantiate abstract class "Pending" with abstract attribute "run"  [abstract]\n')

    def test_abstract_binding_identity(self):
        stub = """import abc as contracts
class Device:
    @contracts.abstractmethod
    def start(self) -> int: ...
"""
        self.write("interfaces/devices.pyi", stub)
        self.write("interfaces/plain.pyi", "class Device: ...")
        self.check("import devices, plain\nplain.Device()\ndevices.Device()",
                   'main.py:3:1: error: Cannot instantiate abstract class "Device" with abstract attribute "start"  [abstract]\n')
        caller = "bad: int = 'bad'\nfrom devices import Device\nDevice()"
        for invalid in (
            stub.replace("contracts.abstractmethod", "abstractmethod"),
            stub.replace("import abc", "import other"),
            stub.replace("@contracts", "contracts: int\n    @contracts"),
            stub.replace("class Device", "contracts: int\nclass Device"),
            stub.replace("@contracts", "def contracts(self) -> int: ...\n    @contracts"),
            stub.replace("-> int", "-> Unknown"),
            stub.replace("start(self)", "start(self, x: Unknown)"),
            stub.replace("abstractmethod", "abstractmethod()"),
            stub + "    start: int\n",
            stub + "class Child(Device):\n    start: int\n",
        ):
            with self.subTest(invalid=invalid):
                self.write("interfaces/devices.pyi", invalid)
                self.check(caller, unsupported=True)
        self.write("interfaces/devices.pyi", stub)
        self.write("interfaces/abc.pyi", "abstractmethod: int\n")
        self.check(caller, unsupported=True)

    def test_inherited_allocator_after_handler(self):
        self.write("interfaces/tickets.pyi", """from typing import Self
class Ticket:
    def __new__(cls, code: int) -> Self: ...
""")
        self.check("""from tickets import Ticket
class Priority(Ticket): pass
def issue(code: int) -> Priority:
    try:
        item = Priority(code)
    except ValueError:
        item = Priority(0)
    reveal_type(item)
    return item
""", 'main.py:8:17: note: Revealed type is "main.Priority"\n')

    def test_resolved_defaults(self):
        self.write("interfaces/inputs.pyi", """from typing import Literal, TypeAlias
Mode: TypeAlias = Literal["on", "off"]
Value: TypeAlias = float | str
""")
        stub = """from typing_extensions import Self, TypeAlias
from inputs import Mode as M, Value
class Ticket:
    def __new__(cls, value: Data = "0", context: Context | None = None) -> Self: ...
class Context: ...
Data: TypeAlias = Ticket | Value
def read(mode: M = 'on', *, count: float = -1) -> int: ...
def optional(value: Value | None = "ok", promo: int = True, weight: float = -1.25) -> None: ...
"""
        self.write("interfaces/lib.pyi", stub)
        calls = """from lib import Ticket, Context, read, optional
Ticket()
Ticket(1, Context())
Ticket(Ticket())
read()
read("off", count=3)
optional()
optional(None, 1, 0.5)
"""
        self.check(calls)
        self.check(calls + 'Ticket(None)\nread("missing")\n', """main.py:9:8: error: Argument 1 to "Ticket" has incompatible type "None"; expected "Ticket | float | str"  [arg-type]
main.py:10:6: error: Argument 1 to "read" has incompatible type "Literal['missing']"; expected "Literal['on', 'off']"  [arg-type]
""")
        invalid = stub.replace('"0"', "None").replace("'on'", '"bad"').replace("-1)", '"x")')
        self.write("interfaces/lib.pyi", invalid)
        diagnostics = """interfaces/lib.pyi:4:36: error: Incompatible default for parameter "value" (default has type "None", parameter has type "Ticket | float | str")  [assignment]
interfaces/lib.pyi:4:36: note: PEP 484 prohibits implicit Optional. Accordingly, mypy has changed its default to no_implicit_optional=True
interfaces/lib.pyi:4:36: note: Use https://github.com/hauntsaninja/no_implicit_optional to automatically upgrade your codebase
interfaces/lib.pyi:7:20: error: Incompatible default for parameter "mode" (default has type "Literal['bad']", parameter has type "Literal['on', 'off']")  [assignment]
interfaces/lib.pyi:7:45: error: Incompatible default for parameter "count" (default has type "str", parameter has type "float")  [assignment]
"""
        self.check("import lib\n", diagnostics)
        self.check(calls, diagnostics)

    def test_initializer_and_overload_defaults(self):
        self.write("interfaces/lib.pyi", """from typing import overload
class Box:
    def __init__(self, n: int = 'no') -> None: ...
@overload
def parse(x: int = "bad") -> int: ...
@overload
def parse(x: str) -> str: ...
""")
        self.check("from lib import Box, parse\nBox()\nBox(2)\nparse()\n", """interfaces/lib.pyi:3:33: error: Incompatible default for parameter "n" (default has type "str", parameter has type "int")  [assignment]
interfaces/lib.pyi:5:20: error: Incompatible default for parameter "x" (default has type "str", parameter has type "int")  [assignment]
""")

    def test_default_boundaries(self):
        prefix = 'from typing import TypeAlias\ndef bad(x: str = 1) -> None: ...\n'
        for tail in (
            "X: TypeAlias = X | int", "X: TypeAlias = str | Missing",
            "X: TypeAlias = str | tuple[int, int]", "X: TypeAlias = list[int]",
            "def f(x: Missing = 1) -> None: ...",
            "def f(x: str = make()) -> None: ...", "def f(x: int = 1 + 2) -> None: ...",
        ):
            with self.subTest(tail=tail):
                self.write("interfaces/lib.pyi", prefix + tail)
                self.check("import lib\n", unsupported=True)
        self.write("interfaces/lib.pyi", prefix)
        self.check("import lib\nint(1)\n", unsupported=True)
        self.write("interfaces/typing.pyi", "class TypeAlias: ...")
        self.check("import lib\n", unsupported=True)

    def test_stub_allocator(self):
        stub = """from typing_extensions import Self
class Ticket:
    def __new__(cls, code: Code, label: str = ...) -> Self: ...
class Code: ...
"""
        for module in ("typing", "typing_extensions"):
            with self.subTest(module=module):
                self.write("interfaces/tickets.pyi", stub.replace("typing_extensions", module))
                self.check("""from tickets import Ticket, Code
class Priority(Ticket): pass
reveal_type(Ticket(Code()))
reveal_type(Priority(code=Code(), label="hot"))
Ticket(1)
Ticket(Code(), label=1)
Ticket()
""", 'main.py:3:13: note: Revealed type is "tickets.Ticket"\n'
     'main.py:4:13: note: Revealed type is "main.Priority"\n'
     'main.py:5:8: error: Argument 1 to "Ticket" has incompatible type "int"; expected "Code"  [arg-type]\n'
     'main.py:6:22: error: Argument "label" to "Ticket" has incompatible type "int"; expected "str"  [arg-type]\n'
     'main.py:7:1: error: Missing positional argument "code" in call to "Ticket"  [call-arg]\n')
        caller = "from tickets import Ticket\nTicket(1)"
        for invalid in (
            stub.replace("-> Self", "-> Code"),
            stub.replace("from typing_extensions import Self", "class Self: ..."),
            stub.replace("code: Code", "code"),
            stub.replace("cls, ", ""),
            stub.replace("Self: ...", "Self: pass"),
            stub.replace("class Code:", "    def __init__(self) -> None: ...\nclass Code:"),
        ):
            with self.subTest(invalid=invalid):
                self.write("interfaces/tickets.pyi", invalid)
                self.check(caller, unsupported=True)
        self.write("interfaces/tickets.pyi", stub)
        self.write("interfaces/typing_extensions.pyi", "class Self: ...")
        self.check(caller, unsupported=True)

    def test_binary_with_unary_receivers(self):
        self.write("interfaces/ops.pyi", """from typing import Self
class Base:
    def __neg__(self) -> Self: ...
    def __pos__(self) -> Self: ...
    def __abs__(self) -> int: ...
    def __add__(self, n: int) -> Self: ...
    def __radd__(self, n: int) -> Base: ...
    def __mul__(self, n: int) -> Base: ...
    def __rmul__(self, n: int) -> Self: ...
class Child(Base): ...
""")
        self.check("""from ops import Child
def f(x: Child) -> None:
    reveal_type(-x + abs(x))
    reveal_type(abs(x) + +x)
    reveal_type(+x * -2)
    reveal_type(-2 * -x)
    reveal_type(abs(-(x + 1)))
""", """main.py:3:17: note: Revealed type is "ops.Child"
main.py:4:17: note: Revealed type is "ops.Base"
main.py:5:17: note: Revealed type is "ops.Base"
main.py:6:17: note: Revealed type is "ops.Child"
main.py:7:17: note: Revealed type is "int"
""")

    def test_binary_dispatch(self):
        self.write("interfaces/ops.pyi", """from typing import Self
class Base:
    def __add__(self, other: Base) -> object: ...
    def __radd__(self, other: Base) -> str: ...
    def __mul__(self, n: int) -> Self: ...
    def __rmul__(self, n: int) -> Self: ...
class Left(Base): ...
class Right(Base): ...
class Child(Left, Right):
    def __radd__(self, other: Base) -> str: ...
class Foreign:
    def __radd__(self, other: Base) -> float: ...
""")
        self.check("""from ops import Base, Left, Child as C, Foreign
def f(b: Base, x: Left, y: C, z: Foreign) -> None:
    reveal_type(b + x)
    reveal_type(b + y)
    reveal_type(y + b)
    reveal_type(y + y)
    reveal_type(y + z)
    reveal_type(y * 2)
    reveal_type(2 * y)
    reveal_type(y.__rmul__(2))
    bad: int = y + b
    y.__mul__()
    y.__rmul__(1, 2)
    y.__mul__("x")
    y.__rmul__("x")
    reveal_type(y * "x")
    reveal_type(1.5 * y)
""", """main.py:3:17: note: Revealed type is "object"
main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "object"
main.py:6:17: note: Revealed type is "object"
main.py:7:17: note: Revealed type is "float"
main.py:8:17: note: Revealed type is "ops.Child"
main.py:9:17: note: Revealed type is "ops.Child"
main.py:10:17: note: Revealed type is "ops.Child"
main.py:11:16: error: Incompatible types in assignment (expression has type "object", variable has type "int")  [assignment]
main.py:12:5: error: Too few arguments for "__mul__" of "Base"  [call-arg]
main.py:13:5: error: Too many arguments for "__rmul__" of "Base"  [call-arg]
main.py:14:15: error: Unsupported operand types for * ("Child" and "str")  [operator]
main.py:15:16: error: Unsupported operand types for * ("str" and "Child")  [operator]
main.py:16:17: note: Revealed type is "Any"
main.py:16:21: error: Unsupported operand types for * ("Child" and "str")  [operator]
main.py:17:17: note: Revealed type is "Any"
main.py:17:23: error: Unsupported operand types for * ("float" and "Child")  [operator]
""")
        self.check("""from ops import Base, Foreign
def f(z: Foreign, b: Base) -> None:
    reveal_type(z + z)
    reveal_type(b + "x")
    reveal_type("x" + b)
    reveal_type(b + 1)
    reveal_type(1 + b)
""", """main.py:3:17: error: Unsupported left operand type for + ("Foreign")  [operator]
main.py:3:17: note: Revealed type is "Any"
main.py:4:17: note: Revealed type is "object"
main.py:4:21: error: Unsupported operand types for + ("Base" and "str")  [operator]
main.py:5:17: note: Revealed type is "Any"
main.py:5:23: error: Unsupported operand types for + ("str" and "Base")  [operator]
main.py:6:17: note: Revealed type is "Any"
main.py:6:21: error: Unsupported operand types for + ("Base" and "int")  [operator]
main.py:7:17: note: Revealed type is "Any"
main.py:7:21: error: Unsupported operand types for + ("int" and "Base")  [operator]
""")

    def test_binary_inherited_across_modules(self):
        self.write("interfaces/base.pyi", """from typing import Self
class Amount:
    def __add__(self, n: int, /) -> Self: ...
    def __radd__(self, n: int, /) -> Amount: ...
""")
        self.write("interfaces/child.pyi", """from base import Amount
class Price(Amount): ...
""")
        self.check("""from child import Price
from base import Amount
def f(p: Price) -> Price:
    a: Amount = 1 + p
    b: Price = p.__add__(2)
    return p + 3
""")
        self.write("interfaces/child.pyi", """from base import Amount
class Price(Amount):
    def __add__(self, n: str, /) -> int: ...
""")
        self.check("""from child import Price
bad: int = "x"
def f(p: Price) -> Price: return p + 1
""", unsupported=True)

    def test_binary_rejection(self):
        prefix = 'bad: int = "x"\nreveal_type(1)\n'
        for method in ("__add__(self) -> int", "__radd__(self, n: int = 1) -> int",
                       "__mul__(self, *, n: int) -> int", "__rmul__(self, n: int) -> None",
                       "__add__(self, n: Missing) -> int", "__add__(self, n: Any) -> int",
                       "__mul__(self, n: int) -> Any", "__matmul__(self, n: int) -> int"):
            with self.subTest(method=method):
                self.write("interfaces/ops.pyi", f"from typing import Any\nclass X:\n    def {method}: ...\n")
                self.check("from ops import X\n" + prefix, unsupported=True)
        self.write("interfaces/ops.pyi", """class X:
    def __add__(self, n: int) -> int: ...
""")
        for expression in ("x + n", "x + [1]", "x.__add__(n=1)", "x - 1"):
            with self.subTest(expression=expression):
                self.check("from ops import X\n" + prefix +
                           f"def f(x: X, n: int | str) -> int: return {expression}\n",
                           unsupported=True)
        self.check(prefix + "class X:\n    def __add__(self, n: int) -> int: return n\n",
                   unsupported=True)

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_binary_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        alias = next(line for line in lines if line.startswith("_Decimal:"))
        methods = [line for line in lines if line.startswith(
            ("    def __add__(", "    def __radd__(", "    def __mul__(", "    def __rmul__("))]
        self.assertEqual(len(methods), 4)
        self.write("interfaces/shape.pyi", "\n".join([
            "from typing import TypeAlias", alias, "class Decimal:", *methods, "class Price(Decimal): ..."]))
        self.check("""from shape import Decimal, Price
def f(p: Price, d: Decimal) -> None:
    reveal_type(p + d)
    reveal_type(d + p)
    reveal_type(1 + p * 2)
    reveal_type(2 * p + 1)
    bad: Price = p + 1
    v: Decimal = p + "x"
    w: Decimal = 1.0 + p
    p.__radd__("x")
""", """main.py:3:17: note: Revealed type is "shape.Decimal"
main.py:4:17: note: Revealed type is "shape.Decimal"
main.py:5:17: note: Revealed type is "shape.Decimal"
main.py:6:17: note: Revealed type is "shape.Decimal"
main.py:7:18: error: Incompatible types in assignment (expression has type "Decimal", variable has type "Price")  [assignment]
main.py:8:22: error: Unsupported operand types for + ("Price" and "str")  [operator]
main.py:9:24: error: Unsupported operand types for + ("float" and "Price")  [operator]
main.py:10:16: error: Unsupported operand types for + ("str" and "Price")  [operator]
""")

    def test_division_dispatch(self):
        self.write("interfaces/ops.pyi", """from typing import Self
class Base:
    def __truediv__(self, other: Base) -> object: ...
    def __rtruediv__(self, other: Base) -> str: ...
    def __floordiv__(self, n: int) -> Self: ...
    def __rfloordiv__(self, n: int) -> Self: ...
    def __mod__(self, n: int) -> Self: ...
    def __rmod__(self, n: int) -> Base: ...
    def __divmod__(self, n: int) -> tuple[int, Base]: ...
    def __rdivmod__(self, n: int) -> tuple[Base, str]: ...
class Other:
    def __rtruediv__(self, other: Base) -> float: ...
""")
        self.write("interfaces/child.pyi", """from ops import Base
class Derived(Base): ...
class Child(Derived):
    def __rtruediv__(self, other: Base) -> str: ...
""")
        self.check("""from ops import Base, Other
from child import Child, Derived
def f(b: Base, d: Derived, x: Child, z: Other) -> None:
    reveal_type(b / d)
    reveal_type(b / x)
    reveal_type(x / b)
    reveal_type(x / x)
    reveal_type(x / z)
    reveal_type(2 // x % 3)
    reveal_type(2 % x)
    reveal_type(x // 2 / b)
    reveal_type(divmod(x, 2))
    reveal_type(divmod(2, x))
    reveal_type(x.__divmod__(1))
    reveal_type(x.__rdivmod__(1))
    bad: tuple[int, Child] = divmod(x, 1)
    x.__floordiv__()
    x.__rmod__(1, 2)
    x.__rtruediv__(1)
    x.__divmod__("s")
    x.__rdivmod__("s")
    reveal_type(x % 1.5)
    reveal_type(1.5 // x)
    reveal_type(divmod(x, 1.5))
    reveal_type(x // "s")
    reveal_type(divmod("s", x))
    reveal_type(divmod(x, x))
""", """main.py:4:17: note: Revealed type is "object"
main.py:5:17: note: Revealed type is "str"
main.py:6:17: note: Revealed type is "object"
main.py:7:17: note: Revealed type is "object"
main.py:8:17: note: Revealed type is "float"
main.py:9:17: note: Revealed type is "child.Child"
main.py:10:17: note: Revealed type is "ops.Base"
main.py:11:17: note: Revealed type is "object"
main.py:12:17: note: Revealed type is "tuple[int, ops.Base]"
main.py:13:17: note: Revealed type is "tuple[ops.Base, str]"
main.py:14:17: note: Revealed type is "tuple[int, ops.Base]"
main.py:15:17: note: Revealed type is "tuple[ops.Base, str]"
main.py:16:30: error: Incompatible types in assignment (expression has type "tuple[int, Base]", variable has type "tuple[int, Child]")  [assignment]
main.py:17:5: error: Too few arguments for "__floordiv__" of "Base"  [call-arg]
main.py:18:5: error: Too many arguments for "__rmod__" of "Base"  [call-arg]
main.py:19:20: error: Unsupported operand types for / ("int" and "Child")  [operator]
main.py:20:18: error: Unsupported operand types for divmod ("Child" and "str")  [operator]
main.py:21:19: error: Unsupported operand types for divmod ("str" and "Child")  [operator]
main.py:22:17: note: Revealed type is "Any"
main.py:22:21: error: Unsupported operand types for % ("Child" and "float")  [operator]
main.py:23:17: note: Revealed type is "Any"
main.py:23:24: error: Unsupported operand types for // ("float" and "Child")  [operator]
main.py:24:17: note: Revealed type is "Any"
main.py:24:27: error: Unsupported operand types for divmod ("Child" and "float")  [operator]
main.py:25:17: note: Revealed type is "child.Child"
main.py:25:22: error: Unsupported operand types for // ("Child" and "str")  [operator]
main.py:26: error: Unsupported operand types for divmod ("str" and "Child")  [operator]
main.py:26:17: note: Revealed type is "tuple[ops.Base, str]"
main.py:27:17: note: Revealed type is "tuple[int, ops.Base]"
main.py:27:27: error: Unsupported operand types for divmod ("Child" and "Child")  [operator]
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_division_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        alias = next(line for line in lines if line.startswith("_Decimal:"))
        names = tuple(f"    def __{prefix}{stem}__(" for prefix in ("", "r")
                      for stem in ("truediv", "floordiv", "mod", "divmod"))
        methods = [line for line in lines if line.startswith(names)]
        self.assertEqual(len(methods), 8)
        self.write("interfaces/shape.pyi", "\n".join([
            "from typing import TypeAlias", alias, "class Decimal:", *methods, "class Price(Decimal): ..."]))
        self.check("""from shape import Decimal, Price
def f(p: Price, d: Decimal) -> None:
    reveal_type(p / d // 2 % p)
    reveal_type(1 / p)
    reveal_type(1 // p)
    reveal_type(1 % p)
    reveal_type(divmod(p, d))
    reveal_type(divmod(1, p))
    good: tuple[Decimal, Decimal] = p.__divmod__(1)
    bad: Price = p % 1
    p.__truediv__("x")
    p.__rfloordiv__(1.5)
    p.__mod__("x")
    p.__rmod__(1.5)
    p.__divmod__()
    p.__rdivmod__(1, 2)
    reveal_type(divmod(1.5, p))
""", """main.py:3:17: note: Revealed type is "shape.Decimal"
main.py:4:17: note: Revealed type is "shape.Decimal"
main.py:5:17: note: Revealed type is "shape.Decimal"
main.py:6:17: note: Revealed type is "shape.Decimal"
main.py:7:17: note: Revealed type is "tuple[shape.Decimal, shape.Decimal]"
main.py:8:17: note: Revealed type is "tuple[shape.Decimal, shape.Decimal]"
main.py:10:18: error: Incompatible types in assignment (expression has type "Decimal", variable has type "Price")  [assignment]
main.py:11:19: error: Unsupported operand types for / ("Price" and "str")  [operator]
main.py:12:21: error: Unsupported operand types for // ("float" and "Price")  [operator]
main.py:13:15: error: Unsupported operand types for % ("Price" and "str")  [operator]
main.py:14:16: error: Unsupported operand types for % ("float" and "Price")  [operator]
main.py:15:5: error: Too few arguments for "__divmod__" of "Decimal"  [call-arg]
main.py:16:5: error: Too many arguments for "__rdivmod__" of "Decimal"  [call-arg]
main.py:17:17: note: Revealed type is "Any"
main.py:17:29: error: Unsupported operand types for divmod ("float" and "Price")  [operator]
""")

    def test_division_pair_identity(self):
        self.write("interfaces/units.pyi", """class Unit:
    def __divmod__(self, n: int, /) -> tuple[Unit, Unit]: ...
""")
        self.write("interfaces/amounts.pyi", """from units import Unit as U
class Amount(U): ...
def split(x: Amount) -> tuple[U, U]: ...
""")
        self.check("""from amounts import Amount, split
from units import Unit as U
def f(x: Amount) -> tuple[U, U]:
    pair: tuple[U, U] = divmod(x, 2)
    item: U = pair[1]
    return split(x)
""")

    def test_division_overloads(self):
        self.write("interfaces/units.pyi", """from typing import Self, overload
class Unit:
    @overload
    def __floordiv__(self, n: Unit, /) -> object: ...
    @overload
    def __floordiv__(self, n: int, /) -> Self: ...
    @overload
    def __truediv__(self, n: Self, /) -> int: ...
    @overload
    def __truediv__(self, n: float, /) -> Self: ...
""")
        self.write("interfaces/derived.pyi", """from typing import Self, overload
from units import Unit
class Rate(Unit):
    @overload
    def __rfloordiv__(self, n: Unit, /) -> str: ...
    @overload
    def __rfloordiv__(self, n: int, /) -> Self: ...
class Child(Rate): ...
class Scale:
    @overload
    def __rtruediv__(self, n: Unit, /) -> float: ...
    @overload
    def __rtruediv__(self, n: float, /) -> Self: ...
""")
        self.check("""from units import Unit
from derived import Child, Scale
def valid(u: Unit, c: Child, s: Scale) -> Child:
    preferred: str = u // c
    fallback: float = c / s
    inherited: Child = 1 // c
    return c // 1 / 2
""")
        self.check("""from units import Unit
from derived import Rate, Child, Scale
def f(u: Unit, r: Rate, c: Child, s: Scale) -> None:
    reveal_type(u // r)
    reveal_type(r // r)
    reveal_type(c // 2 / 3)
    reveal_type(2 // c)
    reveal_type(c / c)
    reveal_type(c / s)
    reveal_type(2 / s)
    reveal_type(c.__rfloordiv__(r))
    reveal_type(c.__truediv__(2.5))
    bad: int = u // c
    reveal_type(c / u)
    reveal_type("s" // c)
    s.__rtruediv__("s")
""", """main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "object"
main.py:6:17: note: Revealed type is "derived.Child"
main.py:7:17: note: Revealed type is "derived.Child"
main.py:8:17: note: Revealed type is "int"
main.py:9:17: note: Revealed type is "float"
main.py:10:17: note: Revealed type is "derived.Scale"
main.py:11:17: note: Revealed type is "str"
main.py:12:17: note: Revealed type is "derived.Child"
main.py:13:16: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:14:17: error: No overload variant of "__truediv__" of "Unit" matches argument type "Unit"  [operator]
main.py:14:17: note: Possible overload variants:
main.py:14:17: note:     def __truediv__(self, Child, /) -> int
main.py:14:17: note:     def __truediv__(self, float, /) -> Child
main.py:14:17: note: Revealed type is "Any"
main.py:15:17: error: No overload variant of "__rfloordiv__" of "Rate" matches argument type "str"  [operator]
main.py:15:17: note: Possible overload variants:
main.py:15:17: note:     def __rfloordiv__(self, Unit, /) -> str
main.py:15:17: note:     def __rfloordiv__(self, int, /) -> Child
main.py:15:17: note: Revealed type is "Any"
main.py:16:5: error: No overload variant of "__rtruediv__" of "Scale" matches argument type "str"  [operator]
main.py:16:5: note: Possible overload variants:
main.py:16:5: note:     def __rtruediv__(self, Unit, /) -> float
main.py:16:5: note:     def __rtruediv__(self, float, /) -> Scale
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_division_timedelta_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/datetime.pyi").read_text().splitlines()
        # Only the four division variants, not the datetime dependency.
        self.write("interfaces/durations.pyi", "\n".join([
            "from typing import overload", "class timedelta:", *lines[226:234], "class Span(timedelta): ...",
        ]))
        self.check("""from durations import timedelta, Span
def valid(a: timedelta, b: Span) -> timedelta:
    ratio: float = a / b
    count: int = b // a
    return b / ratio // count
""")
        self.check("""from durations import timedelta, Span
def f(a: timedelta, b: Span) -> None:
    reveal_type(b // a)
    reveal_type(a / b)
    reveal_type(b // True)
    reveal_type(b / 2)
    reveal_type(b / 1.5 // b)
    reveal_type(b.__floordiv__(2))
    reveal_type(b.__truediv__(a))
    wrong: Span = b / 1.5
    reveal_type(a // 1.5)
    a.__truediv__("s")
""", """main.py:3:17: note: Revealed type is "int"
main.py:4:17: note: Revealed type is "float"
main.py:5:17: note: Revealed type is "durations.timedelta"
main.py:6:17: note: Revealed type is "durations.timedelta"
main.py:7:17: note: Revealed type is "int"
main.py:8:17: note: Revealed type is "durations.timedelta"
main.py:9:17: note: Revealed type is "float"
main.py:10:19: error: Incompatible types in assignment (expression has type "timedelta", variable has type "Span")  [assignment]
main.py:11:17: error: No overload variant of "__floordiv__" of "timedelta" matches argument type "float"  [operator]
main.py:11:17: note: Possible overload variants:
main.py:11:17: note:     def __floordiv__(self, timedelta, /) -> int
main.py:11:17: note:     def __floordiv__(self, int, /) -> timedelta
main.py:11:17: note: Revealed type is "Any"
main.py:12:5: error: No overload variant of "__truediv__" of "timedelta" matches argument type "str"  [operator]
main.py:12:5: note: Possible overload variants:
main.py:12:5: note:     def __truediv__(self, timedelta, /) -> float
main.py:12:5: note:     def __truediv__(self, float, /) -> timedelta
""")

    def test_division_overload_boundaries(self):
        for stem in ("floordiv", "truediv"):
            with self.subTest(stem=stem):
                start = f"""from typing import overload
class Base:
    @overload
    def __{stem}__(self, n: Base, /) -> int: ...
    @overload
"""
                prefix = 'from ops import Base\nbad: int = "x"\nreveal_type(1)\n'
                self.write("interfaces/ops.pyi", start + f"    def __{stem}__(self, n: int = 0) -> str: ...\n")
                self.check(prefix, unsupported=True)
                stub = start + f"    def __{stem}__(self, n: int, /) -> str: ...\n"
                self.write("interfaces/ops.pyi", stub)
                op = "//" if stem == "floordiv" else "/"
                self.check(prefix + f"""def f(x: Base, n: int | Base) -> None:
    reveal_type(x {op} 1)
    reveal_type(x {op} n)
""", unsupported=True)
                self.write("interfaces/ops.pyi", stub + f"""class Child(Base):
    def __r{stem}__(self, n: Base, /) -> str: ...
""")
                self.check("from ops import Child\n", unsupported=True, oracle_code="misc")

    def test_division_boundaries(self):
        prefix = 'from ops import X\nbad: int = "x"\nreveal_type(1)\n'
        for method in ("__truediv__(self) -> int", "__rtruediv__(self, *n: int) -> int",
                       "__floordiv__(self, n: int = 1) -> int", "__rfloordiv__(self, *, n: int) -> int",
                       "__mod__(self, n: Any) -> int", "__rmod__(self, n: int) -> None",
                       "__divmod__(self, n: int) -> tuple[X, Missing]",
                       "__rdivmod__(self, n: int) -> tuple[X, Any]"):
            with self.subTest(method=method):
                self.write("interfaces/ops.pyi", f"from typing import Any\nclass X:\n    def {method}: ...\n")
                self.check(prefix, unsupported=True)
        self.write("interfaces/ops.pyi", """class X:
    def __truediv__(self, n: int) -> X: ...
    def __rmod__(self, n: str) -> X: ...
    def __divmod__(self, n: int) -> tuple[X, X]: ...
""")
        self.check("from ops import X\ndef f(x: X, n: int | str) -> None:\n    reveal_type(x / 2)\n",
                   'main.py:3:17: note: Revealed type is "ops.X"\n')
        for expr in ("x / n", "x / [1]", "x.__truediv__(n=1)", '"%s" % x',
                     "x ** 2", "x / / 2", "divmod(x)", "divmod(x, 1, 2)", "divmod(x, n)"):
            with self.subTest(expr=expr):
                self.check(prefix + f"def f(x: X, n: int | str) -> None:\n    reveal_type({expr})\n",
                           unsupported=True)
        self.check("""from ops import X
def divmod(x: X, n: int) -> int: return n
def f(x: X) -> int: return divmod(x, 1)
""")

    def test_power_dispatch(self):
        self.write("interfaces/ops.pyi", """from typing import Self
class Base:
    def __pow__(self, n: int, mod: int | None = None, /) -> Self: ...
    def __rpow__(self, n: int, mod: int = ..., /) -> str: ...
class Child(Base): ...
class Left:
    def __pow__(self, other: Left) -> int: ...
class Right(Left):
    def __rpow__(self, other: Left) -> bool: ...
class Other:
    def __rpow__(self, other: Left) -> bool: ...
""")
        self.check("""from ops import Base, Child, Left, Right, Other
def f(x: Child, a: Left, b: Right, c: Other) -> None:
    reveal_type(x ** 2)
    reveal_type(2 ** x)
    reveal_type(pow(x, 2))
    reveal_type(pow(x, 2, 3))
    reveal_type(pow(x, 2, None))
    reveal_type(x.__pow__(2, 3))
    reveal_type(x.__rpow__(1))
    reveal_type(x.__rpow__(1, 2))
    reveal_type(a ** b)
    reveal_type(b ** b)
    reveal_type(a ** c)
    reveal_type(pow(a, b))
    reveal_type(pow(a, b, None))
    bad: int = x ** 2
    x.__pow__()
    x.__pow__(1, 2, 3)
    x.__rpow__("s", 1.5)
    x.__pow__(1, "s")
    reveal_type(x ** "s")
    reveal_type(x ** 1.5)
    reveal_type(x ** x)
    reveal_type("s" ** x)
    reveal_type(pow(x, "s", "bad"))
    reveal_type(pow(x, 1.5))
    reveal_type(pow(2, x))
""", """main.py:3:17: note: Revealed type is "ops.Child"
main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "ops.Child"
main.py:6:17: note: Revealed type is "ops.Child"
main.py:7:17: note: Revealed type is "ops.Child"
main.py:8:17: note: Revealed type is "ops.Child"
main.py:9:17: note: Revealed type is "str"
main.py:10:17: note: Revealed type is "str"
main.py:11:17: note: Revealed type is "bool"
main.py:12:17: note: Revealed type is "int"
main.py:13:17: note: Revealed type is "bool"
main.py:14:17: note: Revealed type is "int"
main.py:15:17: note: Revealed type is "int"
main.py:16:16: error: Incompatible types in assignment (expression has type "Child", variable has type "int")  [assignment]
main.py:17:5: error: Too few arguments for "__pow__" of "Base"  [call-arg]
main.py:18:5: error: Too many arguments for "__pow__" of "Base"  [call-arg]
main.py:19:16: error: Unsupported operand types for ** ("str" and "Child")  [operator]
main.py:19:21: error: Unsupported operand types for ** ("float" and "Child")  [operator]
main.py:20:18: error: Unsupported operand types for ** ("Child" and "str")  [operator]
main.py:21:17: note: Revealed type is "ops.Child"
main.py:21:22: error: Unsupported operand types for ** ("Child" and "str")  [operator]
main.py:22:17: note: Revealed type is "Any"
main.py:22:22: error: Unsupported operand types for ** ("Child" and "float")  [operator]
main.py:23:17: note: Revealed type is "ops.Child"
main.py:23:22: error: Unsupported operand types for ** ("Child" and "Child")  [operator]
main.py:24:17: error: Unsupported operand types for ** ("str" and "Child")  [operator]
main.py:24:17: note: Revealed type is "str"
main.py:25:17: error: Cannot infer value of type parameter "_E_contra" of "pow"  [misc]
main.py:25:17: error: Cannot infer value of type parameter "_M_contra" of "pow"  [misc]
main.py:25:17: note: Revealed type is "Any"
main.py:26:17: note: Revealed type is "Any"
main.py:27:17: note: Revealed type is "Any"
""")

    def test_power_reflected_only(self):
        self.write("interfaces/ops.pyi", """from typing import Self
class X:
    def __rpow__(self, value: int) -> Self: ...
class Y(X): ...
""")
        self.check("""from ops import Y
def f(y: Y) -> None:
    reveal_type(1 ** y)
    reveal_type(pow(1, y))
""", """main.py:3:17: note: Revealed type is "ops.Y"
main.py:4:17: error: Cannot infer value of type parameter "_E_contra" of "pow"  [misc]
main.py:4:17: note: Revealed type is "Any"
""")
        self.check("""from ops import Y
def f(y: Y) -> None:
    reveal_type(1 ** y)
    1.5 ** y
""", unsupported=True, oracle_code="operator")

    def test_power_precedence(self):
        self.write("interfaces/ops.pyi", """class Number:
    def __pow__(self, n: int) -> int: ...
""")
        self.check("""from ops import Number
def f(x: Number) -> None:
    reveal_type(x ** x ** 2)
    reveal_type(-x ** 2)
    reveal_type(+x ** -2)
    reveal_type(3 * x ** 2 + 0.5)
    reveal_type(x ** 2 * 0.5)
    reveal_type(x ** (2 * 3))
    reveal_type(x ** +2)
""", """main.py:3:17: note: Revealed type is "int"
main.py:4:17: note: Revealed type is "int"
main.py:5:17: note: Revealed type is "int"
main.py:6:17: note: Revealed type is "float"
main.py:7:17: note: Revealed type is "float"
main.py:8:17: note: Revealed type is "int"
main.py:9:17: note: Revealed type is "int"
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_power_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        alias = next(line for line in lines if line.startswith("_Decimal:"))
        method = next(line for line in lines if line.startswith("    def __pow__("))
        self.write("interfaces/shape.pyi", "\n".join([
            "from typing import TypeAlias", alias, "class Decimal:", method, "class Price(Decimal): ..."]))
        self.check("""from shape import Decimal, Price
def f(p: Price, d: Decimal) -> None:
    reveal_type(p ** d ** 2)
    reveal_type(pow(p, d))
    reveal_type(pow(p, 2, p))
    reveal_type(p.__pow__(d, None))
    bad: Price = pow(p, 2)
    p.__pow__("s", 1.5)
    pow(p, "s")
    pow(p, d, "s")
""", """main.py:3:17: note: Revealed type is "shape.Decimal"
main.py:4:17: note: Revealed type is "shape.Decimal"
main.py:5:17: note: Revealed type is "shape.Decimal"
main.py:6:17: note: Revealed type is "shape.Decimal"
main.py:7:18: error: Incompatible types in assignment (expression has type "Decimal", variable has type "Price")  [assignment]
main.py:8:15: error: Unsupported operand types for ** ("Price" and "str")  [operator]
main.py:8:20: error: Unsupported operand types for ** ("Price" and "float")  [operator]
main.py:9:5: error: Cannot infer value of type parameter "_E_contra" of "pow"  [misc]
main.py:10:5: error: Cannot infer value of type parameter "_M_contra" of "pow"  [misc]
""")

    def test_power_imported_owners(self):
        self.write("interfaces/units.pyi", """class Unit:
    def __pow__(self, n: int, mod: Unit | None = None) -> Unit: ...
""")
        self.write("interfaces/values.pyi", """from units import Unit as U
class Unit(U): ...
""")
        self.check("""from values import Unit
from units import Unit as Base
def f(x: Unit, y: Base) -> None:
    reveal_type(x ** 2)
    reveal_type(x.__pow__(1, y))
    reveal_type(pow(x, 1, x))
""", """main.py:4:17: note: Revealed type is "units.Unit"
main.py:5:17: note: Revealed type is "units.Unit"
main.py:6:17: note: Revealed type is "units.Unit"
""")

    def test_power_shadowing(self):
        self.write("interfaces/ops.pyi", """class X:
    def __pow__(self, n: int) -> X: ...
def power(x: X, n: int) -> str: ...
""")
        self.check("""from ops import X, power as pow
def f(x: X) -> str: return pow(x, 2)
""")
        self.check("""from ops import X
def pow(x: X, n: int) -> int: return n
def f(x: X) -> int: return pow(x, 1)
""")
        self.check("""from ops import X
def f(x: X, pow: int) -> None:
    reveal_type(x ** 2)
    pow(x, 2)
""", unsupported=True, oracle_code="operator")

    def test_power_declaration_errors(self):
        self.write("interfaces/ops.pyi", """class X:
    def __pow__(self, n: int, mod: str = 1) -> str: ...
""")
        self.check("from ops import X\n",
                   'interfaces/ops.pyi:2:42: error: Incompatible default for parameter "mod" '
                   '(default has type "int", parameter has type "str")  [assignment]\n')
        self.write("interfaces/ops.pyi", """class X:
    def __pow__(self, other: X) -> int: ...
class Y(X):
    def __rpow__(self, other: X) -> str: ...
""")
        self.check("from ops import X\n", unsupported=True, oracle_code="misc")

    def test_power_boundaries(self):
        prefix = 'from ops import X\nbad: int = "x"\nreveal_type(1)\n'
        for method in ("__pow__(self) -> int", "__rpow__(self, n: int = 1) -> int",
                       "__pow__(self, n: int, mod: int) -> int",
                       "__pow__(self, n: int, *, mod: int = 1) -> int",
                       "__rpow__(self, n: int, mod: Any = ...) -> X",
                       "__pow__(self, n: int, *mods: int) -> X",
                       "__pow__(self, n: Any) -> int", "__pow__(self, n: int) -> Any",
                       "__pow__(self, n: int) -> None",
                       "__pow__(self, n: int, mod: int = 1, extra: int = 2) -> X"):
            with self.subTest(method=method):
                self.write("interfaces/ops.pyi", f"from typing import Any\nclass X:\n    def {method}: ...\n")
                self.check(prefix, unsupported=True)
        self.write("interfaces/ops.pyi", "class X:\n    def __pow__(self, n: int) -> X: ...\n")
        for expr in ("x * * 2", "x ** n", "2 ** 3", "x ** 2 ** 3", "x ** [1]",
                     "pow(x)", "pow(x, 1, 2, 3)", "pow(x, 1, 2)", "pow(x, n)",
                     "pow(x, exp=1)", "pow(2, 3)", "x.__pow__(n=1)", "x ** " * 70 + "1"):
            with self.subTest(expr=expr):
                self.check(prefix + f"def f(x: X, n: int | str) -> None:\n    reveal_type({expr})\n",
                           unsupported=True)

    def test_subtraction_dispatch(self):
        self.write("interfaces/ops.pyi", """from typing import Self
class Base:
    def __sub__(self, other: int, /) -> Self: ...
    def __rsub__(self, other: int, /) -> str: ...
class Child(Base): ...
class Left:
    def __sub__(self, other: Left) -> object: ...
    def __rsub__(self, other: Left) -> int: ...
class Right(Left):
    def __rsub__(self, other: Left) -> bool: ...
class Other:
    def __rsub__(self, other: Left) -> float: ...
""")
        self.check("""from ops import Child, Left, Right, Other
def f(x: Child, a: Left, b: Right, c: Other) -> None:
    reveal_type(x - 1)
    reveal_type(1 - x)
    reveal_type(x.__sub__(-1))
    reveal_type(x.__rsub__(+1))
    reveal_type(a - b)
    reveal_type(b - a)
    reveal_type(b - b)
    reveal_type(a - c)
    wrong: Child = 1 - x
    x.__sub__("s")
    x.__rsub__("s")
    x.__sub__()
    x.__rsub__(1, 2)
    reveal_type(x - "s")
    reveal_type("s" - x)
    reveal_type(x - x)
    reveal_type(x - 1.5)
    reveal_type(1.5 - x)
""", """main.py:3:17: note: Revealed type is "ops.Child"
main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "ops.Child"
main.py:6:17: note: Revealed type is "str"
main.py:7:17: note: Revealed type is "bool"
main.py:8:17: note: Revealed type is "object"
main.py:9:17: note: Revealed type is "object"
main.py:10:17: note: Revealed type is "float"
main.py:11:20: error: Incompatible types in assignment (expression has type "str", variable has type "Child")  [assignment]
main.py:12:15: error: Unsupported operand types for - ("Child" and "str")  [operator]
main.py:13:16: error: Unsupported operand types for - ("str" and "Child")  [operator]
main.py:14:5: error: Too few arguments for "__sub__" of "Base"  [call-arg]
main.py:15:5: error: Too many arguments for "__rsub__" of "Base"  [call-arg]
main.py:16:17: note: Revealed type is "ops.Child"
main.py:16:21: error: Unsupported operand types for - ("Child" and "str")  [operator]
main.py:17:17: error: Unsupported operand types for - ("str" and "Child")  [operator]
main.py:17:17: note: Revealed type is "str"
main.py:18:17: note: Revealed type is "ops.Child"
main.py:18:21: error: Unsupported operand types for - ("Child" and "Child")  [operator]
main.py:19:17: note: Revealed type is "Any"
main.py:19:21: error: Unsupported operand types for - ("Child" and "float")  [operator]
main.py:20:17: note: Revealed type is "Any"
main.py:20:23: error: Unsupported operand types for - ("float" and "Child")  [operator]
""")

    def test_subtraction_precedence(self):
        self.write("interfaces/ops.pyi", """from typing import Self
class X:
    def __neg__(self) -> Self: ...
    def __sub__(self, other: int) -> Self: ...
    def __rsub__(self, other: int) -> float: ...
    def __add__(self, other: int) -> str: ...
    def __pow__(self, other: int) -> int: ...
""")
        self.check("""from ops import X
def f(x: X) -> None:
    reveal_type(-1)
    reveal_type(-1-x)
    reveal_type(x--2)
    reveal_type(-x - +2)
    reveal_type(1 - -x)
    reveal_type(x - 1 - 2 + 3)
    reveal_type(x - 1 * 2)
    reveal_type(1 - x ** 2)
    reveal_type(x - (1 - 2))
    reveal_type(1 + 2 - x)
    reveal_type(2 * 3 - x)
    reveal_type(-2-1)
    reveal_type(1.5 - 2)
    reveal_type(True - False)
    reveal_type(1--2)
""", """main.py:3:17: note: Revealed type is "Literal[-1]?"
main.py:4:17: note: Revealed type is "float"
main.py:5:17: note: Revealed type is "ops.X"
main.py:6:17: note: Revealed type is "ops.X"
main.py:7:17: note: Revealed type is "float"
main.py:8:17: note: Revealed type is "str"
main.py:9:17: note: Revealed type is "ops.X"
main.py:10:17: note: Revealed type is "int"
main.py:11:17: note: Revealed type is "ops.X"
main.py:12:17: note: Revealed type is "float"
main.py:13:17: note: Revealed type is "float"
main.py:14:17: note: Revealed type is "int"
main.py:15:17: note: Revealed type is "float"
main.py:16:17: note: Revealed type is "int"
main.py:17:17: note: Revealed type is "int"
""")

    def test_subtraction_strings(self):
        self.check("""reveal_type("s" - 1)
reveal_type(1 - "s")
reveal_type("s" - "s")
reveal_type(1.5 - "s")
""", """main.py:1:13: error: Unsupported operand types for - ("str" and "int")  [operator]
main.py:1:13: note: Revealed type is "int"
main.py:2:13: note: Revealed type is "int"
main.py:2:17: error: Unsupported operand types for - ("int" and "str")  [operator]
main.py:3:13: error: Unsupported left operand type for - ("str")  [operator]
main.py:3:13: note: Revealed type is "Any"
main.py:4:13: note: Revealed type is "float"
main.py:4:19: error: Unsupported operand types for - ("float" and "str")  [operator]
""")

    def test_subtraction_owners(self):
        self.write("interfaces/points.pyi", """class Delta: ...
class Point:
    def __sub__(self, p: Point) -> Delta: ...
""")
        self.write("interfaces/dates.pyi", """from points import Point
class Day(Point): ...
class Delta: ...
""")
        self.check("""from points import Delta, Point
from dates import Day
def f(a: Point, b: Day) -> Delta:
    reveal_type(b - a)
    reveal_type(a - b)
    return b - b
""", """main.py:4:17: note: Revealed type is "points.Delta"
main.py:5:17: note: Revealed type is "points.Delta"
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_subtraction_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        alias = next(line for line in lines if line.startswith("_Decimal:"))
        methods = [line for line in lines if line.startswith(("    def __sub__(", "    def __rsub__("))]
        self.assertEqual(len(methods), 2)
        self.write("interfaces/shape.pyi", "\n".join([
            "from typing import TypeAlias", alias, "class Decimal:", *methods, "class Price(Decimal): ..."]))
        self.check("""from shape import Decimal, Price
def f(p: Price, d: Decimal) -> None:
    reveal_type(p - d - 2)
    reveal_type(-2 - p)
    reveal_type(p.__sub__(-1))
    reveal_type(p.__rsub__(d))
    bad: Price = d - p
    p.__sub__("s")
    p.__rsub__(1.5)
    reveal_type(1.5 - p)
""", """main.py:3:17: note: Revealed type is "shape.Decimal"
main.py:4:17: note: Revealed type is "shape.Decimal"
main.py:5:17: note: Revealed type is "shape.Decimal"
main.py:6:17: note: Revealed type is "shape.Decimal"
main.py:7:18: error: Incompatible types in assignment (expression has type "Decimal", variable has type "Price")  [assignment]
main.py:8:15: error: Unsupported operand types for - ("Price" and "str")  [operator]
main.py:9:16: error: Unsupported operand types for - ("float" and "Price")  [operator]
main.py:10:17: note: Revealed type is "Any"
main.py:10:23: error: Unsupported operand types for - ("float" and "Price")  [operator]
""")

    def test_subtraction_overload_aliases(self):
        self.write("interfaces/alias.pyi", """from typing import NoReturn as Bottom, overload as variant
from typing_extensions import Self as S
class Frame:
    @variant
    def __sub__(self, rhs: Special, /) -> Bottom: ...
    @variant
    def __sub__(self, rhs: S, /) -> int: ...
    @variant
    def __sub__(self, rhs: str, /) -> S: ...
class Special(Frame): ...
""")
        self.write("interfaces/sub.pyi", """from alias import Frame
class Part(Frame): ...
""")
        self.check("""from alias import Frame, Special
from sub import Part
def f(x: Frame, y: Part, z: Special) -> None:
    reveal_type(x - z)
    reveal_type(y - y)
    reveal_type(y - "")
    reveal_type(y - x)
""", """main.py:4:17: note: Revealed type is "Never"
main.py:5:17: note: Revealed type is "int"
main.py:6:17: note: Revealed type is "sub.Part"
main.py:7:17: error: No overload variant of "__sub__" of "Frame" matches argument type "Frame"  [operator]
main.py:7:17: note: Possible overload variants:
main.py:7:17: note:     def __sub__(self, Special, /) -> Never
main.py:7:17: note:     def __sub__(self, Part, /) -> int
main.py:7:17: note:     def __sub__(self, str, /) -> Part
main.py:7:17: note: Revealed type is "Any"
""")

    def test_subtraction_overloads(self):
        self.write("interfaces/other.pyi", """from typing import overload, Self
class Base:
    @overload
    def __sub__(self, n: Base, /) -> object: ...
    @overload
    def __sub__(self, n: int, /) -> Self: ...
class Child(Base):
    @overload
    def __rsub__(self, n: Base, /) -> bool: ...
    @overload
    def __rsub__(self, n: int, /) -> str: ...
class Leaf(Child): ...
class Foreign:
    def __rsub__(self, n: Base, /) -> float: ...
""")
        self.check("""from other import Base, Child, Leaf, Foreign
def valid(a: Base, b: Child, c: Leaf, x: Foreign) -> Leaf:
    first: bool = a - b
    second: str = 2 - c
    third: float = c - x
    return c - 1
""")
        self.check("""from other import Base, Child, Leaf, Foreign
def f(a: Base, b: Child, c: Leaf, x: Foreign) -> None:
    reveal_type(a - b)
    reveal_type(b - b)
    reveal_type(b - c)
    reveal_type(c - 1)
    reveal_type(2 - c)
    reveal_type(b - x)
    reveal_type(b.__sub__(b))
    reveal_type(b.__rsub__(b))
    bad: int = 1 - b
    reveal_type(b - "x")
    reveal_type(x - c)
""", """main.py:3:17: note: Revealed type is "bool"
main.py:4:17: note: Revealed type is "object"
main.py:5:17: note: Revealed type is "bool"
main.py:6:17: note: Revealed type is "other.Leaf"
main.py:7:17: note: Revealed type is "str"
main.py:8:17: note: Revealed type is "float"
main.py:9:17: note: Revealed type is "object"
main.py:10:17: note: Revealed type is "bool"
main.py:11:16: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:12:17: error: No overload variant of "__sub__" of "Base" matches argument type "str"  [operator]
main.py:12:17: note: Possible overload variants:
main.py:12:17: note:     def __sub__(self, Base, /) -> object
main.py:12:17: note:     def __sub__(self, int, /) -> Child
main.py:12:17: note: Revealed type is "Any"
main.py:13:17: error: No overload variant of "__rsub__" of "Child" matches argument type "Foreign"  [operator]
main.py:13:17: note: Possible overload variants:
main.py:13:17: note:     def __rsub__(self, Base, /) -> bool
main.py:13:17: note:     def __rsub__(self, int, /) -> str
main.py:13:17: note: Revealed type is "Any"
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_subtraction_date_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/datetime.pyi").read_text().splitlines()
        # Only date's three variants; no datetime override or other methods.
        self.write("interfaces/ops.pyi", "\n".join([
            "from typing import overload, Self, NoReturn", "class timedelta: ...",
            "class date:", *lines[104:110], "class datetime(date): ...", "class Child(date): ...",
        ]))
        self.check("""from ops import date, datetime, Child, timedelta
def valid(a: date, b: datetime, c: Child, d: timedelta) -> Child:
    delta: timedelta = c - c
    bottom: str = a - b
    return c - delta
""")
        self.check("""from ops import date, datetime, Child, timedelta
def f(a: date, b: datetime, c: Child, d: timedelta) -> None:
    reveal_type(a - a)
    reveal_type(c - c)
    reveal_type(c - d - d)
    reveal_type(c.__sub__(d))
    reveal_type(a - b)
    v = a - b
    reveal_type(v)
    bad: Child = a - d
    reveal_type(c - a)
    a.__sub__(1)
    reveal_type(a.__sub__(b))
""", """main.py:3:17: note: Revealed type is "ops.timedelta"
main.py:4:17: note: Revealed type is "ops.timedelta"
main.py:5:17: note: Revealed type is "ops.Child"
main.py:6:17: note: Revealed type is "ops.Child"
main.py:7:17: note: Revealed type is "Never"
main.py:8:9: error: Need type annotation for "v"  [var-annotated]
main.py:9:17: note: Revealed type is "Never"
main.py:10:18: error: Incompatible types in assignment (expression has type "date", variable has type "Child")  [assignment]
main.py:11:17: error: No overload variant of "__sub__" of "date" matches argument type "date"  [operator]
main.py:11:17: note: Possible overload variants:
main.py:11:17: note:     def __sub__(self, datetime, /) -> Never
main.py:11:17: note:     def __sub__(self, Child, /) -> timedelta
main.py:11:17: note:     def __sub__(self, timedelta, /) -> Child
main.py:11:17: note: Revealed type is "Any"
main.py:12:5: error: No overload variant of "__sub__" of "date" matches argument type "int"  [operator]
main.py:12:5: note: Possible overload variants:
main.py:12:5: note:     def __sub__(self, datetime, /) -> Never
main.py:12:5: note:     def __sub__(self, date, /) -> timedelta
main.py:12:5: note:     def __sub__(self, timedelta, /) -> date
main.py:13:17: note: Revealed type is "Never"
""")
        self.check("""from ops import date, datetime
def f(a: date, b: datetime) -> None:
    reveal_type(a)
    a.__sub__(b)
    bad: int = "dead"
""", unsupported=True)

    def test_subtraction_overload_boundaries(self):
        start = """from typing import overload, Any
class X:
    @overload
    def __sub__(self, n: X) -> int: ...
    @overload
"""
        prefix = 'from ops import X\nbad: int = "s"\nreveal_type(1)\n'
        for variant in ("self", "self, n: int = 1", "self, *n: int", "self, n: Any",
                        "self, *, n: int", "self, n: Missing"):
            with self.subTest(variant=variant):
                self.write("interfaces/ops.pyi", start + f"    def __sub__({variant}) -> str: ...\n")
                self.check(prefix, unsupported=True)
        stub = start + "    def __sub__(self, n: int) -> str: ...\n"
        self.write("interfaces/ops.pyi", stub)
        self.check(prefix + """def f(x: X, y: X | int) -> None:
    reveal_type(x - 1)
    reveal_type(x - y)
""", unsupported=True)
        self.write("interfaces/ops.pyi", stub + """class Y(X):
    def __rsub__(self, n: X) -> str: ...
""")
        self.check("from ops import X\n", unsupported=True, oracle_code="misc")

    def test_subtraction_boundaries(self):
        prefix = 'from ops import X\nbad: int = "x"\nreveal_type(1)\n'
        for method in ("__sub__(self) -> int", "__rsub__(self, n: int = 1) -> int",
                       "__sub__(self, n: int, m: int) -> int",
                       "__rsub__(self, *, n: int) -> X", "__sub__(self, *n: int) -> X",
                       "__sub__(self, n: Any) -> int", "__rsub__(self, n: int) -> Any",
                       "__sub__(self, n: int) -> None"):
            with self.subTest(method=method):
                self.write("interfaces/ops.pyi", f"from typing import Any\nclass X:\n    def {method}: ...\n")
                self.check(prefix, unsupported=True)
        self.write("interfaces/ops.pyi", "class X:\n    def __sub__(self, n: int) -> X: ...\n")
        for expr in ("x - n", "n - x", "x - [1]", "x.__sub__(n=1)", "1 - x",
                     "x -", "x -= 1"):
            with self.subTest(expr=expr):
                self.check(prefix + f"def f(x: X, n: int | str) -> None:\n    reveal_type(x - 1)\n    {expr}\n",
                           unsupported=True)
        self.write("interfaces/ops.pyi", """class X:
    def __sub__(self, n: X) -> int: ...
class Y(X):
    def __rsub__(self, n: X) -> str: ...
""")
        self.check("from ops import X\n", unsupported=True, oracle_code="misc")

    def test_conversion_inheritance(self):
        self.write("interfaces/number.pyi", """class Base:
    def __index__(self, /) -> int: ...
class Floating:
    def __float__(self) -> float: ...
class Integral:
    def __int__(self) -> int: ...
class Truncated:
    def __trunc__(self) -> int: ...
""")
        self.write("interfaces/child.pyi", """from number import Base, Floating, Integral
class Indexed(Base): ...
class Both(Floating, Integral): ...
""")
        self.check("""from child import Indexed, Both
from number import Truncated
import operator as op
from operator import index as idx
def f(i: Indexed, x: Both, t: Truncated) -> None:
    reveal_type(float(i))
    reveal_type(int(i))
    reveal_type(op.index(i))
    reveal_type(idx(i))
    reveal_type(i.__index__())
    reveal_type(x.__int__())
    reveal_type(x.__float__())
    reveal_type(t.__trunc__())
    reveal_type(int(t))
    reveal_type(float(x))
    reveal_type(int(x))
    wrong: str = int(i)
    bad: int = float(x)
    i.__index__(1)
    x.__float__(1)
    x.__int__(1)
""", """main.py:6:17: note: Revealed type is "float"
main.py:7:17: note: Revealed type is "int"
main.py:8:17: note: Revealed type is "int"
main.py:9:17: note: Revealed type is "int"
main.py:10:17: note: Revealed type is "int"
main.py:11:17: note: Revealed type is "int"
main.py:12:17: note: Revealed type is "float"
main.py:13:17: note: Revealed type is "int"
main.py:14:17: note: Revealed type is "int"
main.py:15:17: note: Revealed type is "float"
main.py:16:17: note: Revealed type is "int"
main.py:17:18: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:18:16: error: Incompatible types in assignment (expression has type "float", variable has type "int")  [assignment]
main.py:19:5: error: Too many arguments for "__index__" of "Base"  [call-arg]
main.py:20:5: error: Too many arguments for "__float__" of "Floating"  [call-arg]
main.py:21:5: error: Too many arguments for "__int__" of "Integral"  [call-arg]
""")

    def test_conversion_missing(self):
        self.write("interfaces/kinds.pyi", """class Floating:
    def __float__(self) -> float: ...
class Integral:
    def __int__(self) -> int: ...
class Plain: ...
""")
        self.check("""from kinds import Floating, Integral, Plain
from operator import index as idx
def f(x: Floating, y: Integral, z: Plain) -> None:
    reveal_type(int(x))
    reveal_type(float(y))
    reveal_type(idx(y))
    int(z)
    float(z)
    idx(z)
""", """main.py:4:17: error: No overload variant of "int" matches argument type "Floating"  [call-overload]
main.py:4:17: note: Possible overload variants:
main.py:4:17: note:     def int(str | Buffer | SupportsInt | SupportsIndex | SupportsTrunc = ..., /) -> int
main.py:4:17: note:     def int(str | bytes | bytearray, /, base: SupportsIndex) -> int
main.py:4:17: note: Revealed type is "Any"
main.py:5:17: note: Revealed type is "float"
main.py:5:23: error: Argument 1 to "float" has incompatible type "Integral"; expected "str | Buffer | SupportsFloat | SupportsIndex"  [arg-type]
main.py:6:17: note: Revealed type is "int"
main.py:6:21: error: Argument 1 to "index" has incompatible type "Integral"; expected "SupportsIndex"  [arg-type]
main.py:7:5: error: No overload variant of "int" matches argument type "Plain"  [call-overload]
main.py:7:5: note: Possible overload variants:
main.py:7:5: note:     def int(str | Buffer | SupportsInt | SupportsIndex | SupportsTrunc = ..., /) -> int
main.py:7:5: note:     def int(str | bytes | bytearray, /, base: SupportsIndex) -> int
main.py:8:11: error: Argument 1 to "float" has incompatible type "Plain"; expected "str | Buffer | SupportsFloat | SupportsIndex"  [arg-type]
main.py:9:9: error: Argument 1 to "index" has incompatible type "Plain"; expected "SupportsIndex"  [arg-type]
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_conversion_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        methods = [line for line in lines if line.startswith(("    def __float__(", "    def __int__(", "    def __trunc__("))]
        self.assertEqual(len(methods), 3)
        self.write("interfaces/shape.pyi", "\n".join(["class Decimal:", *methods, "class Price(Decimal): ..."]))
        self.check("""from shape import Price
def f(x: Price) -> None:
    reveal_type(int(x))
    reveal_type(float(x))
    reveal_type(x.__trunc__())
    bad: str = float(x)
""", """main.py:3:17: note: Revealed type is "int"
main.py:4:17: note: Revealed type is "float"
main.py:5:17: note: Revealed type is "int"
main.py:6:16: error: Incompatible types in assignment (expression has type "float", variable has type "str")  [assignment]
""")

    def test_conversion_shadow(self):
        self.write("interfaces/custom.pyi", """class X:
    def __index__(self) -> int: ...
""")
        self.check("""from custom import X
from typing import Callable
def f(x: X, float: Callable[[X], str], int: Callable[[X], str]) -> None:
    a: str = float(x)
    b: str = int(x)
""")
        self.check("""from custom import X
def f(float: int, x: X) -> None:
    float(x)
""", unsupported=True, oracle_code="operator")
        self.check("""from custom import X
def f(x: X) -> None:
    int(x)
    int = 1
""", unsupported=True, oracle_code="used-before-def")
        self.write("interfaces/operator.pyi", "from custom import X\ndef index(x: X) -> str: ...\n")
        self.check("""from custom import X
import operator
def f(x: X) -> str:
    return operator.index(x)
""")

        self.write("interfaces/custom.pyi", """class X:
    def int(self) -> str: ...
    def __index__(self) -> int: ...
""")
        self.check("from custom import X\n", unsupported=True, oracle_code="valid-type")

    def test_conversion_boundaries(self):
        prefix = 'from custom import X\nbad: int = "x"\nreveal_type(1)\n'
        for method in ("__int__(self)", "__float__(self) -> int", "__index__(self) -> bool",
                       "__int__(self) -> Any", "__trunc__(self) -> None",
                       "__index__(self, n: int = 1) -> int", "__float__(self, *args: int) -> float",
                       "__int__(self, *, base: int) -> int", "__float__() -> float"):
            with self.subTest(method=method):
                self.write("interfaces/custom.pyi", f"from typing import Any\nclass X:\n    def {method}: ...\n")
                self.check(prefix, unsupported=True)
        self.write("interfaces/custom.pyi", "class X:\n    def __index__(self) -> int: ...\n")
        for expr in ("int(x, 2)", "int(x=x)", "float(x, x)", "float(x=x)", "index(x, x)",
                     "index(x=x)", "int(u)", "float(u)", "index(u)"):
            with self.subTest(expr=expr):
                self.check(prefix + "from operator import index\ndef f(x: X, u: X | None) -> None:\n"
                           + f"    reveal_type(int(x))\n    {expr}\n", unsupported=True)

    def test_complex_callers(self):
        self.write("interfaces/number.pyi", """class Base:
    def __complex__(self) -> complex: ...
class Index:
    def __index__(self) -> int: ...
class Floating:
    def __float__(self) -> float: ...
def consume(x: complex) -> complex: ...
""")
        self.write("interfaces/values.pyi", """from number import Base
class Child(Base): ...
def value() -> Child: ...
""")
        self.check("""from values import Child, value
from number import Index, Floating, consume
def f(c: Child, i: Index, x: Floating, z: complex) -> complex:
    reveal_type(c.__complex__())
    reveal_type(complex(c))
    reveal_type(complex(value()))
    reveal_type(complex(x))
    reveal_type(complex(i))
    reveal_type(complex(c, x))
    reveal_type(complex(x, i))
    reveal_type(complex(z, z))
    reveal_type(complex())
    reveal_type(complex("2j"))
    reveal_type(complex(1.2, True))
    reveal_type(consume(complex(c)))
    consume(True)
    consume(1)
    consume(1.5)
    consume(c)
    consume(x)
    consume(i)
    c.__complex__(1)
    return 1.2
""", """main.py:4:17: note: Revealed type is "complex"
main.py:5:17: note: Revealed type is "complex"
main.py:6:17: note: Revealed type is "complex"
main.py:7:17: note: Revealed type is "complex"
main.py:8:17: note: Revealed type is "complex"
main.py:9:17: note: Revealed type is "complex"
main.py:10:17: note: Revealed type is "complex"
main.py:11:17: note: Revealed type is "complex"
main.py:12:17: note: Revealed type is "complex"
main.py:13:17: note: Revealed type is "complex"
main.py:14:17: note: Revealed type is "complex"
main.py:15:17: note: Revealed type is "complex"
main.py:19:13: error: Argument 1 to "consume" has incompatible type "Child"; expected "complex"  [arg-type]
main.py:20:13: error: Argument 1 to "consume" has incompatible type "Floating"; expected "complex"  [arg-type]
main.py:21:13: error: Argument 1 to "consume" has incompatible type "Index"; expected "complex"  [arg-type]
main.py:22:5: error: Too many arguments for "__complex__" of "Base"  [call-arg]
""")

    def test_complex_operator_parameters(self):
        self.write("interfaces/custom.pyi", """class X:
    def __add__(self, x: complex) -> str: ...
    def __radd__(self, x: complex) -> int: ...
""")
        self.check("""from custom import X
def f(x: X, z: complex) -> None:
    reveal_type(z + x)
    reveal_type(x + z)
    reveal_type(x + 1.5)
""", """main.py:3:17: note: Revealed type is "int"
main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "str"
""")

    def test_complex_arithmetic(self):
        self.check("""def f(z: complex, n: int, x: float) -> None:
    a: complex = True
    b: complex = 2
    c: complex = x
    reveal_type(1j)
    reveal_type(-1.5J)
    reveal_type(2 + 3j)
    reveal_type(+z)
    reveal_type(abs(z))
    reveal_type(x - z)
    reveal_type(z * n)
    reveal_type(z / 2)
    reveal_type(2 ** z)
    reveal_type(z ** 2)
    reveal_type(z + True)
    bad: float = z
    worse: int = z
    wrong: complex = "s"
def g(z: complex) -> float:
    return z
""", """main.py:5:17: note: Revealed type is "complex"
main.py:6:17: note: Revealed type is "complex"
main.py:7:17: note: Revealed type is "complex"
main.py:8:17: note: Revealed type is "complex"
main.py:9:17: note: Revealed type is "float"
main.py:10:17: note: Revealed type is "complex"
main.py:11:17: note: Revealed type is "complex"
main.py:12:17: note: Revealed type is "complex"
main.py:13:17: note: Revealed type is "complex"
main.py:14:17: note: Revealed type is "complex"
main.py:15:17: note: Revealed type is "complex"
main.py:16:18: error: Incompatible types in assignment (expression has type "complex", variable has type "float")  [assignment]
main.py:17:18: error: Incompatible types in assignment (expression has type "complex", variable has type "int")  [assignment]
main.py:18:22: error: Incompatible types in assignment (expression has type "str", variable has type "complex")  [assignment]
main.py:20:12: error: Incompatible return value type (got "complex", expected "float")  [return-value]
""")

    def test_complex_negative(self):
        self.write("interfaces/number.pyi", """class C:
    def __complex__(self) -> complex: ...
class Integer:
    def __int__(self) -> int: ...
""")
        self.check("""from number import C, Integer
def f(x: C, i: Integer, z: complex) -> None:
    reveal_type(complex(i))
    complex(1, x)
    complex("1", 2)
    float(z)
    int(z)
    float(x)
""", """main.py:3:17: error: No overload variant of "complex" matches argument type "Integer"  [call-overload]
main.py:3:17: note: Possible overload variants:
main.py:3:17: note:     def complex(real: complex | SupportsComplex | SupportsFloat | SupportsIndex = ..., imag: complex | SupportsFloat | SupportsIndex = ...) -> complex
main.py:3:17: note:     def complex(real: str | SupportsComplex | SupportsFloat | SupportsIndex | complex) -> complex
main.py:3:17: note: Revealed type is "Any"
main.py:4:5: error: No overload variant of "complex" matches argument types "int", "C"  [call-overload]
main.py:4:5: note: Possible overload variants:
main.py:4:5: note:     def complex(real: complex | SupportsComplex | SupportsFloat | SupportsIndex = ..., imag: complex | SupportsFloat | SupportsIndex = ...) -> complex
main.py:4:5: note:     def complex(real: str | SupportsComplex | SupportsFloat | SupportsIndex | complex) -> complex
main.py:5:5: error: No overload variant of "complex" matches argument types "str", "int"  [call-overload]
main.py:5:5: note: Possible overload variants:
main.py:5:5: note:     def complex(real: complex | SupportsComplex | SupportsFloat | SupportsIndex = ..., imag: complex | SupportsFloat | SupportsIndex = ...) -> complex
main.py:5:5: note:     def complex(real: str | SupportsComplex | SupportsFloat | SupportsIndex | complex) -> complex
main.py:6:11: error: Argument 1 to "float" has incompatible type "complex"; expected "str | Buffer | SupportsFloat | SupportsIndex"  [arg-type]
main.py:7:5: error: No overload variant of "int" matches argument type "complex"  [call-overload]
main.py:7:5: note: Possible overload variants:
main.py:7:5: note:     def int(str | Buffer | SupportsInt | SupportsIndex | SupportsTrunc = ..., /) -> int
main.py:7:5: note:     def int(str | bytes | bytearray, /, base: SupportsIndex) -> int
main.py:8:11: error: Argument 1 to "float" has incompatible type "C"; expected "str | Buffer | SupportsFloat | SupportsIndex"  [arg-type]
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_complex_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        methods = [line for line in lines if line.startswith(("    def __complex__(", "    def __float__("))]
        self.assertEqual(len(methods), 2)
        self.write("interfaces/shape.pyi", "\n".join(["class Decimal:", *methods, "class Price(Decimal): ..."]))
        self.check("""from shape import Price
def f(p: Price) -> complex:
    reveal_type(p.__complex__())
    reveal_type(complex(p, p))
    bad: float = complex(p)
    return complex(p)
""", """main.py:3:17: note: Revealed type is "complex"
main.py:4:17: note: Revealed type is "complex"
main.py:5:18: error: Incompatible types in assignment (expression has type "complex", variable has type "float")  [assignment]
""")

    def test_builtin_annotation_scopes(self):
        for typ in ("bool", "int", "float", "complex", "str", "bytes", "object",
                    "list[int]", "dict[str, int]", "tuple[int]"):
            name = typ.split("[")[0]
            shadows = {
                "module": f"{name} = 1\ndef f(x: {typ}) -> None: pass",
                "parameter": f"def f({name}: int, value: {typ}) -> None:\n    x: {typ} = value",
                "constructor": (f"class C:\n    def __init__(self, {name}: int, value: {typ}) -> None:\n"
                                f"        self.x: {typ} = value"),
                "field": f"class C:\n    {name}: int\n    x: {typ}",
                "method": (f"class C:\n    def {name}(self) -> int: return 1\n"
                           f"    def f(self, x: {typ}) -> None: pass"),
            }
            for scope, source in shadows.items():
                with self.subTest(typ=typ, scope=scope):
                    self.check(source + "\n", unsupported=True, oracle_code="valid-type")
            with self.subTest(typ=typ, scope="outside binding"):
                self.check(f"def f({name}: {typ}) -> {typ}: return {name}\n"
                           f"class C:\n    x: {typ}\n    {name}: int\n")

    def test_builtin_annotation_forms_and_atomicity(self):
        for statement in ("x: str | None = None", "x = 'ok'  # type: str",
                          "x: list[dict[int, str]] = []", "x: 'str' = 'ok'"):
            with self.subTest(statement=statement):
                self.check("reveal_type(1)\ndef f(str: int) -> None:\n    " + statement + "\n",
                           unsupported=True, oracle_code="valid-type")
        self.check("""class C:
    def int(self) -> int: return 1
    def f(self, x: list[int]) -> None: pass
""", unsupported=True, oracle_code="valid-type")
        self.check("""from typing import Counter
def f(int: str, counts: Counter[str]) -> None:
    local: Counter[str] = counts
""")
        self.check("""class C:
    str: int
    def f(self) -> None:
        x: str = "ok"
    def __init__(self, int: int) -> None:
        self.i = int
""")

    def test_complex_shadowing(self):
        self.write("interfaces/shapes.pyi", "class X:\n    def __complex__(self) -> complex: ...\n")
        self.check("""from shapes import X
from typing import Callable
def f(x: X, complex: Callable[[X], str]) -> str:
    return complex(x)
""")
        self.check("""from shapes import X
def f(x: X, complex: int) -> None:
    complex(x)
""", unsupported=True, oracle_code="operator")

        self.check("""def f(complex: int) -> None:
    a: complex = 1j
""", unsupported=True, oracle_code="valid-type")

    def test_complex_boundaries(self):
        prefix = 'from shapes import X\nbad: int = "s"\nreveal_type(1)\n'
        for method in ("__complex__(self)", "__complex__(self) -> float", "__complex__(self) -> Any",
                       "__complex__(self) -> None", "__complex__(self, n: int = 0) -> complex",
                       "__complex__(self, *args: int) -> complex", "__complex__() -> complex"):
            with self.subTest(method=method):
                self.write("interfaces/shapes.pyi", f"from typing import Any\nclass X:\n    def {method}: ...\n")
                self.check(prefix, unsupported=True)
        self.write("interfaces/shapes.pyi", "class X:\n    def __complex__(self) -> complex: ...\n")
        for expr in ("complex(x, 2, 3)", "complex(real=x)", "complex(u)", "complex([x])",
                     "z < z", "z // 2", "2 % z", "z + x", "1 j", "1e2j", "1jj"):
            with self.subTest(expr=expr):
                self.check(prefix + "def f(x: X, z: complex, u: X | None) -> None:\n"
                           + f"    reveal_type(complex(x))\n    {expr}\n", unsupported=True)

    def test_rounding_overloads(self):
        self.write("interfaces/number.pyi", """from typing import overload, Self
class Base:
    @overload
    def __round__(self) -> int: ...
    @overload
    def __round__(self, ndigits: int, /) -> Self: ...
class Index:
    def __index__(self) -> int: ...
""")
        self.write("interfaces/values.pyi", """from number import Base
class Child(Base): ...
def value() -> Child: ...
""")
        self.check("""from values import Child, value
from number import Index
def f(x: Child, i: Index) -> None:
    reveal_type(x.__round__())
    reveal_type(x.__round__(1))
    reveal_type(round(x))
    reveal_type(round(x, None))
    reveal_type(round(x, i))
    reveal_type(round(x, ndigits=True))
    reveal_type(round(number=value(), ndigits=-1))
    bad: int = round(x, 2)
    bad2: Child = round(x)
    reveal_type(round(x, "s"))
    x.__round__("s")
    x.__round__(i)
    x.__round__(None)
""", """main.py:4:17: note: Revealed type is "int"
main.py:5:17: note: Revealed type is "values.Child"
main.py:6:17: note: Revealed type is "int"
main.py:7:17: note: Revealed type is "int"
main.py:8:17: note: Revealed type is "values.Child"
main.py:9:17: note: Revealed type is "values.Child"
main.py:10:17: note: Revealed type is "values.Child"
main.py:11:16: error: Incompatible types in assignment (expression has type "Child", variable has type "int")  [assignment]
main.py:12:19: error: Incompatible types in assignment (expression has type "int", variable has type "Child")  [assignment]
main.py:13:17: error: No overload variant of "round" matches argument types "Child", "str"  [call-overload]
main.py:13:17: note: Possible overload variants:
main.py:13:17: note:     def [_T] round(number: _SupportsRound1[_T], ndigits: None = ...) -> _T
main.py:13:17: note:     def [_T] round(number: _SupportsRound2[_T], ndigits: SupportsIndex) -> _T
main.py:13:17: note: Revealed type is "Any"
main.py:14:5: error: No overload variant of "__round__" of "Base" matches argument type "str"  [call-overload]
main.py:14:5: note: Possible overload variants:
main.py:14:5: note:     def __round__(self) -> int
main.py:14:5: note:     def __round__(self, int, /) -> Child
main.py:15:5: error: No overload variant of "__round__" of "Base" matches argument type "Index"  [call-overload]
main.py:15:5: note: Possible overload variants:
main.py:15:5: note:     def __round__(self) -> int
main.py:15:5: note:     def __round__(self, int, /) -> Child
main.py:16:5: error: No overload variant of "__round__" of "Base" matches argument type "None"  [call-overload]
main.py:16:5: note: Possible overload variants:
main.py:16:5: note:     def __round__(self) -> int
main.py:16:5: note:     def __round__(self, int, /) -> Child
""")

    def test_rounding_shapes(self):
        self.write("interfaces/number.pyi", """class Whole:
    def __round__(self) -> str: ...
class Digits:
    def __round__(self, n: int) -> bool: ...
class Both:
    def __round__(self, n: int = ...) -> float: ...
class Plain: ...
""")
        self.check("""from number import Whole, Digits, Both, Plain
def f(w: Whole, d: Digits, b: Both, p: Plain) -> None:
    reveal_type(round(w))
    reveal_type(round(d, 0))
    reveal_type(round(b))
    reveal_type(round(b, 2))
    reveal_type(round(1.5))
    reveal_type(round(1.5, 2))
    reveal_type(round(True, 2))
    reveal_type(round(2, None))
    round(p)
    round(d)
    round(w, 1)
    round(b, 1.5)
    d.__round__()
    w.__round__(1)
""", """main.py:3:17: note: Revealed type is "str"
main.py:4:17: note: Revealed type is "bool"
main.py:5:17: note: Revealed type is "float"
main.py:6:17: note: Revealed type is "float"
main.py:7:17: note: Revealed type is "int"
main.py:8:17: note: Revealed type is "float"
main.py:9:17: note: Revealed type is "int"
main.py:10:17: note: Revealed type is "int"
main.py:11:5: error: No overload variant of "round" matches argument type "Plain"  [call-overload]
main.py:11:5: note: Possible overload variants:
main.py:11:5: note:     def [_T] round(number: _SupportsRound1[_T], ndigits: None = ...) -> _T
main.py:11:5: note:     def [_T] round(number: _SupportsRound2[_T], ndigits: SupportsIndex) -> _T
main.py:12:5: error: No overload variant of "round" matches argument type "Digits"  [call-overload]
main.py:12:5: note: Possible overload variants:
main.py:12:5: note:     def [_T] round(number: _SupportsRound1[_T], ndigits: None = ...) -> _T
main.py:12:5: note:     def [_T] round(number: _SupportsRound2[_T], ndigits: SupportsIndex) -> _T
main.py:13:5: error: No overload variant of "round" matches argument types "Whole", "int"  [call-overload]
main.py:13:5: note: Possible overload variants:
main.py:13:5: note:     def [_T] round(number: _SupportsRound1[_T], ndigits: None = ...) -> _T
main.py:13:5: note:     def [_T] round(number: _SupportsRound2[_T], ndigits: SupportsIndex) -> _T
main.py:14:5: error: No overload variant of "round" matches argument types "Both", "float"  [call-overload]
main.py:14:5: note: Possible overload variants:
main.py:14:5: note:     def [_T] round(number: _SupportsRound1[_T], ndigits: None = ...) -> _T
main.py:14:5: note:     def [_T] round(number: _SupportsRound2[_T], ndigits: SupportsIndex) -> _T
main.py:15:5: error: Missing positional argument "n" in call to "__round__" of "Digits"  [call-arg]
main.py:16:5: error: Too many arguments for "__round__" of "Whole"  [call-arg]
""")

    def test_rounding_math(self):
        self.write("interfaces/number.pyi", """class Base:
    def __floor__(self) -> str: ...
    def __ceil__(self) -> float: ...
    def __trunc__(self) -> int: ...
class Child(Base): ...
class Floating:
    def __float__(self) -> float: ...
class Index:
    def __index__(self) -> int: ...
class Plain: ...
""")
        self.check("""from number import Child, Floating, Index, Plain
import math as m
from math import floor as down, ceil, trunc
def f(x: Child, y: Floating, i: Index, p: Plain) -> None:
    reveal_type(x.__floor__())
    reveal_type(x.__ceil__())
    reveal_type(m.floor(x))
    reveal_type(m.ceil(x))
    reveal_type(m.trunc(x))
    reveal_type(down(x))
    reveal_type(ceil(x))
    reveal_type(trunc(x))
    reveal_type(down(y))
    reveal_type(m.ceil(i))
    reveal_type(m.floor(1.5))
    bad: int = down(x)
    x.__ceil__(1)
    m.floor(p)
    ceil(p)
""", """main.py:5:17: note: Revealed type is "str"
main.py:6:17: note: Revealed type is "float"
main.py:7:17: note: Revealed type is "str"
main.py:8:17: note: Revealed type is "float"
main.py:9:17: note: Revealed type is "int"
main.py:10:17: note: Revealed type is "str"
main.py:11:17: note: Revealed type is "float"
main.py:12:17: note: Revealed type is "int"
main.py:13:17: note: Revealed type is "int"
main.py:14:17: note: Revealed type is "int"
main.py:15:17: note: Revealed type is "int"
main.py:16:16: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:17:5: error: Too many arguments for "__ceil__" of "Base"  [call-arg]
main.py:18:5: error: No overload variant of "floor" matches argument type "Plain"  [call-overload]
main.py:18:5: note: Possible overload variants:
main.py:18:5: note:     def [_T] floor(_SupportsFloor[_T], /) -> _T
main.py:18:5: note:     def floor(SupportsFloat | SupportsIndex, /) -> int
main.py:19:5: error: No overload variant of "ceil" matches argument type "Plain"  [call-overload]
main.py:19:5: note: Possible overload variants:
main.py:19:5: note:     def [_T] ceil(_SupportsCeil[_T], /) -> _T
main.py:19:5: note:     def ceil(SupportsFloat | SupportsIndex, /) -> int
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_rounding_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        methods = [line for line in lines if line.startswith(("    def __round__(", "    def __floor__(", "    def __ceil__("))]
        self.assertEqual(len(methods), 4)
        self.write("interfaces/shape.pyi", "\n".join(["from typing import overload", "class Decimal:",
                   "    @overload", methods[0], "    @overload", *methods[1:], "class Price(Decimal): ..."]))
        self.check("""from shape import Price
from math import floor, ceil
def f(x: Price) -> None:
    reveal_type(round(x))
    reveal_type(round(x, 2))
    reveal_type(x.__round__(2))
    reveal_type(floor(x))
    reveal_type(ceil(x))
    bad: Price = round(x, 1)
    x.__round__("s")
""", """main.py:4:17: note: Revealed type is "int"
main.py:5:17: note: Revealed type is "shape.Decimal"
main.py:6:17: note: Revealed type is "shape.Decimal"
main.py:7:17: note: Revealed type is "int"
main.py:8:17: note: Revealed type is "int"
main.py:9:18: error: Incompatible types in assignment (expression has type "Decimal", variable has type "Price")  [assignment]
main.py:10:5: error: No overload variant of "__round__" of "Decimal" matches argument type "str"  [call-overload]
main.py:10:5: note: Possible overload variants:
main.py:10:5: note:     def __round__(self) -> int
main.py:10:5: note:     def __round__(self, int, /) -> Decimal
""")

    def test_rounding_nullable_default(self):
        self.write("interfaces/number.pyi", """class X:
    def __round__(self, ndigits: int | None = None) -> str: ...
""")
        self.check("""from number import X
def f(x: X) -> None:
    a: str = round(x)
    b: str = round(x, 1)
    c: str = x.__round__(None)
""")

    def test_rounding_shadowing(self):
        self.check("""def round(x: int) -> str: return "ok"
s: str = round(1)
""")
        self.write("interfaces/custom.pyi", "def convert(n: int) -> str: ...\n")
        self.check("from custom import convert as round\ns: str = round(1)\n")
        self.check("""def f(round: int) -> None:
    round(1)
""", unsupported=True, oracle_code="operator")
        self.write("interfaces/math.pyi", "def floor(n: int) -> str: ...\n")
        self.check("import math\ns: str = math.floor(2)\n")

    def test_rounding_boundaries(self):
        prefix = 'from custom import X\nbad: int = "s"\nreveal_type(1)\n'
        for method in ("__round__(self) -> Any", "__round__(self, n: float) -> int",
                       "__round__(self, *, n: int) -> int", "__round__(self) -> None",
                       "__round__(self, *n: int) -> int", "__floor__(self, n: int) -> int",
                       "__ceil__(self) -> Any", "__round__(self, n: int, m: int) -> int"):
            with self.subTest(method=method):
                self.write("interfaces/custom.pyi", f"from typing import Any\nclass X:\n    def {method}: ...\n")
                self.check(prefix, unsupported=True)
        for second in ("self", "self, n: int = ...", "self, n: str"):
            self.write("interfaces/custom.pyi", f"""from typing import overload
class X:
    @overload
    def __round__(self) -> int: ...
    @overload
    def __round__({second}) -> float: ...
""")
            self.check(prefix, unsupported=True)
        self.write("interfaces/custom.pyi", "class X:\n    def __round__(self) -> int: ...\n")
        for expr in ("round()", "round(x, 2, 3)", "round(x, digits=1)", "round(x, u)", "round(u)",
                     "round(x, [1])", "math.ceil(x, x)", "math.trunc(x)", "math.floor(x=x)"):
            with self.subTest(expr=expr):
                self.check(prefix + "import math\ndef f(x: X, u: int | None) -> None:\n"
                           + f"    reveal_type(round(x))\n    {expr}\n", unsupported=True)

    def test_reconstruction_boundaries(self):
        prefix = 'from build import X\nbad: int = "s"\nreveal_type(1)\n'
        for result in ("str", "Any", "tuple[type[Self]]", "tuple[Self, tuple[int]]",
                       "tuple[type[Unknown], tuple[int]]", "tuple[type[Self], tuple[Unknown]]",
                       "tuple[type[Self], tuple[Unknown, ...]]", "tuple[type[Self], tuple[Any]]",
                       "tuple[type[Self], tuple[int, ..., str]]", "tuple[type[Self], tuple[int, ...] | None]",
                       "tuple[type[Self], tuple[list[int], ...]]", "tuple[type[Self], tuple[tuple[int], ...]]",
                       "tuple[type[Self], tuple[tuple[int]]]", "tuple[type[Self], str]"):
            with self.subTest(result=result):
                self.write("interfaces/build.pyi", f"""from typing import Self, Any
class X:
    def __reduce__(self) -> {result}: ...
""")
                self.check(prefix, unsupported=True)
        method = "    def __reduce__(self) -> tuple[type[Self], tuple[str]]: ...\n"
        for declaration in (method.replace("self)", "self, n: int)"),
                            method.replace("__reduce__", "__iter__"),
                            "    type: int\n" + method, "    Self: str\n" + method,
                            method + "class Y(X):\n" + method.replace("tuple[str]", "tuple[int]"),
                            method + "class Y(X):\n" + method.replace("type[Self]", "type[X]"),
                            method + "def unrelated() -> Missing: ...\n"):
            with self.subTest(declaration=declaration):
                self.write("interfaces/build.pyi", "from typing import Self\nclass X:\n" + declaration)
                self.check(prefix, unsupported=True)
        self.write("interfaces/build.pyi", "from typing import Self\nclass X:\n" + method)
        self.check(prefix + """def f(x: X, type: int) -> None:
    cls: type[X] = x.__reduce__()[0]
""", unsupported=True, oracle_code="valid-type")
        self.check(prefix + """def f(x: X) -> None:
    reveal_type(x.__reduce__())
    x.__reduce__()[0](*x.__reduce__()[1])
""", unsupported=True)

    def test_reconstruction_inherited(self):
        self.write("interfaces/base.pyi", """from typing import Self as Current
class Base:
    def __init__(self, text: str) -> None: ...
    def __reduce__(self) -> tuple[type[Current], tuple[str]]: ...
    def recipe(self) -> tuple[type[Base], tuple[int, str]]: ...
    def factory(self) -> tuple[type[Current], tuple[str]]: ...
""")
        self.write("interfaces/items.pyi", """from base import Base
class Child(Base): ...
class Other: ...
""")
        self.check("""from items import Child, Other
from base import Base
def accept(cls: type[Base], args: tuple[str]) -> None: pass
def f(x: Child, y: Base) -> None:
    reveal_type(x.__reduce__())
    reveal_type(x.factory())
    reveal_type(y.__reduce__())
    reveal_type(x.recipe())
    pair = x.__reduce__()
    reveal_type(pair[0])
    reveal_type(pair[1])
    accept(pair[0], pair[1])
    ok: tuple[type[Base], tuple[str]] = pair
    bad: tuple[type[Child], tuple[str]] = y.__reduce__()
    wrong: tuple[type[Child], tuple[int]] = pair
    other: type[Other] = pair[0]
    instance: Child = pair[0]
    x.__reduce__(1)
    accept(pair[0], x.recipe()[1])
""", """main.py:5:17: note: Revealed type is "tuple[type[items.Child], tuple[str]]"
main.py:6:17: note: Revealed type is "tuple[type[items.Child], tuple[str]]"
main.py:7:17: note: Revealed type is "tuple[type[base.Base], tuple[str]]"
main.py:8:17: note: Revealed type is "tuple[type[base.Base], tuple[int, str]]"
main.py:10:17: note: Revealed type is "type[items.Child]"
main.py:11:17: note: Revealed type is "tuple[str]"
main.py:14:43: error: Incompatible types in assignment (expression has type "tuple[type[Base], tuple[str]]", variable has type "tuple[type[Child], tuple[str]]")  [assignment]
main.py:15:45: error: Incompatible types in assignment (expression has type "tuple[type[Child], tuple[str]]", variable has type "tuple[type[Child], tuple[int]]")  [assignment]
main.py:16:26: error: Incompatible types in assignment (expression has type "type[Child]", variable has type "type[Other]")  [assignment]
main.py:17:23: error: Incompatible types in assignment (expression has type "type[Child]", variable has type "Child")  [assignment]
main.py:18:5: error: Too many arguments for "__reduce__" of "Base"  [call-arg]
main.py:19:21: error: Argument 2 to "accept" has incompatible type "tuple[int, str]"; expected "tuple[str]"  [arg-type]
""")

    def test_reconstruction_variadic_atomic(self):
        caller = 'from build import X\nbad: str = 1\nreveal_type(1)\n'
        method = "    def __reduce__(self) -> tuple[type[Self], tuple[Any, ...]]: ...\n"
        for header in ("from typing import Self\nclass X:\n",
                       "from typing import Self, Any\nclass X:\n    Any: int\n",
                       "from typing import Self, Any\nclass X:\n    tuple: int\n"):
            with self.subTest(header=header):
                self.write("interfaces/build.pyi", header + method)
                self.check(caller, unsupported=True)
        self.write("interfaces/build.pyi", "from typing import Self, Any\nclass X:\n" + method)
        self.check(caller + """def f(x: X) -> None:
    pair = x.__reduce__()
    pair[0](*pair[1])
""", unsupported=True)

    def test_reconstruction_variadic(self):
        self.write("interfaces/build.pyi", """from typing import Self, Any
class Base:
    def __init__(self, label: str) -> None: ...
    def __reduce__(self) -> tuple[type[Self], tuple[Any, ...]]: ...
    def fixed(self) -> tuple[type[Base], tuple[int, ...]]: ...
    def recipe(self) -> tuple[type[Self], tuple[Token, ...]]: ...
class Token: ...
""")
        self.write("interfaces/items.pyi", """from build import Base
class Child(Base): ...
""")
        self.check("""from build import Base, Token
from items import Child
def accept(values: tuple[str, ...]) -> None: pass
def f(x: Child, y: Base, i: int) -> None:
    reveal_type(y.__reduce__())
    pair = x.__reduce__()
    reveal_type(pair)
    reveal_type(pair[0])
    args = pair[1]
    reveal_type(args)
    reveal_type(args[i])
    reveal_type(x.__reduce__()[1][42])
    accept(args)
    ctor = pair[0]
    reveal_type(ctor(args[0]))
    ctor(1)
    x.__reduce__(1)
    wrong: type[Child] = y.__reduce__()[0]
    bad: int = args
    reveal_type(x.fixed())
    reveal_type(x.fixed()[1][-1])
    accept(x.fixed()[1])
    reveal_type(x.recipe())
    good: Token = x.recipe()[1][i]
    invalid: str = x.recipe()[1][0]
    invalid_pair: tuple[type[Child], tuple[int, ...]] = y.__reduce__()
    x.__reduce__()[0](x.fixed()[1][0])
""", """main.py:5:17: note: Revealed type is "tuple[type[build.Base], tuple[Any, ...]]"
main.py:7:17: note: Revealed type is "tuple[type[items.Child], tuple[Any, ...]]"
main.py:8:17: note: Revealed type is "type[items.Child]"
main.py:10:17: note: Revealed type is "tuple[Any, ...]"
main.py:11:17: note: Revealed type is "Any"
main.py:12:17: note: Revealed type is "Any"
main.py:15:17: note: Revealed type is "items.Child"
main.py:16:10: error: Argument 1 to "Child" has incompatible type "int"; expected "str"  [arg-type]
main.py:17:5: error: Too many arguments for "__reduce__" of "Base"  [call-arg]
main.py:18:26: error: Incompatible types in assignment (expression has type "type[Base]", variable has type "type[Child]")  [assignment]
main.py:19:16: error: Incompatible types in assignment (expression has type "tuple[Any, ...]", variable has type "int")  [assignment]
main.py:20:17: note: Revealed type is "tuple[type[build.Base], tuple[int, ...]]"
main.py:21:17: note: Revealed type is "int"
main.py:22:12: error: Argument 1 to "accept" has incompatible type "tuple[int, ...]"; expected "tuple[str, ...]"  [arg-type]
main.py:23:17: note: Revealed type is "tuple[type[items.Child], tuple[build.Token, ...]]"
main.py:25:20: error: Incompatible types in assignment (expression has type "Token", variable has type "str")  [assignment]
main.py:26:57: error: Incompatible types in assignment (expression has type "tuple[type[Base], tuple[Any, ...]]", variable has type "tuple[type[Child], tuple[int, ...]]")  [assignment]
main.py:27:23: error: Argument 1 to "Child" has incompatible type "int"; expected "str"  [arg-type]
""")

        self.check("""from build import Base
from items import Child
def f(x: Child) -> None:
    pair: tuple[type[Base], tuple[int, ...]] = x.__reduce__()
    pair = x.__reduce__()
    reveal_type(pair)
    wrong: str = pair[1][0]
    q: tuple[type[Child], tuple[int, str]] = x.__reduce__()
    q = x.__reduce__()
    reveal_type(q)
    wrong2: str = q[1][0]
    reveal_type(q[1][5])
""", """main.py:6:17: note: Revealed type is "tuple[type[items.Child], tuple[int, ...]]"
main.py:7:18: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:10:17: note: Revealed type is "tuple[type[items.Child], tuple[int, str]]"
main.py:11:19: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:12:17: error: Tuple index out of range  [misc]
main.py:12:17: note: Revealed type is "Any"
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_reconstruction_context_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        start = lines.index("    def __init__(", lines.index("class Context:"))
        stop = lines.index("    ) -> None: ...", start)
        methods = "\n".join(lines[start:stop + 2])
        alias, = (line for line in lines if line.startswith("_TrapType:"))
        self.write("interfaces/shape.pyi", f"""from collections.abc import Container
from typing import Any, Self, TypeAlias
{alias}
class DecimalException: ...
class Context:
{methods}
class Local(Context): ...
""")
        self.check("""from shape import Context, Local, DecimalException
def f(c: Context, local: Local) -> None:
    reveal_type(c.__reduce__())
    reveal_type(local.__reduce__())
    args = local.__reduce__()[1]
    factory = local.__reduce__()[0]
    reveal_type(factory(args[0], flags=[DecimalException]))
    reveal_type(args[1])
    factory(prec="x")
    factory(traps=[DecimalException()])
    invalid: Local = c.__reduce__()[0]()
    local.__reduce__(0)
""", """main.py:3:17: note: Revealed type is "tuple[type[shape.Context], tuple[Any, ...]]"
main.py:4:17: note: Revealed type is "tuple[type[shape.Local], tuple[Any, ...]]"
main.py:7:17: note: Revealed type is "shape.Local"
main.py:8:17: note: Revealed type is "Any"
main.py:9:18: error: Argument "prec" to "Local" has incompatible type "str"; expected "int | None"  [arg-type]
main.py:10:20: error: List item 0 has incompatible type "DecimalException"; expected "type[DecimalException]"  [list-item]
main.py:11:22: error: Incompatible types in assignment (expression has type "Context", variable has type "Local")  [assignment]
main.py:12:5: error: Too many arguments for "__reduce__" of "Context"  [call-arg]
""")

    def test_reconstruction_constructor(self):
        self.write("interfaces/shapes.pyi", """from typing import Self
class Shape:
    def __init__(self, label: str, size: int) -> None: ...
    def __reduce__(self) -> tuple[type[Self], tuple[str, int]]: ...
class Circle(Shape): ...
""")
        self.check("""from shapes import Circle
def f(x: Circle) -> None:
    factory = x.__reduce__()[0]
    args = x.__reduce__()[1]
    reveal_type(factory(args[0], args[1]))
    factory(1, "size")
    factory("a")
    factory("a", 1, 2)
    out: Circle = x.__reduce__()[0](x.__reduce__()[1][0], args[1])
""", """main.py:5:17: note: Revealed type is "shapes.Circle"
main.py:6:13: error: Argument 1 to "Circle" has incompatible type "int"; expected "str"  [arg-type]
main.py:6:16: error: Argument 2 to "Circle" has incompatible type "str"; expected "int"  [arg-type]
main.py:7:5: error: Missing positional argument "size" in call to "Circle"  [call-arg]
main.py:8:5: error: Too many arguments for "Circle"  [call-arg]
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_reconstruction_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        method = next(line for line in lines if line.startswith("    def __reduce__("))
        self.write("interfaces/shape.pyi", f"""from typing import Self
class Decimal:
{method}
class Price(Decimal): ...
""")
        self.check("""from shape import Price, Decimal
def f(x: Price) -> None:
    reveal_type(x.__reduce__())
    cls: type[Decimal] = x.__reduce__()[0]
    bad: tuple[int] = x.__reduce__()[1]
""", """main.py:3:17: note: Revealed type is "tuple[type[shape.Price], tuple[str]]"
main.py:5:23: error: Incompatible types in assignment (expression has type "tuple[str]", variable has type "tuple[int]")  [assignment]
""")

    def test_copy_shadowing(self):
        self.write("interfaces/api.pyi", "def custom(x: int) -> str: ...\n")
        self.check("""from api import custom as deepcopy
def copy(x: int) -> str: return "x"
a: str = copy(1)
b: str = deepcopy(1)
""")
        self.check("""from copy import copy
def f(copy: int) -> None:
    copy(1)
""", unsupported=True, oracle_code="operator")
        self.check("""import copy
def f(copy: int) -> None:
    copy.deepcopy(1)
""", unsupported=True, oracle_code="attr-defined")
        self.write("interfaces/copy.pyi", "def copy(x: int) -> str: ...\n")
        self.check("import copy\ns: str = copy.copy(1)\n")
        self.write("interfaces/copy.pyi", "def copy(x: int) -> str: ...\ndef broken() -> Missing: ...\n")
        self.check('import copy\nbad: int = "s"\ncopy.copy(1)\n', unsupported=True)

    def test_copy_boundaries(self):
        prefix = 'from api import X\nbad: int = "s"\nreveal_type(1)\n'
        for method in ("__copy__(self, arg: int) -> Self", "__copy__(self) -> Any",
                       "__deepcopy__(self) -> Self", "__deepcopy__(self, n: int) -> Self",
                       "__deepcopy__(self, n: Any) -> None", "__deepcopy__(self, n: Any = ...) -> Self",
                       "__deepcopy__(self, *, memo: Any) -> Self", "__deepcopy__(self, memo) -> Self",
                       "__deepcopy__(self, memo: dict[str, Any]) -> Self",
                       "__deepcopy__(self, memo: Any, n: Any) -> Self"):
            with self.subTest(method=method):
                self.write("interfaces/api.pyi", f"""from typing import Self, Any
class X:
    def {method}: ...
""")
                self.check(prefix, unsupported=True)
        self.write("interfaces/api.pyi", """from typing import Self
class X:
    def __copy__(self) -> Self: ...
class Child(X):
    def __copy__(self) -> X: ...
""")
        self.check(prefix, unsupported=True)
        self.write("interfaces/api.pyi", "class X: ...\n")
        for expr in ("copy.deepcopy(x, {}, [])", "copy.deepcopy(x, _nil=1)",
                     "copy.copy()", "copy.deepcopy(x, memo=m)", "copy.copy(*args)"):
            with self.subTest(expr=expr):
                self.check(prefix + "import copy\ndef f(x: X, m: int | None, args: tuple[X]) -> None:\n"
                           + f"    reveal_type(copy.copy(x))\n    {expr}\n", unsupported=True)

    def test_copy_hooks(self):
        self.write("interfaces/base.pyi", """from typing import Self as Current, Any
class Base:
    def __copy__(self) -> Current: ...
    def __deepcopy__(self, memo: dict[int, Any], /) -> Current: ...
class Fixed:
    def __copy__(self) -> Base: ...
    def __deepcopy__(self, memo: object) -> Base: ...
""")
        self.write("interfaces/items.pyi", """from base import Base, Fixed
class Child(Base): ...
class Other(Fixed): ...
""")
        self.check("""from items import Child, Other
from base import Base
from copy import copy, deepcopy
def f(x: Child, y: Other, memo: dict[int, str], bad: dict[str, str]) -> None:
    reveal_type(x.__copy__())
    reveal_type(x.__deepcopy__(memo))
    reveal_type(x.__deepcopy__({}))
    reveal_type(y.__copy__())
    reveal_type(y.__deepcopy__(memo=1))
    reveal_type(copy(y))
    reveal_type(deepcopy(y))
    out: Other = x.__copy__()
    x.__copy__(1)
    x.__deepcopy__()
    x.__deepcopy__(1)
    x.__deepcopy__(None)
    x.__deepcopy__(bad)
    x.__deepcopy__({"s": 1})
    x.__deepcopy__(memo=memo)
    x.__deepcopy__(memo, memo)
""", """main.py:5:17: note: Revealed type is "items.Child"
main.py:6:17: note: Revealed type is "items.Child"
main.py:7:17: note: Revealed type is "items.Child"
main.py:8:17: note: Revealed type is "base.Base"
main.py:9:17: note: Revealed type is "base.Base"
main.py:10:17: note: Revealed type is "items.Other"
main.py:11:17: note: Revealed type is "items.Other"
main.py:12:18: error: Incompatible types in assignment (expression has type "Child", variable has type "Other")  [assignment]
main.py:13:5: error: Too many arguments for "__copy__" of "Base"  [call-arg]
main.py:14:5: error: Too few arguments for "__deepcopy__" of "Base"  [call-arg]
main.py:15:20: error: Argument 1 to "__deepcopy__" of "Base" has incompatible type "int"; expected "dict[int, Any]"  [arg-type]
main.py:16:20: error: Argument 1 to "__deepcopy__" of "Base" has incompatible type "None"; expected "dict[int, Any]"  [arg-type]
main.py:17:20: error: Argument 1 to "__deepcopy__" of "Base" has incompatible type "dict[str, str]"; expected "dict[int, Any]"  [arg-type]
main.py:18:21: error: Dict entry 0 has incompatible type "str": "int"; expected "int": "Any"  [dict-item]
main.py:19:5: error: Unexpected keyword argument "memo" for "__deepcopy__" of "Base"  [call-arg]
main.py:19:5: note: "__deepcopy__" defined in "base"
main.py:20:5: error: Too many arguments for "__deepcopy__" of "Base"  [call-arg]
""")

    def test_copy_module(self):
        self.write("interfaces/api.pyi", "class Plain: ...\n")
        self.check("""import copy as c
from copy import copy as shallow, deepcopy as deep
from api import Plain
def f(x: Plain, memo: dict[int, str], bad: dict[str, int]) -> None:
    reveal_type(c.copy(x))
    reveal_type(c.deepcopy(x))
    reveal_type(deep(x, memo))
    reveal_type(deep(x, memo=None))
    reveal_type(c.deepcopy(x=x, memo={}))
    reveal_type(shallow(x=x))
    reveal_type(shallow(1))
    reveal_type(deep(memo))
    out: int = deep(x)
    c.deepcopy(x, bad)
    c.deepcopy(x, {"key": 1})
    deep(x, memo="s")
    reveal_type(c.deepcopy(x, 2))
    shallow(x, 1)
    deep(x, [])
    deep(x, [1])
""", """main.py:5:17: note: Revealed type is "api.Plain"
main.py:6:17: note: Revealed type is "api.Plain"
main.py:7:17: note: Revealed type is "api.Plain"
main.py:8:17: note: Revealed type is "api.Plain"
main.py:9:17: note: Revealed type is "api.Plain"
main.py:10:17: note: Revealed type is "api.Plain"
main.py:11:17: note: Revealed type is "int"
main.py:12:17: note: Revealed type is "dict[int, str]"
main.py:13:16: error: Incompatible types in assignment (expression has type "Plain", variable has type "int")  [assignment]
main.py:14:19: error: Argument 2 to "deepcopy" has incompatible type "dict[str, int]"; expected "dict[int, Any] | None"  [arg-type]
main.py:15:20: error: Dict entry 0 has incompatible type "str": "int"; expected "int": "Any"  [dict-item]
main.py:16:18: error: Argument "memo" to "deepcopy" has incompatible type "str"; expected "dict[int, Any] | None"  [arg-type]
main.py:17:17: note: Revealed type is "api.Plain"
main.py:17:31: error: Argument 2 to "deepcopy" has incompatible type "int"; expected "dict[int, Any] | None"  [arg-type]
main.py:18:5: error: Too many arguments for "copy"  [call-arg]
main.py:19:13: error: Argument 2 to "deepcopy" has incompatible type "list[Never]"; expected "dict[int, Any] | None"  [arg-type]
main.py:20:13: error: Argument 2 to "deepcopy" has incompatible type "list[int]"; expected "dict[int, Any] | None"  [arg-type]
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_copy_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        methods = [next(line for line in lines if line.startswith(f"    def {name}("))
                   for name in ("__copy__", "__deepcopy__")]
        self.write("interfaces/shape.pyi", "\n".join(["from typing import Self, Any", "class Decimal:",
                   *methods, "class Price(Decimal): ..."]))
        self.check("""from shape import Price
from copy import deepcopy
def f(x: Price) -> None:
    reveal_type(x.__copy__())
    reveal_type(x.__deepcopy__({}))
    reveal_type(x.__deepcopy__(1))
    x.__deepcopy__(memo=1)
    deepcopy(x, 1)
    x.__deepcopy__()
    bad: int = x.__deepcopy__(None)
""", """main.py:4:17: note: Revealed type is "shape.Price"
main.py:5:17: note: Revealed type is "shape.Price"
main.py:6:17: note: Revealed type is "shape.Price"
main.py:7:5: error: Unexpected keyword argument "memo" for "__deepcopy__" of "Decimal"  [call-arg]
main.py:7:5: note: "__deepcopy__" defined in "shape"
main.py:8:17: error: Argument 2 to "deepcopy" has incompatible type "int"; expected "dict[int, Any] | None"  [arg-type]
main.py:9:5: error: Too few arguments for "__deepcopy__" of "Decimal"  [call-arg]
main.py:10:16: error: Incompatible types in assignment (expression has type "Price", variable has type "int")  [assignment]
""")

    def test_format_shadowing(self):
        self.check("""def format(x: int, n: int) -> bool: return True
out: bool = format(1, 2)
""")
        self.write("interfaces/custom.pyi", "def show(x: int) -> int: ...\n")
        self.check("from custom import show as format\nn: int = format(1)\n")
        self.check("""def f(x: int, format: int) -> str:
    return f"{x:04d}"
""")
        self.check("""def f(x: int, format: int) -> str:
    return format(x)
""", unsupported=True, oracle_code="operator")
        self.check("""def f(x: int, format: int) -> str:
    return f"{format(x)}"
""", unsupported=True, oracle_code="operator")

    def test_converted_field_in_typed_package(self):
        self.write("site/vendor/py.typed", "")
        self.write("site/vendor/__init__.py", "from .impl import describe\n")
        body = '''from typing import Any
def number(x: Any) -> int:
    return x  # type: ignore[no-any-return]
def describe(text: str, pos: int) -> str:
    return f"{text[pos]!r}"
'''
        self.write("site/vendor/impl.py", body)
        source = 'import vendor\nlabel: str = vendor.describe("abc", pos=1)\n'
        self.check(source)
        self.check(source.replace("pos=1", 'pos="bad"'),
                   'main.py:2:41: error: Argument "pos" to "describe" has incompatible type "str"; expected "int"  [arg-type]\n')
        self.write("site/vendor/impl.py", body.replace("text[pos]", "text[pos+1]"))
        self.check(source + "reveal_type(label)\n", unsupported=True)

    def test_format_boundaries(self):
        prefix = 'from custom import X\nbad: int = "s"\nreveal_type(1)\n'
        for signature in ("self) -> str", "self, s: int) -> str", "self, s: str) -> int",
                          "self, s: str) -> Any", "self, s: Any) -> str", "self, s) -> str",
                          "self, *args: str) -> str", "self, *, s: str) -> str",
                          "self, s: str, ctx: int) -> str", "self, s: str, ctx: Unknown | None = None) -> str",
                          "self, s: str, ctx: int | None = None, n: int = ...) -> str"):
            with self.subTest(signature=signature):
                self.write("interfaces/custom.pyi", f"""from typing import Any
class X:
    def __format__({signature}: ...
""")
                self.check(prefix + 'def f(x: X) -> str: return f"{x}"\n', unsupported=True)
        self.write("interfaces/custom.pyi", """class X:
    def __format__(self, s: str, /) -> str: ...
""")
        self.check('from custom import X\ndef show(x: X) -> str: return f"{x!r}"\n')
        for expr in ('f"{x=!r}"', 'f"{x:unknown}"', 'f"{x:{x:{x}}}"', 'format(*args)',
                     'x.__format__(*args)', 'format(x, "s", 1, 2)'):
            with self.subTest(expr=expr):
                self.check(prefix + "def f(x: X, args: tuple[str]) -> None:\n"
                           + f"    reveal_type(format(x))\n    {expr}\n", unsupported=True)
        for typ in ("bytes", "bytes | None", "str | bytes"):
            with self.subTest(typ=typ):
                self.check('reveal_type(1)\ndef show(x: ' + typ + ') -> str: return f"{x}"\n',
                           unsupported=True, oracle_code="str-bytes-safe")

    def test_format_hooks(self):
        self.write("interfaces/base.pyi", """class Base:
    def __format__(self, spec: str, context: Context | None = None, /) -> str: ...
class Context: ...
class Named:
    def __format__(self, spec: str) -> str: ...
""")
        self.write("interfaces/items.pyi", """from base import Base
class Child(Base): ...
class Other: ...
""")
        self.check("""from items import Child, Other
from base import Context, Named
def f(x: Child, y: Other, ctx: Context, n: Named, spec: str) -> None:
    reveal_type(x.__format__(spec))
    reveal_type(x.__format__("s", None))
    reveal_type(x.__format__(".2f", ctx))
    reveal_type(n.__format__(spec="x"))
    reveal_type(format(x))
    reveal_type(format(x, spec))
    reveal_type(format(y, ".3f"))
    bad: int = x.__format__("")
    bad2: int = format(x, "s")
    x.__format__()
    x.__format__(1)
    x.__format__(spec, y)
    x.__format__(spec, ctx, ctx)
    x.__format__(spec="s")
    n.__format__(spec=1)
    format(x, 1)
    format(x, None)
    format(x, spec, ctx)
    format()
    format(value=x)
    format(x, format_spec="s")
""", """main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "str"
main.py:6:17: note: Revealed type is "str"
main.py:7:17: note: Revealed type is "str"
main.py:8:17: note: Revealed type is "str"
main.py:9:17: note: Revealed type is "str"
main.py:10:17: note: Revealed type is "str"
main.py:11:16: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:12:17: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:13:5: error: Too few arguments for "__format__" of "Base"  [call-arg]
main.py:14:18: error: Argument 1 to "__format__" of "Base" has incompatible type "int"; expected "str"  [arg-type]
main.py:15:24: error: Argument 2 to "__format__" of "Base" has incompatible type "Other"; expected "Context | None"  [arg-type]
main.py:16:5: error: Too many arguments for "__format__" of "Base"  [call-arg]
main.py:17:5: error: Unexpected keyword argument "spec" for "__format__" of "Base"  [call-arg]
main.py:17:5: note: "__format__" defined in "base"
main.py:18:23: error: Argument "spec" to "__format__" of "Named" has incompatible type "int"; expected "str"  [arg-type]
main.py:19:15: error: Argument 2 to "format" has incompatible type "int"; expected "str"  [arg-type]
main.py:20:15: error: Argument 2 to "format" has incompatible type "None"; expected "str"  [arg-type]
main.py:21:5: error: Too many arguments for "format"  [call-arg]
main.py:22:5: error: Too few arguments for "format"  [call-arg]
main.py:23:5: error: Unexpected keyword argument "value" for "format"  [call-arg]
main.py:24:5: error: Unexpected keyword argument "format_spec" for "format"  [call-arg]
""")

    def test_format_fields(self):
        self.write("interfaces/shapes.pyi", """class Label:
    def __format__(self, spec: str, /) -> str: ...
class Item(Label): ...
def make() -> Item: ...
""")
        self.check("""from shapes import Item, make
def f(x: Item, spec: str, width: int) -> None:
    reveal_type(f"{x}")
    reveal_type(f"{x:>8s} {x:.2f} {make():04d}")
    reveal_type(f"{x:>{width}.2f}")
    reveal_type(f"{format(x, spec)}")
    bad: int = f"{x:x}"
    bad2: int = f"{x:{missing}}"
    reveal_type(f"{format(x, width)}")
""", """main.py:3:17: note: Revealed type is "str"
main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "str"
main.py:6:17: note: Revealed type is "str"
main.py:7:16: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:8:17: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:8:22: error: Name "missing" is not defined  [name-defined]
main.py:9:17: note: Revealed type is "str"
main.py:9:30: error: Argument 2 to "format" has incompatible type "int"; expected "str"  [arg-type]
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_format_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        method, = (line for line in lines if line.startswith("    def __format__("))
        self.write("interfaces/shape.pyi", f"""class Decimal:
{method}
class Context: ...
class Price(Decimal): ...
""")
        self.check("""from shape import Price, Context
def f(x: Price, ctx: Context) -> None:
    reveal_type(x.__format__(".2f", ctx))
    reveal_type(format(x, ".2f"))
    reveal_type(f"{x:.2f}")
    x.__format__("f", 1)
    format(x, ".2f", ctx)
""", """main.py:3:17: note: Revealed type is "str"
main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "str"
main.py:6:23: error: Argument 2 to "__format__" of "Decimal" has incompatible type "int"; expected "Context | None"  [arg-type]
main.py:7:5: error: Too many arguments for "format"  [call-arg]
""")

    def test_mapping_atomic(self):
        prefix = 'from items import Ledger\nbad: str = 1\nreveal_type(1)\n'
        for key in ("Missing", "type[Missing]", "type[Key, Key]", "type[Any]",
                    "type[list[Key]]", "Key | str", "Any", "list[Key]", "type"):
            with self.subTest(key=key):
                self.write("interfaces/items.pyi", f"""from typing import Any
class Key: ...
class Ledger:
    entries: dict[{key}, bool]
""")
                self.check(prefix, unsupported=True)
        for target in ("type[Missing]", "type[Key] | None", "type[Alias]", "Any"):
            with self.subTest(target=target):
                self.write("interfaces/items.pyi", f"""from typing import Any, TypeAlias
class Key: ...
Alias: TypeAlias = {target}
class Ledger:
    entries: dict[Alias, bool]
""")
                self.check(prefix, unsupported=True)
        self.write("interfaces/items.pyi", """class Key: ...
class Ledger:
    entries: dict[type[Key], bool]
""")
        for statement in ("x.entries[Key] += 1", "x.entries[Key][1] = 2",
                          "x.entries = {**x.entries}", "x.entries.pop(Key)",
                          "x.entries[Key] = True; x.entries[Key] = False"):
            with self.subTest(statement=statement):
                self.check("from items import Key\n" + prefix + "def f(x: Ledger) -> None:\n"
                           + "    x.entries[Key] = 1\n    " + statement + "\n", unsupported=True)
        self.check("""from items import Key
def f(Key: int) -> None:
    data: dict[type[Key], int] = {}
""", unsupported=True, oracle_code="valid-type")

    def test_mapping_fields(self):
        self.write("interfaces/keys.pyi", """from typing import TypeAlias
Key: TypeAlias = type[Event]
class Event: ...
class Alarm(Event): ...
class Other: ...
""")
        self.write("interfaces/items.pyi", """from keys import Key, Event
class Base:
    flags: dict[Key, bool]
    ranks: dict[Event, int]
class Child(Base): ...
""")
        self.check("""from items import Child
from keys import Alarm, Event, Other
def f(x: Child, key: type[Event], bad: type[Other], event: Alarm, other: Other) -> None:
    reveal_type(x.flags)
    reveal_type(x.ranks)
    reveal_type(x.flags[Alarm])
    x.flags[Event] = True
    x.flags[Alarm] = False
    x.flags[key] = False
    x.ranks[event] = 1
    reveal_type(x.ranks[event])
    flags = x.flags
    flags[Alarm] = True
    reveal_type(flags[key])
    x.flags[Other] = 1
    x.flags[event] = True
    x.flags[bad] = False
    x.ranks[other] = "bad"
    reveal_type(x.flags["bad"])
    wrong: str = x.flags[key]
    x.flags = {Alarm: True}
    x.flags = {Other: False}
    x.flags = {Event: 1}
    x.flags = x.ranks
    x.flags = {}
    x.flags = {key: True}
""", """main.py:4:17: note: Revealed type is "dict[type[keys.Event], bool]"
main.py:5:17: note: Revealed type is "dict[keys.Event, int]"
main.py:6:17: note: Revealed type is "bool"
main.py:11:17: note: Revealed type is "int"
main.py:14:17: note: Revealed type is "bool"
main.py:15:13: error: Invalid index type "type[Other]" for "dict[type[Event], bool]"; expected type "type[Event]"  [index]
main.py:15:22: error: Incompatible types in assignment (expression has type "int", target has type "bool")  [assignment]
main.py:16:13: error: Invalid index type "Alarm" for "dict[type[Event], bool]"; expected type "type[Event]"  [index]
main.py:17:13: error: Invalid index type "type[Other]" for "dict[type[Event], bool]"; expected type "type[Event]"  [index]
main.py:18:13: error: Invalid index type "Other" for "dict[Event, int]"; expected type "Event"  [index]
main.py:18:22: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:19:17: note: Revealed type is "bool"
main.py:19:25: error: Invalid index type "str" for "dict[type[Event], bool]"; expected type "type[Event]"  [index]
main.py:20:18: error: Incompatible types in assignment (expression has type "bool", variable has type "str")  [assignment]
main.py:22:16: error: Dict entry 0 has incompatible type "type[Other]": "bool"; expected "type[Event]": "bool"  [dict-item]
main.py:23:16: error: Dict entry 0 has incompatible type "type[Event]": "int"; expected "type[Event]": "bool"  [dict-item]
main.py:24:15: error: Incompatible types in assignment (expression has type "dict[Event, int]", variable has type "dict[type[Event], bool]")  [assignment]
""")

    def test_mapping_fields_with_functional_record(self):
        self.write("interfaces/items.pyi", """class Key: ...
class Derived(Key): ...
class Base:
    ids: dict[type[Key], int]
    names: dict[Key, str]
class Child(Base): ...
""")
        self.check("""from items import Child, Derived
from typing import TypedDict
Row = TypedDict("Row", {"": int, "name": str})
def f(x: Child, key: Derived, row: Row) -> None:
    x.ids[Derived] = row[""]
    x.names[key] = row["name"]
    row[""] = x.ids[Derived]
    row["name"] = x.names[key]
    row[""] = x.names[key]
    x.ids[Derived] = row["name"]
""", """main.py:9:15: error: Value of "" has incompatible type "str"; expected "int"  [typeddict-item]
main.py:10:22: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
""")

    def test_mapping_annotations(self):
        self.write("interfaces/items.pyi", """class Note: ...
class Special(Note): ...
class Ledger:
    notes: dict[type[Note], int]
def read(data: dict[type[Note], int]) -> int: ...
""")
        self.check("""from items import Note, Special as S, Ledger, read
def f(x: Ledger, sub: dict[type[S], int], key: type[Note]) -> None:
    data: dict[type[Note], int] = x.notes
    data[S] = 3
    reveal_type(read(x.notes))
    reveal_type(data[key])
    read(sub)
    x.notes = sub
def shadow(x: Ledger, Note: int) -> None:
    x.notes[Note] = 0
""", """main.py:5:17: note: Revealed type is "int"
main.py:6:17: note: Revealed type is "int"
main.py:7:10: error: Argument 1 to "read" has incompatible type "dict[type[Special], int]"; expected "dict[type[Note], int]"  [arg-type]
main.py:8:15: error: Incompatible types in assignment (expression has type "dict[type[Special], int]", variable has type "dict[type[Note], int]")  [assignment]
main.py:10:13: error: Invalid index type "int" for "dict[type[Note], int]"; expected type "type[Note]"  [index]
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_mapping_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        alias, = (line for line in lines if line.startswith("_TrapType:"))
        fields = [line for line in lines if line.startswith(("    traps:", "    flags:"))]
        self.assertEqual(len(fields), 2)
        self.write("interfaces/shape.pyi", f"""from typing_extensions import TypeAlias
{alias}
class DecimalException: ...
class Overflow(DecimalException): ...
class Context:
{fields[0]}
{fields[1]}
""")
        self.check("""from shape import Context, DecimalException, Overflow
def f(ctx: Context, exc: DecimalException) -> None:
    reveal_type(ctx.traps)
    reveal_type(ctx.flags[Overflow])
    ctx.traps[Overflow] = True
    ctx.flags[DecimalException] = False
    ctx.flags[Overflow] = 2
    ctx.traps[exc] = True
    ctx.traps[int] = False
""", """main.py:3:17: note: Revealed type is "dict[type[shape.DecimalException], bool]"
main.py:4:17: note: Revealed type is "bool"
main.py:7:27: error: Incompatible types in assignment (expression has type "int", target has type "bool")  [assignment]
main.py:8:15: error: Invalid index type "DecimalException" for "dict[type[DecimalException], bool]"; expected type "type[DecimalException]"  [index]
main.py:9:15: error: Invalid index type "type[int]" for "dict[type[DecimalException], bool]"; expected type "type[DecimalException]"  [index]
""")

    def test_membership_atomic(self):
        prefix = 'from api import Box\nbad: int = "bad"\nreveal_type(1)\n'
        signature = "dict[K, bool] | Container[K] | None"
        header = """from collections.abc import Container
from typing import TypeAlias
K: TypeAlias = type[Item]
class Item: ...
class Other: ...
"""
        for hint in ("dict[K, bool] | Container[Missing]", "dict[K, bool] | Container[type[Other]]",
                     "dict[K, bool] | Container[Item]", "dict[K, bool] | Container",
                     "dict[K, bool] | Missing[K]", "dict[K, bool] | Container[K, K]",
                     "dict[K, bool] | Container[K] | int", "dict[K, bool] | list[K]"):
            with self.subTest(hint=hint):
                self.write("interfaces/api.pyi", header + f"""class Box:
    def __init__(self, entries: {hint}) -> None: ...
""")
                self.check(prefix, unsupported=True)
        declaration = f"""class Box:
    def __init__(self, entries: {signature} = None) -> None: ...
"""
        for changed in (header.replace("from collections.abc import Container", "class Container: ..."),
                        header.replace("type[Item]", "type[Unknown]"), header + "class type: ...\n"):
            self.write("interfaces/api.pyi", changed + declaration)
            self.check(prefix, unsupported=True)
        self.write("interfaces/api.pyi", header + declaration)
        for call in ("Box(*args)", "Box({**data})", "Box([x for x in items])", "Box(**kwargs)"):
            self.check(prefix + call + "\n", unsupported=True)
        self.check(prefix + "def f(Box: int) -> None:\n    Box(None)\n",
                   unsupported=True, oracle_code="operator")
        self.write("interfaces/collections/__init__.pyi", "")
        self.write("interfaces/collections/abc.pyi", "class Container: ...\n")
        self.check(prefix + "Box(None)\n", unsupported=True)

    def test_membership_constructor(self):
        self.write("interfaces/api.pyi", """from collections.abc import Container
from typing import TypeAlias
Key: TypeAlias = type[Event]
class Event: ...
class Alarm(Event): ...
class Other: ...
class Base:
    def __init__(self, flags: dict[Key, bool] | Container[Key] | None = None) -> None: ...
class Child(Base): ...
""")
        self.check("""from api import Event, Alarm, Other, Child
from typing import Container
def f(key: type[Event], obj: Event, bad: type[Other], data: dict[type[Event], str],
      wrong: dict[type[Other], bool], xs: list[type[Alarm]], ys: list[Event],
      view: Container[type[Event]], not_view: Container[type[Other]], blob: bytes) -> None:
    reveal_type(Child())
    Child(None)
    Child(flags=None)
    Child({Event: True})
    Child({Alarm: 1})
    Child({key: "not a bool"})
    Child([Event, Alarm, key])
    Child({Alarm, Event})
    Child((Event, Alarm))
    Child([])
    Child({})
    Child(data)
    Child(xs)
    Child(view)
    Child(wrong)
    Child(ys)
    Child(not_view)
    Child(obj)
    Child(Event)
    Child(flags=bad)
    Child(flags=1)
    Child("s")
    Child([Other, obj])
    Child({obj: False})
    Child({Other: 1})
    Child({Event, Other})
    Child((obj,))
    Child(flags={1: True})
    Child({Event: False, Other: 1})
    Child(blob)
    Child(())
    Child([Event()])
    items: list[type[Event]] = [Event, Alarm]
    Child(items)
""", """main.py:6:17: note: Revealed type is "api.Child"
main.py:20:11: error: Argument 1 to "Child" has incompatible type "dict[type[Other], bool]"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:21:11: error: Argument 1 to "Child" has incompatible type "list[Event]"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:22:11: error: Argument 1 to "Child" has incompatible type "Container[type[Other]]"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:23:11: error: Argument 1 to "Child" has incompatible type "Event"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:24:11: error: Argument 1 to "Child" has incompatible type "type[Event]"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:25:17: error: Argument "flags" to "Child" has incompatible type "type[Other]"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:26:17: error: Argument "flags" to "Child" has incompatible type "int"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:27:11: error: Argument 1 to "Child" has incompatible type "str"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:27:11: note: Following member(s) of "str" have conflicts:
main.py:27:11: note:     Expected:
main.py:27:11: note:         def __contains__(self, object, /) -> bool
main.py:27:11: note:     Got:
main.py:27:11: note:         def __contains__(self, str, /) -> bool
main.py:28:12: error: List item 0 has incompatible type "type[Other]"; expected "type[Event]"  [list-item]
main.py:28:19: error: List item 1 has incompatible type "Event"; expected "type[Event]"  [list-item]
main.py:29:12: error: Dict entry 0 has incompatible type "Event": "bool"; expected "type[Event]": "bool"  [dict-item]
main.py:30:12: error: Dict entry 0 has incompatible type "type[Other]": "int"; expected "type[Event]": "int"  [dict-item]
main.py:31:19: error: Argument 2 to <set> has incompatible type "type[Other]"; expected "type[Event]"  [arg-type]
main.py:32:11: error: Argument 1 to "Child" has incompatible type "tuple[Event]"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:33:18: error: Dict entry 0 has incompatible type "int": "bool"; expected "type[Event]": "bool"  [dict-item]
main.py:34:26: error: Dict entry 1 has incompatible type "type[Other]": "int"; expected "type[Event]": "int"  [dict-item]
main.py:35:11: error: Argument 1 to "Child" has incompatible type "bytes"; expected "dict[type[Event], bool] | Container[type[Event]] | None"  [arg-type]
main.py:35:11: note: Following member(s) of "bytes" have conflicts:
main.py:35:11: note:     Expected:
main.py:35:11: note:         def __contains__(self, object, /) -> bool
main.py:35:11: note:     Got:
main.py:35:11: note:         def __contains__(self, SupportsIndex | Buffer, /) -> bool
main.py:37:12: error: List item 0 has incompatible type "Event"; expected "type[Event]"  [list-item]
""")

    def test_membership_defaults(self):
        self.write("interfaces/api.pyi", """from typing import Container as View
class Tag: ...
class Box:
    def __init__(self, labels: dict[type[Tag], int] | View[type[Tag]], *,
                 extra: dict[type[Tag], str] | View[type[Tag]] | None = None) -> None: ...
""")
        self.check("""from api import Box, Tag
def f(x: Tag) -> None:
    Box()
    Box(None)
    Box([Tag], extra=None)
    Box(labels={Tag: 3}, extra=[x])
    Box([], extra=Tag)
def other(Tag: int) -> None:
    Box([Tag])
""", """main.py:3:5: error: Missing positional argument "labels" in call to "Box"  [call-arg]
main.py:4:9: error: Argument 1 to "Box" has incompatible type "None"; expected "dict[type[Tag], int] | Container[type[Tag]]"  [arg-type]
main.py:6:33: error: List item 0 has incompatible type "Tag"; expected "type[Tag]"  [list-item]
main.py:7:19: error: Argument "extra" to "Box" has incompatible type "type[Tag]"; expected "dict[type[Tag], str] | Container[type[Tag]] | None"  [arg-type]
main.py:9:10: error: List item 0 has incompatible type "int"; expected "type[Tag]"  [list-item]
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_membership_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        alias, = (line for line in lines if line.startswith("_TrapType:"))
        start = lines.index("    def __init__(", lines.index("class Context:"))
        stop = lines.index("    ) -> None: ...", start)
        constructor = "\n".join(lines[start:stop + 1])
        self.write("interfaces/shape.pyi", f"""from collections.abc import Container
from typing_extensions import TypeAlias
{alias}
class DecimalException: ...
class Overflow(DecimalException): ...
class Context:
{constructor}
""")
        self.check("""from shape import Context, Overflow
def f(x: Overflow) -> None:
    reveal_type(Context())
    Context(flags={Overflow: True}, traps=None)
    Context(flags=[Overflow], traps={Overflow: 1})
    Context(traps=[x])
    Context(flags=Overflow)
    Context(flags={x: False}, traps=1)
""", """main.py:3:17: note: Revealed type is "shape.Context"
main.py:6:20: error: List item 0 has incompatible type "Overflow"; expected "type[DecimalException]"  [list-item]
main.py:7:19: error: Argument "flags" to "Context" has incompatible type "type[Overflow]"; expected "dict[type[DecimalException], bool] | Container[type[DecimalException]] | None"  [arg-type]
main.py:8:20: error: Dict entry 0 has incompatible type "Overflow": "bool"; expected "type[DecimalException]": "bool"  [dict-item]
main.py:8:37: error: Argument "traps" to "Context" has incompatible type "int"; expected "dict[type[DecimalException], bool] | Container[type[DecimalException]] | None"  [arg-type]
""")

    def test_membership_invalid_defaults(self):
        self.check("""from typing import Container
class Item: pass
class Box:
    def __init__(self, x: dict[type[Item], int] | Container[type[Item]] = None,
                 y: dict[type[Item], bool] | Container[type[Item]] | None = 0) -> None: pass
""", """main.py:4:75: error: Incompatible default for parameter "x" (default has type "None", parameter has type "dict[type[Item], int] | Container[type[Item]]")  [assignment]
main.py:4:75: note: PEP 484 prohibits implicit Optional. Accordingly, mypy has changed its default to no_implicit_optional=True
main.py:4:75: note: Use https://github.com/hauntsaninja/no_implicit_optional to automatically upgrade your codebase
main.py:5:77: error: Incompatible default for parameter "y" (default has type "int", parameter has type "dict[type[Item], bool] | Container[type[Item]] | None")  [assignment]
""")

    def test_stub_unary_numeric(self):
        self.write("interfaces/quantity.pyi", """from typing import Self
class Quantity:
    def __abs__(self) -> int: ...
    def __neg__(self, /) -> Self: ...
    def __pos__(self) -> str: ...
class Amount(Quantity): ...
""")
        source = """from quantity import Amount as A
def f(x: A) -> None:
    reveal_type(abs(-x))
    reveal_type(+x)
    reveal_type(-x)
    reveal_type(x.__abs__())
"""
        notes = """main.py:3:17: note: Revealed type is "int"
main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "quantity.Amount"
main.py:6:17: note: Revealed type is "int"
"""
        self.check(source, notes)
        self.check(source + """    bad: str = abs(x)
    wrong: int = +x
    invalid: int = -x
    x.__neg__(1)
""", notes + """main.py:7:16: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:8:18: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:9:20: error: Incompatible types in assignment (expression has type "Amount", variable has type "int")  [assignment]
main.py:10:5: error: Too many arguments for "__neg__" of "Quantity"  [call-arg]
""")

    def test_unary_truth_diamond(self):
        self.write("interfaces/quantity.pyi", """from typing import Self
class Root:
    def __bool__(self) -> bool: ...
    def __abs__(self) -> object: ...
    def __neg__(self) -> Self: ...
class Left(Root): ...
class Right(Root):
    def __abs__(self) -> str: ...
class Leaf(Left, Right): ...
""")
        self.check("""from quantity import Leaf
def f(x: Leaf, sign: int = -1) -> None:
    if x:
        reveal_type(abs(-x))
    else:
        reveal_type(-x)
""", """main.py:4:21: note: Revealed type is "str"
main.py:6:21: note: Revealed type is "quantity.Leaf"
""")

    def test_unary_numeric_override(self):
        self.write("interfaces/base.pyi", """class Base:
    def __abs__(self) -> object: ...
    def __neg__(self) -> Base: ...
""")
        self.write("interfaces/derived.pyi", """from base import Base
class Child(Base):
    def __abs__(self) -> str: ...
""")
        self.check("""from derived import Child
def f(c: Child) -> str:
    reveal_type(-c)
    return abs(c)
""", 'main.py:3:17: note: Revealed type is "base.Base"\n')
        self.write("interfaces/derived.pyi", """from base import Base
class Child(Base):
    def __neg__(self) -> str: ...
""")
        self.check("from derived import Child\n", unsupported=True)

    def test_unary_numeric_builtin_and_shadowing(self):
        self.check("""def f(n: int, b: bool, x: float) -> None:
    a: int = abs(-n) * +b
    c: float = -abs(x)
    reveal_type(--1)
    reveal_type(-(2))
""", """main.py:4:17: note: Revealed type is "Literal[1]?"
main.py:5:17: note: Revealed type is "Literal[-2]?"
""")
        self.check("""def abs(n: int) -> str: return "shadow"
s: str = abs(1)
""")
        self.write("interfaces/custom.pyi", "def magnitude(n: int) -> str: ...\n")
        self.check("from custom import magnitude as abs\ns: str = abs(1)\n")
        self.check("""class Plain: pass
def f(x: Plain) -> None:
    a: int = -x
    b: int = +x
""", """main.py:3:14: error: Unsupported operand type for unary - ("Plain")  [operator]
main.py:4:14: error: Unsupported operand type for unary + ("Plain")  [operator]
""")

    def test_source_unary_signs(self):
        for method, sign, missing in (("__pos__", "+", "-"), ("__neg__", "-", "+")):
            with self.subTest(method=method):
                self.check(f"""class X:
    def {method}(self) -> int: return 1
ok: int = {sign}X()
bad: str = {sign}X()
other = {missing}X()
""", f"""main.py:4:12: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:5:9: error: Unsupported operand type for unary {missing} ("X")  [operator]
""")

    def test_unary_numeric_rejection(self):
        prefix = 'bad: int = "x"\nreveal_type(1)\n'
        for suffix in ("abs()", "abs(1, 2)", "abs(x=1)", "abs('x')",
                       "def f(abs: int) -> int: return abs(1)",
                       "def g() -> int:\n    v = abs(1)\n    abs = 1\n    return v",
                       "class X:\n    def __pos__(self, x: int) -> int: return x"):
            with self.subTest(suffix=suffix):
                self.check(prefix + suffix, unsupported=True)
        for method in ("__abs__(self)", "__neg__(self, n: int) -> int",
                       "__pos__(self) -> Missing", "__abs__(self) -> None"):
            with self.subTest(method=method):
                self.write("interfaces/custom.pyi", f"class X:\n    def {method}: ...\n")
                self.check("from custom import X\n" + prefix, unsupported=True)

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_isolated_decimal_unary(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        methods = [line for line in lines if line.startswith(("    def __abs__(", "    def __neg__(", "    def __pos__("))]
        self.assertEqual(len(methods), 3)
        self.write("interfaces/decimal_shape.pyi", "\n".join(["class Decimal:", *methods, "class Price(Decimal): ..."]))
        self.check("""from decimal_shape import Decimal, Price
def f(p: Price) -> Decimal:
    return abs(-p)
def g(p: Price) -> Price:
    return +p
""", 'main.py:5:12: error: Incompatible return value type (got "Decimal", expected "Price")  [return-value]\n')

    def test_inherited_comparison_in_loop_handler(self):
        self.write("interfaces/keys.pyi", """class Key:
    def __lt__(self, other: Key, /) -> bool: ...
""")
        source = """from keys import Key
class Child(Key): pass
def compare(k: Child, other: Key) -> bool:
    while True:
        try:
            return k.__lt__(other)
        except ValueError:
            break
    return k.__lt__(1)
"""
        self.check(source, 'main.py:9:21: error: Unsupported operand types for < ("Child" and "int")  [operator]\n')
        self.check("bad: int = 'x'\n" + source.replace("k.__lt__(other)", "k < other"), unsupported=True)

    def test_disabled_hash_boundaries(self):
        caller = 'from keys import Key\nreveal_type(1)\ndef f(x: Key) -> None:\n    x.__hash__()\n'
        header = "from typing import ClassVar\nclass Key:\n    "
        for member, code in (
            ("def __hash__(self) -> str: ...", "override"),
            ("def __hash__(self, other: int) -> int: ...", "override"),
            ("def __hash__(self) -> None: ...", "override"),
            ("__hash__: ClassVar[int]", "assignment"),
            ("__hash__: ClassVar[None] = 1", "assignment"),
            ("__hash__: ClassVar[Missing]", "name-defined"),
        ):
            with self.subTest(member=member):
                self.write("interfaces/keys.pyi", header + member + "\n")
                self.check(caller, unsupported=True, oracle_code=code)
        disabled = "__hash__: ClassVar[None]  # type: ignore[assignment]\n"
        for member in ("__hash__ = unknown", "__hash__: ClassVar[None] = ...",
                       "__other__: ClassVar[None]", disabled + "    def __hash__(self) -> int: ...",
                       disabled + "class Child(Key):\n    def __hash__(self) -> int: ...",
                       "ClassVar: int\n    " + disabled, disabled + "    field: Missing"):
            with self.subTest(member=member):
                self.write("interfaces/keys.pyi", header + member + "\n")
                self.check(caller, unsupported=True)
        self.write("interfaces/keys.pyi", header + disabled)
        for call in ("hash()", "hash(x, x)", "hash(obj=x)", "x.__hash__(*args)"):
            self.check(caller + "    " + call, unsupported=True)
        self.check(caller + "def g(hash: int, x: Key) -> int: return hash(x)\n",
                   unsupported=True, oracle_code="operator")
        self.write("interfaces/builtins.pyi", "class object: ...\n")
        self.check(caller, unsupported=True)

    def test_disabled_hash_inherited(self):
        self.write("interfaces/base.pyi", """from typing import ClassVar as Shared
class Disabled:
    __hash__: Shared[None]  # type: ignore[assignment]
""")
        self.write("interfaces/keys.pyi", """from base import Disabled
class Child(Disabled): ...
""")
        self.check("""from base import Disabled
from keys import Child
class Local(Child): pass
def f(x: Disabled, c: Child, y: Local) -> None:
    reveal_type(x.__hash__)
    reveal_type(Child.__hash__)
    reveal_type(y.__hash__)
    reveal_type(hash(c))
    reveal_type(hash(y))
    reveal_type(x.__hash__())
    c.__hash__(1)
    y.__hash__()
    Child.__hash__(c)
    wrong: int = c.__hash__
    c.__hash__ = None
    y.__hash__ = 1
    func = c.__hash__
    func()
    c.__hash__()  # type: ignore[misc]
    wrong_hash: str = hash(x)
    table: dict[Disabled, int] = {c: 1}
    reveal_type(table[x])
""", """main.py:5:17: note: Revealed type is "None"
main.py:6:17: note: Revealed type is "None"
main.py:7:17: note: Revealed type is "None"
main.py:8:17: note: Revealed type is "int"
main.py:9:17: note: Revealed type is "int"
main.py:10:17: error: "None" not callable  [misc]
main.py:10:17: note: Revealed type is "Any"
main.py:11:5: error: "None" not callable  [misc]
main.py:12:5: error: "None" not callable  [misc]
main.py:13:5: error: "None" not callable  [misc]
main.py:14:18: error: Incompatible types in assignment (expression has type "None", variable has type "int")  [assignment]
main.py:15:5: error: Cannot assign to class variable "__hash__" via instance  [misc]
main.py:16:5: error: Cannot assign to class variable "__hash__" via instance  [misc]
main.py:16:18: error: Incompatible types in assignment (expression has type "int", variable has type "None")  [assignment]
main.py:18:5: error: "None" not callable  [misc]
main.py:20:23: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:22:17: note: Revealed type is "int"
""")

    def test_disabled_hash_assignment(self):
        self.write("interfaces/keys.pyi", """from typing import ClassVar
class First:
    __hash__: ClassVar[None]
class Second:
    __hash__: ClassVar[None] = None
class Third:
    __hash__ = None
class Fourth:
    __hash__: None = None  # type: ignore[assignment]
""")
        self.check("""from keys import First, Second, Third, Fourth
def f(x: First, y: Second, a: Third, b: Fourth) -> None:
    x.__hash__()
    y.__hash__()
    reveal_type(a.__hash__)
    a.__hash__ = None
    b.__hash__ = 1
    b.__hash__()
    reveal_type(hash(a))
""", """interfaces/keys.pyi:3:5: error: Incompatible types in assignment (expression has type "None", base class "object" defined the type as "Callable[[], int]")  [assignment]
interfaces/keys.pyi:5:32: error: Incompatible types in assignment (expression has type "None", base class "object" defined the type as "Callable[[], int]")  [assignment]
interfaces/keys.pyi:7:16: error: Incompatible types in assignment (expression has type "None", base class "object" defined the type as "Callable[[], int]")  [assignment]
main.py:3:5: error: "None" not callable  [misc]
main.py:4:5: error: "None" not callable  [misc]
main.py:5:17: note: Revealed type is "None"
main.py:7:18: error: Incompatible types in assignment (expression has type "int", variable has type "None")  [assignment]
main.py:8:5: error: "None" not callable  [misc]
main.py:9:17: note: Revealed type is "int"
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_disabled_hash_decimal_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/decimal.pyi").read_text().splitlines()
        field = next(line for line in lines[lines.index("class Context:"):] if line.startswith("    __hash__:"))
        self.write("interfaces/shape.pyi", f"""from typing import ClassVar
class Context:
{field}
class Local(Context): ...
""")
        self.check("""from shape import Context, Local
def f(c: Context, obj: Local) -> None:
    reveal_type(c.__hash__)
    reveal_type(Local.__hash__)
    reveal_type(hash(c))
    c.__hash__()
    obj.__hash__()
    Local.__hash__(obj)
""", """main.py:3:17: note: Revealed type is "None"
main.py:4:17: note: Revealed type is "None"
main.py:5:17: note: Revealed type is "int"
main.py:6:5: error: "None" not callable  [misc]
main.py:7:5: error: "None" not callable  [misc]
main.py:8:5: error: "None" not callable  [misc]
""")

    def test_stub_comparisons(self):
        self.write("interfaces/keys.pyi", """class Key:
    def __hash__(self) -> int: ...
    def __eq__(self, value: object, /) -> bool: ...
    def __ne__(self, value: object, /) -> bool: ...
    def __lt__(self, value: Key, /) -> bool: ...
    def __le__(self, value: Key, /) -> bool: ...
    def __gt__(self, value: Key, /) -> bool: ...
    def __ge__(self, value: Key, /) -> bool: ...
""")
        caller = """from keys import Key
class Child(Key): pass
def check(k: Child, other: Key) -> None:
    reveal_type(k.__hash__())
"""
        self.check(caller + """    reveal_type(k.__eq__(1))
    reveal_type(k.__ne__(other))
    reveal_type(k.__lt__(other))
    reveal_type(k.__le__(other))
    reveal_type(k.__gt__(other))
    reveal_type(k.__ge__(other))
    k.__lt__(1)
    k.__gt__(None)
    k.__le__("x")
    k.__ge__(True)
    k.__eq__()
    k.__hash__(1)
""", 'main.py:4:17: note: Revealed type is "int"\n'
     + ''.join(f'main.py:{row}:17: note: Revealed type is "bool"\n' for row in range(5, 11))
     + 'main.py:11:14: error: Unsupported operand types for < ("Child" and "int")  [operator]\n'
       'main.py:12:14: error: Unsupported operand types for > ("Child" and "None")  [operator]\n'
       'main.py:13:14: error: Unsupported operand types for <= ("Child" and "str")  [operator]\n'
       'main.py:14:14: error: Unsupported operand types for >= ("Child" and "bool")  [operator]\n'
       'main.py:15:5: error: Too few arguments for "__eq__" of "Key"  [call-arg]\n'
       'main.py:16:5: error: Too many arguments for "__hash__" of "Key"  [call-arg]\n')
        for operation in ("hash(k)", "k == other", "k != other", "k < other", "k <= other",
                          "k > other", "k >= other", "assert k == other",
                          "d: dict[object, int] = {k: 1}", "k.__hash__", "Key.__hash__(k)"):
            with self.subTest(operation=operation):
                self.check(caller + "    " + operation, unsupported=True)

    def test_stub_comparison_positional_convention(self):
        self.write("interfaces/keys.pyi", """class Key:
    def __lt__(self, value: int) -> bool: ...
    def __eq__(self, value: object) -> bool: ...
""")
        self.check("""from keys import Key
def check(k: Key) -> None:
    k.__lt__()
    k.__eq__()
    k.__lt__(k, 1)
""", 'main.py:3:5: error: Too few arguments for "__lt__" of "Key"  [call-arg]\n'
     'main.py:4:5: error: Too few arguments for "__eq__" of "Key"  [call-arg]\n'
     'main.py:5:5: error: Too many arguments for "__lt__" of "Key"  [call-arg]\n'
     'main.py:5:14: error: Unsupported operand types for < ("Key" and "Key")  [operator]\n')

    def test_stub_comparison_boundaries(self):
        caller = "from keys import Key\n"
        for method in ("__hash__(self)", "__hash__(self) -> str", "__hash__(self, x: int) -> int",
                       "__eq__(self, x: Key) -> bool", "__ne__(self, x: object) -> int",
                       "__lt__(self, x) -> bool", "__le__(self, x: Unknown) -> bool",
                       "__ge__(self, *, x: int) -> bool", "__gt__(self, x: int = ...) -> bool",
                       "__missing__(self) -> int"):
            with self.subTest(method=method):
                self.write("interfaces/keys.pyi", f"class Key:\n    def {method}: ...\n")
                self.check(caller, unsupported=True)
        stub = "class Key:\n    def __lt__(self, x: Key, /) -> bool: ...\n"
        for invalid in (stub.replace("...", "pass"), stub + stub.splitlines(True)[1],
                        stub + "class Child(Key):\n    def __lt__(self, x: Child, /) -> bool: ...\n"):
            with self.subTest(invalid=invalid):
                self.write("interfaces/keys.pyi", invalid)
                self.check(caller, unsupported=True)
        self.check(stub.replace("...", "return True"), unsupported=True, oracle_clean=True)

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_datetime_dependency_boundary(self):
        import mypy
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        self.args.extend(["--dependency-root", stdlib, "--platform", "linux"])
        self.check("""from datetime import date, datetime, time
def matches(value: object) -> bool:
    if isinstance(value, date):
        if isinstance(value, datetime):
            return True
    return isinstance(value, time)
""", unsupported=True, oracle_clean=True)
        result = subprocess.run([ROOT.parent / "check", "--cli", "--explain-unsupported",
                                 *self.args, "main.py"], cwd=self.cwd, capture_output=True,
                                text=True, timeout=10)
        self.assertEqual((result.returncode, result.stdout, result.stderr),
                         (3, "", f"UNSUPPORTED\n{stdlib}/{ROOT_FAILURE}\n"))

    def test_deprecated_stub_methods(self):
        self.write("interfaces/api.pyi", """from typing_extensions import deprecated as retire, Self
class Factory:
    @retire("Use read instead")
    def old(self, key: str) -> int: ...
    @classmethod
    @retire('Use create instead',)
    def legacy(cls, code: int, /) -> Self: ...
    def read(self, key: int) -> str: ...
class Child(Factory): ...
""")
        self.check("""from api import Child
def f(c: Child) -> Child:
    return Child.legacy(c.old("key"))
""")
        self.check("""from api import Factory, Child
def f(c: Child) -> None:
    reveal_type(c.old("ok"))
    reveal_type(Child.legacy(1))
    reveal_type(c.legacy(2))
    reveal_type(c.read(1))
    bad: str = c.old("bad")
    c.old(2)
    Child.legacy("bad")
    Factory.legacy()
    c.old("a", "b")
""", """main.py:3:17: note: Revealed type is "int"
main.py:4:17: note: Revealed type is "api.Child"
main.py:5:17: note: Revealed type is "api.Child"
main.py:6:17: note: Revealed type is "str"
main.py:7:16: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:8:11: error: Argument 1 to "old" of "Factory" has incompatible type "int"; expected "str"  [arg-type]
main.py:9:18: error: Argument 1 to "legacy" of "Factory" has incompatible type "str"; expected "int"  [arg-type]
main.py:10:5: error: Too few arguments for "legacy" of "Factory"  [call-arg]
main.py:11:5: error: Too many arguments for "old" of "Factory"  [call-arg]
""")

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_deprecated_datetime_slice(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/datetime.pyi").read_text().splitlines()
        # Two decorated factories only, without their module's imports.
        self.write("interfaces/clock.pyi", "\n".join([
            "from typing_extensions import deprecated, Self", "class Stamp:",
            *lines[283:286], *lines[288:291], "class Precise(Stamp): ...",
        ]))
        self.check("""from clock import Precise
def make() -> Precise:
    return Precise.utcfromtimestamp(2)
""")
        self.check("""from clock import Stamp, Precise
def f(p: Precise) -> None:
    reveal_type(Stamp.utcfromtimestamp(1))
    reveal_type(Precise.utcfromtimestamp(2.5))
    reveal_type(Precise.utcnow())
    reveal_type(p.utcnow())
    bad: Precise = Stamp.utcnow()
    Precise.utcfromtimestamp("bad")
    Stamp.utcfromtimestamp()
    Precise.utcfromtimestamp(t=2)
    Stamp.utcnow(1)
""", """main.py:3:17: note: Revealed type is "clock.Stamp"
main.py:4:17: note: Revealed type is "clock.Precise"
main.py:5:17: note: Revealed type is "clock.Precise"
main.py:6:17: note: Revealed type is "clock.Precise"
main.py:7:20: error: Incompatible types in assignment (expression has type "Stamp", variable has type "Precise")  [assignment]
main.py:8:30: error: Argument 1 to "utcfromtimestamp" of "Stamp" has incompatible type "str"; expected "float"  [arg-type]
main.py:9:5: error: Too few arguments for "utcfromtimestamp" of "Stamp"  [call-arg]
main.py:10:5: error: Unexpected keyword argument "t" for "utcfromtimestamp" of "Stamp"  [call-arg]
main.py:10:5: note: "utcfromtimestamp" defined in "clock"
main.py:11:5: error: Too many arguments for "utcnow" of "Stamp"  [call-arg]
""")

    def test_supplied_deprecated_contract(self):
        contract = """import sys
from typing import TypeVar as _TypeVar
_T = _TypeVar("_T")
if sys.version_info >= (3, 11):
    from typing import (
        LiteralString as LiteralString,
        Self as Self,
    )
if sys.version_info >= (3, 13):
    from warnings import deprecated as deprecated
else:
    class deprecated:
        message: LiteralString
        category: type[Warning] | None
        stacklevel: int
        def __init__(self, message: LiteralString, /, *, category: type[Warning] | None = ..., stacklevel: int = 1) -> None: ...
        def __call__(self, arg: _T, /) -> _T: ...
"""
        clock_stub = """from typing_extensions import Self, deprecated
class Stamp:
    @classmethod
    @deprecated("Use timezone-aware objects to represent datetimes in UTC; e.g. by calling .fromtimestamp(datetime.timezone.utc)")
    def utcfromtimestamp(cls, t: float, /) -> Self: ...
class Precise(Stamp): ..."""
        if COMPARE:
            import mypy
            import shutil
            typeshed = Path(mypy.__file__).parent / "typeshed"
            ext = (typeshed / "stdlib/typing_extensions.pyi").read_text().splitlines()
            clock = (typeshed / "stdlib/datetime.pyi").read_text().splitlines()
            # Keep both version guards and the complete decorator class. This is
            # a closed dependency slice, not proof for the rest of typeshed.
            self.assertEqual(contract, "\n".join([
                "import sys", "from typing import TypeVar as _TypeVar", ext[203],
                ext[320], "    from typing import (", ext[322], ext[328], "    )",
                ext[470], *ext[482:484], *ext[494:500], "",
            ]))
            self.assertEqual(clock_stub, "\n".join([
                "from typing_extensions import Self, deprecated", "class Stamp:",
                *clock[283:286], "class Precise(Stamp): ...",
            ]))
        self.write("interfaces/clock.pyi", clock_stub)
        path = "site/typing_extensions.pyi"
        clean = "from clock import Precise\nresult: Precise = Precise.utcfromtimestamp(1)\n"
        caller = 'from clock import Precise\nreveal_type(Precise.utcfromtimestamp(1))\nPrecise.utcfromtimestamp("bad")\n'
        expected = """main.py:2:13: note: Revealed type is "clock.Precise"
main.py:3:26: error: Argument 1 to "utcfromtimestamp" of "Stamp" has incompatible type "str"; expected "float"  [arg-type]
"""
        self.write(path, contract.replace("sys.version_info >= (3, 13)", 'sys.platform == "win32"'))
        self.check(caller, expected, platform="linux")
        self.check(caller, unsupported=True, platform="win32")
        self.check(caller, unsupported=True)
        self.write(path, contract)
        self.check(clean)
        self.check(caller, expected)
        if COMPARE:
            overlay = self.cwd / "typeshed"
            shutil.copytree(typeshed, overlay)
            for source, stub, output in (
                (clean, contract, ""),
                (caller, contract, expected),
                (caller, contract.replace("-> _T", "-> int"), """main.py:2:13: error: "int" not callable  [operator]
main.py:2:13: note: Revealed type is "Any"
main.py:3:1: error: "int" not callable  [operator]
"""),
                (caller, contract.replace("message: LiteralString,", "message: int,"),
                 'interfaces/clock.pyi:4:17: error: Argument 1 to "deprecated" has incompatible type "str"; expected "int"  [arg-type]\n' + expected),
            ):
                (overlay / "stdlib/typing_extensions.pyi").write_text(stub)
                self.write("main.py", source)
                ref = subprocess.run([sys.executable, "-m", "mypy", *FLAGS, "--custom-typeshed-dir",
                                      overlay, "--no-incremental", "main.py"], cwd=self.cwd,
                                     env=dict(os.environ, MYPYPATH="src:interfaces"),
                                     capture_output=True, text=True, timeout=30)
                self.assertEqual((ref.returncode, ref.stdout, ref.stderr), (int(bool(output)), output, ""))
        for before, after in (
            ("-> _T", "-> int"), ("arg: _T", "arg: object"), ("arg: _T, /", "arg: _T"),
            ("message: LiteralString,", "message: int,"), ("stacklevel: int = 1", "stacklevel: int = 2"),
            ("category: type[Warning] | None\n", "category: type[Exception] | None\n"),
            (" = ..., stacklevel", ", stacklevel"), ("-> None", "-> int"),
            ('_TypeVar("_T")', '_TypeVar("_T", bound=int)'), ("_T =", "_Other ="),
            ("TypeVar as _TypeVar", "Any as _TypeVar"), ("LiteralString as LiteralString", "Any as LiteralString"),
            ("(3, 13)", "(3, 12)"), ("(3, 11)", "(3, 14)"), ("(3, 13)", "(3, limit)"),
            ("import sys", "import other as sys"), ("from warnings", "from unknown"),
            ("class deprecated:", "class deprecated(object):"), ("class deprecated:", "class altered:"),
            ("        stacklevel: int\n", ""), ("        Self as Self,\n", ""),
            ("arg: _T", "__debug__: _T"), ("_T =", "Warning = int\n_T ="),
            ("_T =", "from typing import Self as Self\n_T ="),
        ):
            with self.subTest(before=before, after=after):
                self.assertIn(before, contract)
                self.write(path, contract.replace(before, after))
                self.check(caller, unsupported=True)
        for extra in ("class Extra: ...", "deprecated: int", "# type: ignore", "    def other() -> int: ..."):
            self.write(path, contract + extra)
            self.check(caller, unsupported=True)
        self.write(path, contract.replace("_T", "_U"))
        self.check(clean)
        for shadow in ("site/typing.pyi", "src/sys.pyi", "interfaces/builtins.pyi"):
            self.write(shadow, "x: int")
            self.check(caller, unsupported=True)
            (self.cwd / shadow).unlink()

    def test_deprecated_decorator_boundaries(self):
        marker = "from typing_extensions import deprecated as old\n"
        method = '    @old("message")\n    def read(self, n: int) -> str: ...\n'
        body = "class C:\n" + method
        caller = 'from api import C\nbad: int = "wrong"\nreveal_type(1)\n'
        for stub in (
            body, body + marker, marker + marker + body,
            "from other import deprecated as old\n" + body,
            "from typing import deprecated as old\n" + body,
            marker + "old: int\n" + body,
            marker + "from other import f as old\n" + body,
            marker + "from typing_extensions import Self as old\n" + body,
            marker + "from typing_extensions import Missing\n" + body,
            marker + "class C:\n    old: int\n" + method,
            marker + "class C:\n    def old(self) -> int: ...\n" + method,
            marker + '@old("msg")\nclass C: ...\n',
            marker + '@old("msg")\ndef f(n: int) -> int: ...\n' + body,
            marker + body.replace("n: int", "n: Missing"),
            marker + body.replace("read", "__sub__"),
            marker + body.replace("-> str: ...", "-> str: pass"),
        ):
            with self.subTest(stub=stub):
                self.write("interfaces/api.pyi", stub)
                self.check(caller, unsupported=True)
        for decorator in (
            "@old", "@old()", "@old(1)", "@old(unknown)", '@old(f"{unknown}")',
            '@old("a", "b")', '@old("x", category=None)', '@old("a")()',
            '@old("a")\n    @old("b")', '@old("a")\n    @classmethod',
            '@property\n    @old("a")', '@old("a")\n    @property',
            '@classmethod\n    @classmethod', '@classmethod\n    @old(1)',
            '@classmethod\n    @old("a")\n    @old("b")',
        ):
            with self.subTest(decorator=decorator):
                self.write("interfaces/api.pyi", marker + body.replace('@old("message")', decorator))
                self.check(caller, unsupported=True)
        self.write("interfaces/api.pyi", marker + body)
        self.check('from api import C\nclass Local:\n    @unknown("reason")\n    def f(self) -> int: return 1\n', unsupported=True)
        self.write("interfaces/typing_extensions.pyi", "deprecated: int\n")
        self.check(caller, unsupported=True)

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_isolated_date_factories(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/datetime.pyi").read_text().splitlines()
        # Only the five factory declarations, not the datetime dependency graph.
        self.write("interfaces/calendar_shape.pyi", "\n".join([
            "from typing_extensions import disjoint_base, Self", *lines[53:55], *lines[59:69],
            "class Day(date): ...",
        ]))
        self.check("""from calendar_shape import Day
reveal_type(Day.today())
d: Day = Day.fromtimestamp(1.0)
d = Day.fromisoformat("2026-01-01")
d = Day.fromisocalendar(year=2026, week=1, day=4)
Day.fromordinal("bad")
""", 'main.py:2:13: note: Revealed type is "calendar_shape.Day"\n'
     'main.py:6:17: error: Argument 1 to "fromordinal" of "date" has incompatible type "str"; expected "int"  [arg-type]\n')

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_isolated_typeshed_calendar_class(self):
        import mypy
        lines = (Path(mypy.__file__).parent / "typeshed/stdlib/datetime.pyi").read_text().splitlines()
        # Only the typing import and the decorated class, not a datetime check.
        self.write("interfaces/calendar_shape.pyi", "\n".join([lines[3], *lines[43:52]]))
        self.check("""from calendar_shape import _IsoCalendarDate as Day
def consume(day: tuple[int, int, int]) -> None: pass
def show(day: Day, i: int) -> None:
    consume(day)
    reveal_type(day)
    reveal_type(day[i])
    reveal_type(day.week)
    reveal_type(day.weekday)
    reveal_type(len(day))
    day.year = 7
    wrong: tuple[str, int, int] = day
    for part in day:
        reveal_type(part)
class Child(Day): pass
""", 'main.py:5:17: note: Revealed type is "tuple[int, int, int, fallback=calendar_shape._IsoCalendarDate]"\n'
     'main.py:6:17: note: Revealed type is "int"\n'
     'main.py:7:17: note: Revealed type is "int"\n'
     'main.py:8:17: note: Revealed type is "int"\n'
     'main.py:9:17: note: Revealed type is "int"\n'
     'main.py:10:5: error: Property "year" defined in "_IsoCalendarDate" is read-only  [misc]\n'
     'main.py:11:35: error: Incompatible types in assignment (expression has type "_IsoCalendarDate", variable has type "tuple[str, int, int]")  [assignment]\n'
     'main.py:13:21: note: Revealed type is "int"\n'
     'main.py:14:1: error: Cannot inherit from final class "_IsoCalendarDate"  [misc]\n')

    def test_type_only_reexports(self):
        self.write("interfaces/pairs.pyi", """from typing import type_check_only as static, final
@static
@final
class Pair(tuple[str, int]): ...
@static
class Label:
    text: str
def pair() -> Pair: ...
""")
        self.write("interfaces/api.pyi", "from pairs import pair as pair, Pair as Pair, Label as Label\n")
        self.check("""from api import pair, Pair as Slot, Label
class Child(Label): pass
def inspect(label: Child, raw: tuple[str, int]) -> None:
    value: Slot = pair()
    reveal_type(label.text)
    reveal_type(value[0])
    reveal_type(value[-1])
    reveal_type(value[2])
    bad: Slot = raw
class Derived(Slot): pass
def forward(x: list | tuple) -> tuple | list: return x
def use(value: Slot) -> None:
    forward(value)
    reveal_type(value)
    again: Slot = forward(value)
""", 'main.py:5:17: note: Revealed type is "str"\n'
     'main.py:6:17: note: Revealed type is "str"\n'
     'main.py:7:17: note: Revealed type is "int"\n'
     'main.py:8:17: error: Tuple index out of range  [misc]\n'
     'main.py:8:17: note: Revealed type is "Any"\n'
     'main.py:9:17: error: Incompatible types in assignment (expression has type "tuple[str, int]", variable has type "Pair")  [assignment]\n'
     'main.py:10:1: error: Cannot inherit from final class "Pair"  [misc]\n'
     'main.py:14:17: note: Revealed type is "tuple[str, int, fallback=pairs.Pair]"\n'
     'main.py:15:19: error: Incompatible types in assignment (expression has type "tuple[Any, ...] | list[Any]", variable has type "Pair")  [assignment]\n')

    def test_type_only_declines_atomically(self):
        self.write("interfaces/other.pyi", "static: int\ntuple: int\n")
        self.write("interfaces/static/__init__.pyi", "")
        self.write("interfaces/static/helper.pyi", "")
        caller = "bad: str = 1\nimport shapes"
        imports = "from typing import final, type_check_only as static\n"
        body = "@final\n@static\nclass Pair(tuple[str, int]): ...\n"
        for source in (
            "from typing import final\nfrom other import static\n" + body,
            imports + "static: int\n" + body, imports + "class static: ...\n" + body,
            imports + "import static.helper\n" + body, imports + "from other import tuple\n" + body,
            imports + "tuple: int\n" + body, imports + "class tuple: ...\n" + body,
            imports + "@static\n", imports + "@static\ndef fn() -> int: ...",
            imports + "@static\n" + body, imports + "@final\n" + body,
            imports + body.replace("@static", "@static()"),
            imports + body.replace("str", "Missing"), imports + body.replace("int", "..."),
            imports + body.replace("...", "\n    illegal: Missing"),
            imports + body + "value: static",
        ):
            with self.subTest(source=source):
                self.write("interfaces/shapes.pyi", source)
                self.check(caller, unsupported=True)
        self.write("interfaces/shapes.pyi", imports + body)
        self.write("interfaces/typing.pyi", "type_check_only: int\nfinal: int")
        self.check(caller, unsupported=True)

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_typeshed_abstract_interface(self):
        import mypy
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        lines = (stdlib / "datetime.pyi").read_text().splitlines()
        self.assertEqual(lines[15], "    @abstractmethod")
        # The unmodified tzinfo block with nominal stand-ins for its two references.
        self.write("interfaces/zone.pyi", "\n".join([lines[1], *lines[14:22],
                   "class datetime: ...", "class timedelta: ..."]))
        self.check("""from zone import tzinfo, datetime, timedelta
def name(z: tzinfo, dt: datetime) -> str | None:
    return z.tzname(dt)
""")
        self.check("""from zone import tzinfo, datetime, timedelta
tzinfo()
def test(z: tzinfo, dt: datetime) -> None:
    reveal_type(z.tzname(None))
    reveal_type(z.utcoffset(dt))
    reveal_type(z.fromutc(dt))
    z.dst(0)
""", 'main.py:2:1: error: Cannot instantiate abstract class "tzinfo" with abstract attributes "dst", "tzname" and "utcoffset"  [abstract]\n'
     'main.py:4:17: note: Revealed type is "str | None"\n'
     'main.py:5:17: note: Revealed type is "zone.timedelta | None"\n'
     'main.py:6:17: note: Revealed type is "zone.datetime"\n'
     'main.py:7:11: error: Argument 1 to "dst" of "tzinfo" has incompatible type "int"; expected "datetime | None"  [arg-type]\n')

    def test_versioned_stub_members_in_generator_and_loop(self):
        self.write("interfaces/values.pyi", """import sys
from typing import ClassVar, final
if sys.version_info >= (3, 12):
    @final
    class Limits:
        count: ClassVar[int]
        @property
        def label(self) -> str: ...
""")
        caller = """from typing import Generator, Mapping
from values import Limits
def chunks(x: Limits, opts: Mapping[str, int]) -> Generator[str, None, None]:
    yield x.label * x.count
def consume(x: Limits) -> None:
    for item in chunks(x, {"width": 1}):
        bad: int = item
        x.count = 3
"""
        self.check(caller,
                   'main.py:7:20: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
                   'main.py:8:9: error: Cannot assign to class variable "count" via instance  [misc]\n')
        self.check(caller + "        unknown()\n", unsupported=True)

    def test_final_stub_and_property(self):
        self.write("interfaces/records.pyi", """from typing import final
@final
class Seal:
    @property
    def value(self) -> str: ...
""")
        self.write("src/api.py", "from records import Seal as S\n")
        self.check('from api import S\ns = S()\nok: str = s.value')
        self.check("""from api import S
class Bad(S): pass
s = S()
s.value = 42
reveal_type(s.value)
bad: int = s.value
""", 'main.py:2:1: error: Cannot inherit from final class "Seal"  [misc]\n'
     'main.py:4:1: error: Property "value" defined in "Seal" is read-only  [misc]\n'
     'main.py:4:11: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n'
     'main.py:5:13: note: Revealed type is "str"\n'
     'main.py:6:12: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n')

    def test_metadata_properties(self):
        self.write("interfaces/records.pyi", """class Record:
    @property
    def __closure__(self, /) -> int: ...
    @property
    def __name__(self) -> str: ...
""")
        caller = "from records import Record\nclass Child(Record): pass\nx = Child()\n"
        self.check(caller + "n: int = x.__closure__\ns: str = x.__name__")
        self.check(caller + "s: str = x.__closure__\nx.__name__ = 'new'",
                   'main.py:4:10: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n'
                   'main.py:5:1: error: Property "__name__" defined in "Record" is read-only  [misc]\n')
        self.check(caller + "x.__closure__()", unsupported=True, oracle_code="operator")
        self.check(caller + "bad: str = 1\nx.__closure__()", unsupported=True)
        self.check(caller + "v = Child.__name__", unsupported=True, oracle_clean=True)
        self.write("interfaces/builtins.pyi", "property: int\n")
        self.check("bad: str = 1\n" + caller + "n: int = x.__closure__", unsupported=True)

    def test_unsupported_special_properties(self):
        for name in ("__init__", "__new__", "__call__", "__len__", "__iter__", "__getitem__",
                     "__enter__", "__exit__", "__eq__", "__hash__", "__lt__", "__getattr__",
                     "__dict__", "__class__", "__module__", "__doc__", "__private", "__unknown__"):
            with self.subTest(name=name):
                self.write("interfaces/records.pyi",
                           f"class Record:\n    @property\n    def {name}(self) -> int: ...\n")
                self.check("bad: str = 1\nimport records", unsupported=True)

    def test_source_property_body_and_consumers(self):
        self.write("src/model.py", """class Box:
    def __init__(self, seed: int) -> None:
        self.seed = seed
    @property
    def size(self) -> int:
        reveal_type(self.seed)
        return "bad"
    @property
    def copy(this, /) -> int: return this.size
""")
        self.write("src/api.py", "from model import Box as Box\n")
        self.check("""from api import Box as Base
class Child(Base): pass
item = Child(1)
reveal_type(item.copy)
bad: str = item.size
item.size = "bad"
""", """src/model.py:6:21: note: Revealed type is "int"
src/model.py:7:16: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:4:13: note: Revealed type is "int"
main.py:5:12: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:6:1: error: Property "size" defined in "Box" is read-only  [misc]
main.py:6:13: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
""")
        self.check("""class A:
    @property
    def empty(self) -> int: ...
    @property
    def __name__(self) -> str: return "abc"
a = A()
reveal_type(a.__name__)
""", """main.py:3:5: error: Missing return statement  [empty-body]
main.py:7:13: note: Revealed type is "str"
""")

    def test_source_property_preserves_declaring_module(self):
        self.write("src/model.py", """class Token: pass
class Box:
    @property
    def token(self) -> Token: return Token()
""")
        self.check("""from model import Box, Token as Original
class Token: pass
box = Box()
ok: Original = box.token
bad: Token = box.token
""", 'main.py:5:14: error: Incompatible types in assignment (expression has type "model.Token", variable has type "main.Token")  [assignment]\n')

    def test_source_property_boundaries(self):
        getter = "    @property\n    def size(self) -> int: return 1\n"
        source = "class Box:\n" + getter
        self.check(source + "box = Box()\nbox.size()\n", unsupported=True, oracle_code="operator")
        self.check(source + "p = Box.size\n", unsupported=True, oracle_clean=True)
        self.check(source + "    @size.setter\n    def size(self, value: int) -> None: pass\n",
                   unsupported=True, oracle_clean=True)
        self.check(source + "    @size.deleter\n    def size(self) -> None: pass\n",
                   unsupported=True, oracle_clean=True)
        self.check(source.replace("self", "self, x: int"), unsupported=True, oracle_code="misc")
        self.check('bad: str = 1\n' + source.replace("return 1", "return int(1)"),
                   unsupported=True, oracle_code="assignment")
        for text in (
            "property = 1\n" + source, "class Box:\n    property: int\n" + getter,
            source + getter, source.replace("size", "__iter__"),
            source.replace("@property", "@property()"),
            source.replace("@property", "@property\n    @staticmethod"),
            source.replace(" -> int", ""), source + "class Child(Box):\n" + getter,
            source.replace("return 1", "return int(1)"),
        ):
            with self.subTest(text=text):
                self.write("src/model.py", text)
                self.check("bad: str = 1\nimport model\n", unsupported=True)
        self.write("src/model.py", source)
        self.write("interfaces/builtins.pyi", "property: int\n")
        self.check("bad: str = 1\nimport model\n", unsupported=True)

    def test_inherited_property_interface_edit(self):
        caller = """from readings import Sample
class Child(Sample): pass
def count(x: Child) -> int:
    return x.size
"""
        for typ in ("int", "str", "int"):
            self.write("interfaces/readings.pyi", f"""import sys
class Sample:
    if sys.version_info >= (3, 12):
        @property
        def size(self, /) -> {typ}: ...
""")
            self.check(caller, "" if typ == "int" else
                       'main.py:4:12: error: Incompatible return value type (got "str", expected "int")  [return-value]\n')

    def test_class_variables_across_interfaces(self):
        self.write("interfaces/limits.pyi", """from typing import (ClassVar as Shared, Literal, overload,)
class Config:
    limit: Shared[int]
""")
        self.write("interfaces/api.pyi", "from limits import Config as Config")
        self.check("""from api import Config as C
class Child(C): pass
reveal_type(C.limit)
def f(v: Child) -> str:
    v.limit = "hi"
    return v.limit
""", 'main.py:3:13: note: Revealed type is "int"\n'
     'main.py:5:5: error: Cannot assign to class variable "limit" via instance  [misc]\n'
     'main.py:5:15: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
     'main.py:6:12: error: Incompatible return value type (got "int", expected "str")  [return-value]\n')
        caller = "from palette import Theme\ndef color() -> str:\n    return Theme.default"
        for typ in ("str", "int", "str"):
            self.write("interfaces/palette.pyi", f"""from typing import ClassVar
class Theme:
    default: ClassVar[{typ}]
""")
            self.check(caller, 'main.py:3:12: error: Incompatible return value type (got "int", expected "str")  [return-value]\n'
                       if typ == "int" else "")

    def test_literal_dependency_values(self):
        # Reduced interface, not a replacement for the real decimal lookup above.
        self.write("interfaces/api.pyi", '''from typing import Literal as L
class Row:
    exponent: int | L["n", "N", "F"]
mode: L["n"]
def read(key: L["n", "N", "F"], *, sign: L[-1, 1]) -> L[False]: ...
def code(value: int | L["a", "b"]) -> L[1, 2]: ...
''')
        caller = '''from api import Row, read, mode, code
import typing as t
from typing import Literal
x: Literal["n"] = mode
ok: bool = read("N", sign=-1)
p: int = code(2)
v: t.Literal[False] = read(mode, sign=1)
q: Literal[-1, 1] = 1
'''
        self.check(caller + '''row = Row()
reveal_type(row.exponent)
reveal_type(v)
''', '''main.py:10:13: note: Revealed type is "int | Literal['n'] | Literal['N'] | Literal['F']"
main.py:11:13: note: Revealed type is "Literal[False]"
''')
        self.check(caller + '''s: str = "n"
read(s, sign=True)
read("f", sign=0)
code("z")
bad: Literal[0] = False
wrong: Literal["N"] = mode
def ret() -> Literal[True]:
    return False
''', '''main.py:10:6: error: Argument 1 to "read" has incompatible type "str"; expected "Literal['n', 'N', 'F']"  [arg-type]
main.py:10:14: error: Argument "sign" to "read" has incompatible type "Literal[True]"; expected "Literal[-1, 1]"  [arg-type]
main.py:11:6: error: Argument 1 to "read" has incompatible type "Literal['f']"; expected "Literal['n', 'N', 'F']"  [arg-type]
main.py:11:16: error: Argument "sign" to "read" has incompatible type "Literal[0]"; expected "Literal[-1, 1]"  [arg-type]
main.py:12:6: error: Argument 1 to "code" has incompatible type "Literal['z']"; expected "Literal['a', 'b'] | int"  [arg-type]
main.py:13:19: error: Incompatible types in assignment (expression has type "Literal[False]", variable has type "Literal[0]")  [assignment]
main.py:14:23: error: Incompatible types in assignment (expression has type "Literal['n']", variable has type "Literal['N']")  [assignment]
main.py:16:12: error: Incompatible return value type (got "Literal[False]", expected "Literal[True]")  [return-value]
''')

    def test_literal_and_repeated_tuple_arguments(self):
        self.write("interfaces/api.pyi", """from typing import Literal
class Row:
    digits: tuple[int, ...]
    exponent: int | Literal["n", "N", "F"]
def encode(digits: tuple[int, ...], exponent: int | Literal["n", "N", "F"]) -> Literal["ok"]: ...
""")
        self.check("""from api import Row, encode
def check(row: Row) -> None:
    encode(row.digits, row.exponent)
    reveal_type(encode((1, 2), "F"))
    encode((1, "x"), "f")
""", """main.py:4:17: note: Revealed type is "Literal['ok']"
main.py:5:12: error: Argument 1 to "encode" has incompatible type "tuple[int, str]"; expected "tuple[int, ...]"  [arg-type]
main.py:5:22: error: Argument 2 to "encode" has incompatible type "Literal['f']"; expected "Literal['n', 'N', 'F'] | int"  [arg-type]
""")

    def test_literal_source_and_reexport(self):
        self.write("src/choices.py", '''from typing import Literal
def choose(x: Literal["yes", "no"] = "yes") -> Literal["yes", "no"]:
    return x
''')
        self.write("src/api.py", "from choices import choose as choose\n")
        self.check(r'''from typing import Literal
from api import choose
answer: Literal["yes", "no", None] = choose()
answer = None
both: Literal[True, False] = True
flag: bool = both
both = flag
text: Literal["a | b:%7C"] = 'a | b:%7C'
quoted: Literal["a\nb"] = 'a\nb'
zero: Literal[0] = -0
reveal_type(text)
''', '''main.py:11:13: note: Revealed type is "Literal['a | b:%7C']"
''')
        self.check('''from typing import Literal
from api import choose
answer: Literal["yes"] = choose()
answer = "no"
''', '''main.py:3:26: error: Incompatible types in assignment (expression has type "Literal['yes', 'no']", variable has type "Literal['yes']")  [assignment]
main.py:4:10: error: Incompatible types in assignment (expression has type "Literal['no']", variable has type "Literal['yes']")  [assignment]
''')

    def test_literal_rejections_are_atomic(self):
        prefix = "from typing import Literal\nbad: str = 1\n"
        for value in ("1.5", "1 + 2", "int", "()"):
            with self.subTest(value=value):
                self.check(prefix + f"x: Literal[{value}]\n", unsupported=True, oracle_code="valid-type")
        self.check("from typing import Literal\nx: Literal[b'x'] = b'x'", unsupported=True, oracle_clean=True)
        self.check("bad: str = 1\nx: Literal[1] = 1", unsupported=True, oracle_code="name-defined")
        self.check(prefix + "Literal = int\nx: Literal[1]", unsupported=True)
        self.write("interfaces/typing.pyi", "class Literal: ...")
        self.check(prefix + "x: Literal[1] = 1", unsupported=True)
        self.check("import typing as t\nx: t.Literal[1] = 1", unsupported=True)

    def test_stub_typing_binding_failures_are_atomic(self):
        prefix = "from typing import ClassVar, TypeVar, overload, Literal\n"
        field = "class Row:\n    count: ClassVar[int]\n"
        self.write("interfaces/other.pyi", "ClassVar: int")
        self.write("interfaces/ClassVar/__init__.pyi", "")
        self.write("interfaces/ClassVar/helpers.pyi", "")
        caller = "bad: str = 1\nfrom data import Row"
        for source in (
            field, prefix + "from typing import Missing\n" + field,
            prefix + "class ClassVar: ...\n" + field,
            prefix + "ClassVar: int\n" + field,
            prefix + "from other import ClassVar\n" + field,
            prefix + "import ClassVar.helpers\n" + field,
            prefix + "class Row:\n    ClassVar: str\n    count: ClassVar[int]",
            prefix + field.replace("int", "Unknown"),
            prefix + field.replace("int", "Literal"),
            prefix + field.replace("int", "int, str"),
            prefix + field + "def unused(x: ClassVar[str]) -> None: ...",
            prefix + field + "def unused() -> Literal[1.5]: ...",
            prefix + field + "def unused() -> TypeVar: ...",
            prefix + field + '@overload\ndef unused() -> str: ...',
            prefix + field + 'T = TypeVar("T")',
        ):
            with self.subTest(source=source):
                self.write("interfaces/data.pyi", source)
                self.check(caller, unsupported=True)
        self.write("interfaces/data.pyi", prefix + field)
        self.check("from data import Row, ClassVar",
                   'main.py:1:1: error: Module "data" does not explicitly export attribute "ClassVar"  [attr-defined]\n')
        self.check("from data import Row\nRow.count = 1", unsupported=True, oracle_clean=True)
        for path in ("src/typing.py", "interfaces/typing.pyi", "site/typing/__init__.pyi"):
            self.write(path, "class ClassVar: ...")
            self.check(caller, unsupported=True)
            (self.cwd / path).unlink()

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_typeshed_typing_import_probes(self):
        import mypy
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        for module in ("decimal", "datetime", "collections/__init__", "types"):
            lines = (stdlib / f"{module}.pyi").read_text().splitlines()
            imports = next(line for line in lines if line.startswith("from typing import "))
            with self.subTest(module=module):
                self.write("interfaces/probe.pyi", imports + "\nclass Counter:\n    size: ClassVar[int]")
                self.check("from probe import Counter\nx: str = Counter.size",
                           'main.py:2:10: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n')

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_invalid_typing_declarations(self):
        # Ask mypy about the stub itself; it may silence dependency errors.
        for declaration, code in (
            ("class Data:\n    @property\n    def __dict__(self) -> int: ...", "override"),
            ("class Data:\n    @property\n    def __closure__(self) -> Missing: ...", "name-defined"),
            ("from typing import NotThere", "attr-defined"),
            ("from typing import Any as Any\ndef unused(x: Missing) -> Any: ...", "name-defined"),
            ("from typing import Any as Any\nclass Any: ...", "no-redef"),
            ("from typing import final, type_check_only\n@final\n@type_check_only\n"
             "class Pair(tuple[int, Missing]): ...", "name-defined"),
            ("from typing import type_check_only as static\nstatic: int\n"
             "@static\nclass Hidden: ...", "no-redef"),
            ("class Data:\n    x: ClassVar[Missing]", "name-defined"),
            ("def invalid(v: ClassVar[int]) -> None: ...", "misc"),
        ):
            with self.subTest(declaration=declaration):
                self.write("interfaces/data.pyi", "from typing import ClassVar\n" + declaration)
                self.check("bad: str = 1\nimport data", unsupported=True)
                ref = subprocess.run([sys.executable, "-m", "mypy", *FLAGS,
                                      "--no-incremental", "interfaces/data.pyi"],
                                     cwd=self.cwd, capture_output=True, text=True, timeout=30)
                self.assertEqual((ref.returncode, ref.stderr), (1, ""))
                self.assertIn(f"[{code}]", ref.stdout)

    def test_unmodeled_decorators_are_atomic(self):
        getter = "    @property\n    def size(self) -> int: ...\n"
        stub = "class Sample:\n" + getter
        sealed = "from typing import final\n@final\nclass Sample: ...\n"
        self.write("interfaces/other.pyi", "property: int\nfinal: int\n")
        for package in ("property", "final"):
            self.write(f"interfaces/{package}/__init__.pyi", "")
            self.write(f"interfaces/{package}/helpers.pyi", "")
        caller = "bad: str = 1\nimport readings"
        for source in (
            "property: int\n" + stub, "class property: ...\n" + stub,
            "from other import property\n" + stub,
            "import property.helpers\n" + stub, "import final.helpers\n" + sealed,
            "class Sample:\n    property: int\n" + getter,
            stub + getter, stub + "    @property\n",
            stub.replace("self", "self, x: int"), stub.replace("int", "Missing"),
            stub.replace("@property", "@unknown"), stub.replace("@property", "@property()"),
            stub.replace("@property", "@property\n    @abstractmethod"),
            stub + "    @size.setter\n    def size(self, v: int) -> None: ...",
            stub + "    @overload\n    def f(self) -> int: ...",
            "from other import final\n@final\nclass Sample: ...",
            "final: int\n" + sealed, "from other import final\n" + sealed,
            sealed.replace("@final", "@final\n@type_check_only"),
            sealed.replace("class Sample: ...", "def f() -> int: ..."),
        ):
            with self.subTest(source=source):
                self.write("interfaces/readings.pyi", source)
                self.check(caller, unsupported=True)
        for module, source in (("typing", sealed), ("builtins", stub)):
            self.write(f"interfaces/{module}.pyi", "class Replacement: ...")
            self.write("interfaces/readings.pyi", source)
            self.check(caller, unsupported=True)

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_typeshed_getter_probes(self):
        import mypy
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        for module, owner, member, typ in (("datetime", "date", "year", "int"),
                                           ("_bz2", "BZ2Decompressor", "eof", "bool"),
                                           ("types", "MethodType", "__self__", "object")):
            lines = (stdlib / f"{module}.pyi").read_text().splitlines()
            start = lines.index(f"class {owner}:")
            end = lines.index(f"    def {member}(self) -> {typ}: ...", start)
            self.assertEqual(lines[end - 1], "    @property")
            self.write("interfaces/probe.pyi", "\n".join([lines[start], *lines[end - 1:end + 1]]))
            self.check(f"from probe import {owner}\nx = {owner}()\ny: str = x.{member}",
                       f'main.py:3:10: error: Incompatible types in assignment (expression has type "{typ}", variable has type "str")  [assignment]\n')

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2")
    def test_typeshed(self):
        import mypy
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        # Isolate the actual guards from the rest of each unsupported interface.
        def first_guard(module):
            blocks = (stdlib / f"{module}.pyi").read_text().split("\n\n")
            return next(block for block in blocks if block.startswith("if sys.version_info"))

        # The 3.14-only import must not require _decimal on 3.12.
        self.write("interfaces/probe.pyi", f"import sys\n{first_guard('decimal')}\nvalue: int\n")
        self.check("from probe import value\nreveal_type(value)",
                   'main.py:2:13: note: Revealed type is "int"\n')
        # The 3.11+ __all__ makes an otherwise private stub import public.
        self.write("interfaces/constants.pyi", "UTC: str\n")
        self.write("interfaces/probe.pyi", "import sys\nfrom constants import UTC\n" + first_guard("datetime"))
        self.check("from probe import UTC\nreveal_type(UTC)",
                   'main.py:2:13: note: Revealed type is "str"\n')
        self.args.extend(["--dependency-root", stdlib, "--platform", "linux"])
        self.write("src/api.py", """from ensurepip import version
from this import d

def installed() -> str:
    return version()
def entries() -> dict[str, str]:
    return d
""")
        self.check("from api import installed, entries\nreveal_type(entries())\nx: int = installed()",
                   'main.py:2:13: note: Revealed type is "dict[str, str]"\n'
                   'main.py:3:10: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n')
        for source in ("from collections.abc import Mapping", "from types import MappingProxyType",
                       "from datetime import date, datetime, time", "from decimal import Decimal",
                       "from datetime import time, timezone", "from datetime import date\ndate()",
                       "from decimal import Decimal\nDecimal()", "from datetime import nonexistent"):
            with self.subTest(source=source):
                error = {"from datetime import nonexistent": "attr-defined",
                         "from datetime import date\ndate()": "call-arg"}.get(source)
                self.check(source, unsupported=True, oracle_code=error, oracle_clean=not error)


if __name__ == "__main__":
    unittest.main()
