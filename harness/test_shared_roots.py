"""A reduced, self-contained Python 3.12 library, not a full typeshed run."""
from importlib.metadata import version
import os
import re
from pathlib import Path
import subprocess
import tempfile
from textwrap import indent
import unittest

from common import ENV, FLAGS, MYPY, ROOT


LIBRARY = {
    "typing.pyi": """from abc import ABCMeta
Type = 0
Any = object()
TypeVar = 0
Generic = 0
Protocol = 0
Tuple = 0
Union = 0
Optional = 0
overload = 0
Final = 0
Key = TypeVar("Key")
Value = TypeVar("Value", covariant=True)
Other = TypeVar("Other")
class Iterable(Protocol[Value]):
    def __iter__(self) -> Iterator[Value]: ...
class Iterator(Iterable[Value], Protocol):
    def __next__(self) -> Value: ...
class Sequence(Iterable[Value]):
    def __getitem__(self, n: Any) -> Value: ...
class Mapping(Iterable[Key], Generic[Key, Value], metaclass=ABCMeta):
    def keys(self) -> Iterable[Key]: ...
    def __getitem__(self, key: Key) -> Value: ...
    @overload
    def get(self, key: Key, /) -> Optional[Value]: ...
    @overload
    def get(self, key: Key, default: Value, /) -> Value: ...  # type: ignore[misc]
    @overload
    def get(self, key: Key, default: Other, /) -> Union[Value, Other]: ...
    def values(self) -> Iterable[Value]: ...
    def __len__(self) -> int: ...
    def __contains__(self, arg: object) -> int: ...
""",
    "abc.pyi": """from typing import Type, Any, TypeVar
Cls = TypeVar("Cls", bound=Type[Any])
class ABCMeta(type):
    def register(cls, tp: Cls) -> Cls: ...
class ABC(metaclass=ABCMeta): ...
""",
    "builtins.pyi": """from typing import TypeVar, Generic, Iterable, Iterator, Mapping, Tuple, overload, Optional, Union, Sequence
from _typeshed import SupportsKeysAndGetItem
K = TypeVar("K")
V = TypeVar("V")
D = TypeVar("D")
class object:
    def __init__(self) -> None: ...
    def __eq__(self, other: object) -> bool: ...
class type: ...
class function: ...
class ellipsis: ...
class int:
    def __add__(self, x: Union[int, complex]) -> int: ...
    def __radd__(self, x: int) -> int: ...
    def __sub__(self, x: Union[int, complex]) -> int: ...
class bool(int): ...
class float: ...
class complex: ...
class bytes: ...
class str: ...
class tuple(Generic[V]):
    def __ge__(self, other: object) -> bool: ...
    def __gt__(self, other: object) -> bool: ...
    def __lt__(self, other: object) -> bool: ...
    def __le__(self, other: object) -> bool: ...
class list(Sequence[V]):
    def __getitem__(self, x: int) -> V: ...
    def __iter__(self) -> Iterator[V]: ...
    def __mul__(self, x: int) -> list[V]: ...
    def __contains__(self, item: object) -> bool: ...
    def append(self, item: V) -> None: ...
class dict(Mapping[K, V]):
    @overload
    def __init__(self, **kwargs: V) -> None: ...
    @overload
    def __init__(self, arg: Iterable[Tuple[K, V]], **kwargs: V) -> None: ...
    def __getitem__(self, key: K) -> V: ...
    def __setitem__(self, k: K, v: V) -> None: ...
    def __iter__(self) -> Iterator[K]: ...
    def __contains__(self, item: object) -> int: ...
    def update(self, a: SupportsKeysAndGetItem[K, V]) -> None: ...
    @overload
    def get(self, key: K, default: None = None, /) -> Optional[V]: ...
    @overload
    def get(self, key: K, default: V, /) -> V: ...
    @overload
    def get(self, key: K, default: D, /) -> Union[V, D]: ...
    def __len__(self) -> int: ...
""",
    "_typeshed.pyi": """from typing import Protocol, TypeVar, Iterable
K = TypeVar("K")
V = TypeVar("V", covariant=True)
class SupportsKeysAndGetItem(Protocol[K, V]):
    def keys(self) -> Iterable[K]: ...
    def __getitem__(self, __key: K) -> V: ...
""",
    "sys.pyi": """version_info: tuple[int, int]
""",
    "collections/__init__.pyi": "",
    "collections/abc.pyi": """import sys
if sys.version_info >= (3, 13):
    from future import Mapping as Mapping
else:
    from typing import Mapping as Mapping, Sequence as Sequence
""",
}

GUARDED_FORMS = """import sys
if sys.version_info >= (3, 10):
    from typing import (
        Concatenate as Concatenate,
        TypeGuard as TypeGuard,
        Literal as Literal,
    )
else:
    from typing import Absent as Absent
"""

FALLBACK = """import abc
from _collections_abc import dict_items, dict_keys, dict_values
from _typeshed import AnnotationForm
from collections.abc import Mapping
from typing import Any, ClassVar, Self, Never, overload, type_check_only, TypeVar as _TypeVar, TypedDict as TypedDict
_T = _TypeVar("_T")
@type_check_only
class _TypedDict(Mapping[str, object], metaclass=abc.ABCMeta):
    __required_keys__: ClassVar[frozenset[str]]
    __optional_keys__: ClassVar[frozenset[str]]
    __total__: ClassVar[bool]
    __orig_bases__: ClassVar[tuple[Any, ...]]
    __readonly_keys__: ClassVar[frozenset[str]]
    __mutable_keys__: ClassVar[frozenset[str]]
    __closed__: ClassVar[bool | None]
    __extra_items__: ClassVar[AnnotationForm]
    def copy(self) -> Self: ...
    def setdefault(self, k: Never, default: object) -> object: ...
    def pop(self, k: Never, default: _T = ...) -> object: ...
    def update(self, m: Self, /) -> None: ...
    def items(self) -> dict_items[str, object]: ...
    def keys(self) -> dict_keys[str, object]: ...
    def values(self) -> dict_values[str, object]: ...
    def __delitem__(self, k: Never) -> None: ...
    @overload
    def __or__(self, value: Self, /) -> Self: ...
    @overload
    def __or__(self, value: dict[str, Any], /) -> dict[str, object]: ...
    @overload
    def __ror__(self, value: Self, /) -> Self: ...
    @overload
    def __ror__(self, value: dict[str, Any], /) -> dict[str, object]: ...
    def __ior__(self, value: Self, /) -> Self: ...  # type: ignore[misc]
"""

CLIENTS = {
    "left.pyi": """import sys
from right import Right
from collections.abc import Mapping
if sys.version_info >= (3, 12):
    class Left:
        peer: Right
        data: Mapping[str, int]
    def fetch(n: int) -> Left: ...
else:
    def fetch(n: str) -> str: ...
""",
    "right.pyi": """from left import Left
from typing import Mapping
from abc import ABC
class Right(ABC):
    peer: Left
    data: Mapping[str, int]
def read() -> Right: ...
""",
    "main.py": """from left import fetch
from typing import Mapping
a = fetch(1)
b = a.peer
data = b.data
x: Mapping[str, int] = data
pair: tuple[int, str] = (1, "a")
""",
    "other.py": """from right import read
from typing import Final
from collections.abc import Mapping
count: Final[int] = 1
b = read()
a = b.peer
data = a.data
y: Mapping[str, int] = data
""",
}


class SharedRoots(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.write("empty.ini", "[mypy]\n")
        self.lib = Path("reduced/stdlib")
        for name, src in LIBRARY.items():
            self.write(self.lib / name, src)
        for name, src in CLIENTS.items():
            self.write(name, src)
        # Additional empty bootstrap modules required by the mypy driver.
        for name in ("types", "typing_extensions", "mypy_extensions", "_collections_abc"):
            self.write(self.lib / f"{name}.pyi", "")
        versions = "".join(f"{p.stem}: 3.0-\n" for p in sorted((self.cwd / self.lib).iterdir()))
        self.write(self.lib / "VERSIONS", versions)

    def write(self, path, text):
        dest = self.cwd / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)

    def run_tool(self, *args):
        proc = subprocess.run(args, env=ENV, cwd=self.cwd, text=True, capture_output=True, timeout=15)
        return proc.returncode, proc.stdout, proc.stderr

    def test_implicit_builtins_failure_is_atomic(self):
        self.write("main.py", "def f(x: int, y: str) -> None: pass\nf(1, y='x')\n")
        self.write("other.py", "pass\n")
        self.check()
        self.write(self.lib / "builtins.pyi", LIBRARY["builtins.pyi"] + "broken =\n")
        self.check(None)
        if os.getenv("VERIFY_MYPY") == "1":
            code, out, _ = self.run_tool(MYPY, *FLAGS, "--custom-typeshed-dir", "reduced",
                                         "--no-incremental", "--cache-dir=/dev/null", "main.py")
            self.assertEqual(code, 2)
            self.assertIn("builtins.pyi:", out)
            self.assertIn("Invalid syntax", out)

    def check(self, expected="", *, reverse=False, extra=(), platform=None):
        clients = ["main.py", "other.py"]
        if reverse:
            clients.reverse()
        if expected is None:
            self.write("earlier.py", 'bad: int = "wrong"\nreveal_type(bad)\n')
            clients.insert(0, "earlier.py")
        target = ["--platform", platform] if platform is not None else []
        native = self.run_tool(ROOT.parent / "check", "--cli", "--dependency-root", self.lib,
                               *extra, *target, *clients)
        if expected is None:
            self.assertEqual(native, (3, "", "UNSUPPORTED\n"))
            return
        status = int(": error:" in expected)
        self.assertEqual(native, (status, expected, "SUPPORTED\n"))
        if os.getenv("VERIFY_MYPY") == "1":
            self.assertEqual(version("mypy"), "1.20.2")
            oracle = self.run_tool(MYPY, *FLAGS, *target, "--custom-typeshed-dir", "reduced",
                                   "--no-silence-site-packages", "--no-incremental",
                                   "--cache-dir=/dev/null", *clients)
            self.assertEqual(oracle, (status, expected, ""))

    def test_private_typevar_defaults(self):
        self.annotation_library()
        path = self.cwd / self.lib / "builtins.pyi"
        original = path.read_text()

        def declaration(options):
            return original.replace('K = TypeVar', f'_Item = TypeVar("_Item", {options})\nK = TypeVar')

        valid = declaration("default=int")
        for target in ("linux", "win32"):
            for options in ("default=int", "bound=str, default=str",
                            "int, bytes, covariant=True, default=bytes",
                            "contravariant=True, default=bool"):
                with self.subTest(target=target, options=options):
                    path.write_text(declaration(options))
                    self.check(platform=target)
            for options in ("default=Missing", "default=_Item", "default=1", "default=list[int]",
                            "default=int, default=str", "str, default=str", "int, str, default=bytes",
                            "int, str, bound=int, default=int", "bound=bytes, default=int",
                            "covariant=True, contravariant=True, default=str"):
                with self.subTest(target=target, options=options):
                    path.write_text(declaration(options))
                    self.check(None, platform=target)
            for source in (
                valid.replace("class int:", "class int(str):"),
                valid.replace("import TypeVar,", "import Any as TypeVar,"),
                valid.replace('"_Item"', '"_Other"'),
                valid + 'from typing import Any as int\n',
                valid + '_Item = TypeVar("_Item")\n',
                valid + "broken: Missing\n",
                valid.replace("tuple(Generic[V])", "tuple(Generic[_Item])"),
                valid.replace("default: D", "default: _Item").replace("Union[V, D]", "Union[V, _Item]"),
            ):
                path.write_text(source)
                self.check(None, platform=target, reverse=True)
            path.write_text(valid)
            self.check(platform=target, reverse=True)

    def test_typevar_default_needs_unshadowed_builtin(self):
        self.annotation_library()
        for module in ("abc", "_typeshed/__init__", "os"):
            path = self.cwd / self.lib / (module + ".pyi")
            original = path.read_text()
            valid = original + '_Choice = TypeVar("_Choice", default=int)\n'
            with self.subTest(module=module):
                path.write_text(valid + "from typing import Any as int\n")
                self.check(None, platform="linux")
                path.write_text(valid)
                self.check(platform="linux")
            path.write_text(original)

    def test_private_slot_declarations(self):
        path = self.lib / "typing.pyi"
        base = LIBRARY["typing.pyi"]
        layout = 'class _Cell:\n    __slots__ = ("__weakref__",)\n'
        for target in ("linux", "win32"):
            for valid in (layout, layout.replace('("__weakref__",)', '("_first", "_last",)')):
                self.write(path, valid + base)
                self.check(platform=target)
            for value in ('("_x", "_x")', '("_bad-name",)',
                          '("__dict__",)', '("_field")', '(missing,)', '(42,)',
                          '["_field"]', '("_x",) + fields', '("_x",)  # type: ignore'):
                with self.subTest(target=target, value=value):
                    self.write(path, layout.replace('("__weakref__",)', value) + base)
                    self.check(None, platform=target)
                    if value == '(missing,)' and os.getenv("VERIFY_MYPY") == "1":
                        oracle = self.run_tool(MYPY, *FLAGS, "--platform", target,
                                               "--custom-typeshed-dir", "reduced",
                                               "--no-silence-site-packages", "--no-incremental",
                                               "--cache-dir=/dev/null", "main.py", "other.py")
                        self.assertEqual(oracle, (1, f'{path}:2:18: error: Name "missing" '
                                                  'is not defined  [name-defined]\n', ""))
            for broken in (layout * 2, layout + "    extra: Missing\n", "@final\n" + layout,
                           layout.replace("_Cell", "Public"), layout.replace("_Cell", "_Cell(object)"),
                           layout + '__all__ = ["_Cell"]\n', layout + 'class _Child(_Cell): ...\n'):
                with self.subTest(target=target, broken=broken):
                    self.write(path, broken + base)
                    self.check(None, platform=target)
            self.write(path, layout + base)
            for use in ("", "x: _Cell", "_Cell()", "class Child(_Cell): pass", "reveal_type(_Cell.__slots__)"):
                with self.subTest(target=target, use=use):
                    self.write("main.py", "from typing import _Cell\n" + use + "\n")
                    self.check(None, platform=target)
            self.write("main.py", CLIENTS["main.py"])
            self.write(self.lib / "abc.pyi", layout + LIBRARY["abc.pyi"])
            self.check(None, platform=target)
            self.write(self.lib / "abc.pyi", LIBRARY["abc.pyi"])
            self.check(platform=target, reverse=True)

    def test_class_declared_any(self):
        path = self.lib / "typing.pyi"
        provider = LIBRARY["typing.pyi"].replace("Any = object()", "class Any: ...")
        relay = "from typing import Any as Any\n"
        self.write("relay.pyi", relay)
        self.write("ordinary.pyi", "class Any: ...\n")
        use = "x: Any = 1\nreveal_type(x)\ny: str = x\n"
        note = 'main.py:3:13: note: Revealed type is "Any"\n'
        for target in ("linux", "win32"):
            for source in (LIBRARY["typing.pyi"], provider):
                self.write(path, source)
                for module in ("typing", "relay"):
                    prefix = f"from {module} import Any\n"
                    self.write("main.py", prefix + use)
                    self.check(note, platform=target)
                    for body in ("Any()", "class Child(Any): pass", "reveal_type(Any)",
                                 "class Any: pass", "def f(Any: int) -> None:\n    x: Any"):
                        with self.subTest(target=target, module=module, body=body):
                            self.write("main.py", prefix + body + "\n")
                            self.check(None, platform=target)
            self.write("main.py", "from ordinary import Any\n" + use)
            self.check(None, platform=target)
            self.write("main.py", "from relay import Any\n" + use)
            self.write("relay.pyi", "from typing import Any\n")
            self.check('main.py:1:1: error: Module "relay" does not explicitly export attribute '
                       '"Any"  [attr-defined]\n' + note, platform=target)
            for broken in ("from ordinary import Any as Any\n",
                           relay + "def unused(x: Missing) -> Any: ...\n"):
                self.write("relay.pyi", broken)
                self.check(None, platform=target)
            self.write("relay.pyi", relay)
            self.write(self.lib / "leaf.pyi", "class Any: ...\n")
            versions = self.cwd / self.lib / "VERSIONS"
            if target == "linux":
                versions.write_text(versions.read_text() + "leaf: 3.0-\n")
            for marker in ("from leaf import Any as Any", "@unknown\nclass Any: ...",
                           "class Any: ...\nfrom leaf import Any as Any", "", "class Any(object): ...", "class Any:\n    attr: int",
                           "class Any: ...\nAny = object()", "Any = 0"):
                with self.subTest(target=target, marker=marker):
                    self.write(path, provider.replace("class Any: ...", marker))
                    self.check(None, platform=target)
            self.write(path, provider)
            abc = self.lib / "abc.pyi"
            (self.cwd / abc).unlink()
            self.check(None, platform=target)
            self.write(abc, LIBRARY["abc.pyi"].replace("Type[Any]", "int"))
            self.check(None, platform=target)
            self.write(abc, LIBRARY["abc.pyi"])
            self.check(note, platform=target, reverse=True)

    def test_private_declarations_do_not_enable_supplied_calls(self):
        path = self.lib / "typing.pyi"
        provider = LIBRARY["typing.pyi"].replace("TypeVar = 0", """class _Layout:
    __slots__ = ("__weakref__",)
def final(f: _T) -> _T: ...
@final
class _Seal: ...
TypeVar = 0
_T = TypeVar("_T")""")
        for target in ("linux", "win32"):
            self.write(path, provider)
            self.write("main.py", "count: int = 1\ncount()\n")
            self.check(None, platform=target)
            self.write("main.py", "count: int = 1\n")
            self.check(platform=target)
            for invalid in (provider.replace("__weakref__", "__dict__"),
                            provider.replace("-> _T", "-> Any")):
                self.write(path, invalid)
                self.check(None, platform=target)

    def test_supplied_final_identity(self):
        path = self.lib / "typing.pyi"
        signature = "def final(f: _T) -> _T: ..."
        variable = '_T = TypeVar("_T")'
        application = "@final\nclass _Seal: ..."
        provider = LIBRARY["typing.pyi"].replace(
            "TypeVar = 0", f"{signature}\n{application}\nTypeVar = 0\n{variable}")
        self.write(self.lib / "leaf.pyi", "class final: ...\nclass TypeVar: ...\nclass _T: ...\n")
        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "leaf: 3.0-\n")
        for target in ("linux", "win32"):
            self.write("main.py", CLIENTS["main.py"])
            for src in (provider, provider.replace(application + "\n", ""),
                        provider.replace("_T", "_Slot").replace("f:", "value:")):
                self.write(path, src)
                self.check(platform=target)
            self.write(path, provider)
            self.write("main.py", 'x: int = "bad"\n')
            self.check('main.py:1:10: error: Incompatible types in assignment '
                       '(expression has type "str", variable has type "int")  [assignment]\n', platform=target)
            self.write("main.py", "x: int = 1\n")
            self.check(platform=target)
            for old, new in (
                (signature, "from leaf import final as final"),
                (signature, "from leaf import TypeVar as final"),
                (signature, signature + "\nfrom leaf import final as final"),
                (signature, ""), ("-> _T", "-> Any"), ("f: _T", "f: Other"),
                ("f: _T", "f: _T, /"), ("f: _T", "f: _T = ..."),
                (signature, signature + "  # type: ignore[misc]"),
                (variable, ""), (variable, "from leaf import _T as _T"),
                (variable, '_T = TypeVar("_Other")'),
                (variable, '_T = TypeVar("_T", covariant=True)'),
                (variable, '_T = TypeVar("_T", bound=int)'),
                ("TypeVar = 0", "from leaf import TypeVar as TypeVar"),
                ("@final", "@final()"), ("@final", "@final\n@final"),
                ("@final", "@unknown"), ("class _Seal: ...", "def unused() -> int: ..."),
                ("class _Seal: ...", "class _Seal(object): ..."),
                ("class _Seal: ...\nTypeVar = 0", "class TypeVar: ..."),
                (signature + "\n" + application, application + "\n" + signature),
            ):
                with self.subTest(target=target, change=(old, new)):
                    self.write(path, provider.replace(old, new, 1))
                    self.check(None, platform=target)
            # The reduced builtin guard still needs the exact factory marker.
            self.write(path, provider.replace("class _Seal: ...\nTypeVar = 0",
                                              "class TypeVar:\n    @property\n    def __name__(self) -> str: ..."))
            self.check(None, platform=target)
            # The decorator passes; the unproved class itself must still fail.
            self.write(path, provider.replace("class _Seal: ...", "class _Seal:\n    x: Missing"))
            self.check(None, platform=target)
            self.assertEqual(self.run_tool(ROOT.parent / "check", "--cli", "--dependency-root", self.lib,
                                           "--platform", target, "--explain-unsupported", "other.py"),
                             (3, "", f"UNSUPPORTED\n{path}:6:1: unsupported typing declaration\n"))
            self.write(path, provider)
            self.check(platform=target, reverse=True)
            for client in ("from typing import final\n@final\nclass A: pass",
                           "from typing import _Seal\nx = _Seal()",
                           "from typing import _Seal\nclass Bad(_Seal): pass"):
                self.write("main.py", client + "\n")
                self.check(None, platform=target)
            if os.getenv("VERIFY_MYPY") == "1":
                # Oracle only: accepting the provider does not enable client inheritance.
                self.write("main.py", "from typing import _Seal\nclass Bad(_Seal): pass\n")
                for source, expected in (
                    (provider, 'main.py:2:1: error: Cannot inherit from final class "_Seal"  [misc]\n'),
                    (provider.replace("@final\n", ""), ""),
                ):
                    self.write(path, source)
                    self.assertEqual(self.run_tool(
                        MYPY, *FLAGS, "--platform", target, "--custom-typeshed-dir", "reduced",
                        "--no-silence-site-packages", "--no-incremental", "--cache-dir=/dev/null",
                        "main.py", "other.py"), (int(bool(expected)), expected, ""))

    def typevar_library(self):
        base = LIBRARY["builtins.pyi"] + """from typing import Callable, Any
class property:
    def __init__(self, fget: Callable[..., Any]) -> None: ...
"""
        body = """@final
class TypeVar:
    @property
    def __name__(self) -> str: ...
    @property
    def __bound__(self) -> Any | None: ...
    @property
    def __constraints__(self) -> tuple[Any, ...]: ...
    @property
    def __covariant__(self) -> bool: ...
    @property
    def __contravariant__(self) -> bool: ...
    if sys.version_info >= (3, 12):
        @property
        def __infer_variance__(self) -> bool: ...
    if sys.version_info >= (3, 13):
        def __new__(cls) -> Missing: ...
    elif sys.version_info >= (3, 12):
        def __new__(
            cls,
            name: str,
            *constraints: Any,
            bound: Any | None = None,
            covariant: bool = False,
            contravariant: bool = False,
            infer_variance: bool = False,
        ) -> Self: ...
    else:
        def __init__(self) -> None: ...
    if sys.version_info >= (3, 10):
        def __or__(self, right: Any, /) -> _SpecialForm: ...
        def __ror__(self, left: Any, /) -> _SpecialForm: ...
    if sys.version_info >= (3, 11):
        def __typing_subst__(self, arg: Any, /) -> Any: ..."""
        provider = self.special_library().replace("TypeVar = 0\n", "").replace(
            "@final\nclass _SpecialForm", body + "\n@final\nclass _SpecialForm")
        return base, body, provider

    def test_supplied_typevar_factory(self):
        path = self.lib / "typing.pyi"
        builtins = self.lib / "builtins.pyi"
        base, body, provider = self.typevar_library()
        for target in ("linux", "win32"):
            self.write(builtins, base)
            self.write("main.py", CLIENTS["main.py"])
            self.write(path, provider)
            self.check(platform=target)
            self.write("main.py", 'from left import fetch\nx: int = "bad"\n')
            self.check('main.py:2:10: error: Incompatible types in assignment '
                       '(expression has type "str", variable has type "int")  [assignment]\n', platform=target)
            self.write("main.py", CLIENTS["main.py"])
            for old, new in (
                ("@final\nclass TypeVar", "class TypeVar"),
                ("@property", "@other"), ("@property", "@property\n    @property"),
                ("__name__(self)", "__name__(self, extra: int)"),
                ("__bound__(self) -> Any | None", "__bound__(self) -> Any"),
                ("tuple[Any, ...]", "tuple[Any]"), ("__covariant__", "__contravariant__"),
                ("__infer_variance__", "__default__"), ("__new__(\n", "__init__(\n"),
                ("name: str", "name: int"), ("*constraints", "constraints"),
                ("bound: Any | None = None", "bound: Any | None = ..."),
                ("covariant: bool = False", "covariant: bool = True"),
                ("contravariant: bool", "contravariant: int"),
                ("infer_variance: bool = False,", "default: Any = ...,"),
                ("-> Self: ...", "-> Any: ..."), ("-> Self: ...", "-> Self: ...  # type: ignore"),
                ("__or__(self, right: Any, /)", "__or__(self, right: Any)"),
                ("left: Any", "left: int"), ("arg: Any, /) -> Any", "arg: Any, /) -> str"),
                ("(3, 13)", "(3, 12)"), ("elif sys", "elif other"),
                ("elif sys.version_info >= (3, 12)", "elif sys.version_info >= (3, 14)"),
                ("Self: _SpecialForm", "Self = 0"), ("Callable: _SpecialForm", "Callable = 0"),
                ("Any = object()", "Any = 0"), ("import sys", "import sys as target"),
                ("def final(value: _T) -> _T", "def final(value: _T) -> Any"),
                (body, body + "\n    extra: Missing"), (body, body + "\nTypeVar = 0"),
                (body, body + '\nproperty = TypeVar("property")'),
            ):
                with self.subTest(target=target, mutation=(old, new)):
                    self.assertIn(old, provider)
                    self.write(path, provider.replace(old, new, 1))
                    self.check(None, platform=target)
            self.write(path, provider)
            for broken in (LIBRARY["builtins.pyi"], base.replace("fget: Callable[..., Any]", "fget: Any"),
                           base + '_X = TypeVar("_X", default=int)\n'):
                self.write(builtins, broken)
                self.check(None, platform=target)
            self.write(builtins, base)
            self.write("main.py", 'from typing import TypeVar\nx = TypeVar("x")\n')
            self.check(None, platform=target)
            self.write("main.py", CLIENTS["main.py"])
            self.check(platform=target, reverse=True)

    def test_supplied_typevartuple(self):
        path = self.lib / "typing.pyi"
        base, factory, source = self.typevar_library()
        self.write(self.lib / "builtins.pyi", base)
        body = """if sys.version_info >= (3, 11):
    @final
    class TypeVarTuple:
        @property
        def __name__(self) -> str: ...
        if sys.version_info >= (3, 13):
            def __new__(cls, name: str, *, default: Any = ...) -> Self: ...
        elif sys.version_info >= (3, 12):
            def __new__(cls, name: str) -> Self: ...
        else:
            def __init__(self, name: str) -> None: ...
        def __iter__(self) -> Any: ...
        def __typing_subst__(self, arg: Never, /) -> Never: ...
        def __typing_prepare_subst__(self, alias: Any, args: Any, /) -> tuple[Any, ...]: ...
"""
        provider = source + body
        for target in ("linux", "win32"):
            self.write("main.py", CLIENTS["main.py"])
            self.write(path, provider)
            self.check(platform=target)
            for old, new in (
                ("@final", "@other"), ("@property", "@other"),
                ("__name__(self)", "__name__(self, n: int)"),
                ("(3, 13)", "(3, 12)"), ("elif sys", "elif other"),
                ("name: str) -> Self", "name: str) -> Any"),
                ("name: str) -> Self", "name: int) -> Self"),
                ("def __iter__(self) -> Any: ...", ""),
                ("__iter__(self) -> Any: ...", "__iter__(self) -> Any: ...  # type: ignore"),
                ("arg: Never", "arg: Any"), ("/) -> Never", "/) -> Any"),
                ("args: Any, /", "args: Any"), ("tuple[Any, ...]", "tuple[Any]"),
                ("__typing_prepare_subst__", "__typing_subst__"),
                (body, "@final\nclass TypeVarTuple: ...\n"),
                (body, body + 'property = TypeVar("property")\n'),
                (body, body + 'TypeVarTuple = TypeVar("TypeVarTuple")\n'),
                (body, body + "        extra: Missing\n"),
            ):
                with self.subTest(target=target, mutation=new):
                    self.assertIn(old, body)
                    self.write(path, source + body.replace(old, new, 1))
                    self.check(None, platform=target)
            for old, new in ((factory, "TypeVar = 0"), ("Never: _SpecialForm", "Never = 0"),
                             ("Self: _SpecialForm", "Self = 0"), ("Any = object()", "Any = 0"),
                             ("def final(value: _T) -> _T", "def final(value: _T) -> Any")):
                self.assertIn(old, source)
                self.write(path, source.replace(old, new, 1) + body)
                self.check(None, platform=target)
            self.write(path, provider)
            self.write("main.py", 'from typing import TypeVarTuple\nTs = TypeVarTuple("Ts")\n')
            self.check(None, platform=target)
            self.write("main.py", CLIENTS["main.py"])
            self.check(platform=target, reverse=True)

    def paramspec_library(self):
        base, factory, source = self.typevar_library()
        projection = """@final
class ParamSpecArgs:
    @property
    def __origin__(self) -> ParamSpec: ...
    if sys.version_info >= (3, 12):
        def __new__(cls, origin: ParamSpec) -> Self: ...
    else:
        def __init__(self, origin: Missing) -> None: ...
    def __eq__(self, other: object, /) -> bool: ...
    __hash__: ClassVar[None]  # type: ignore[assignment]
"""
        kwargs = projection.replace("ParamSpecArgs", "ParamSpecKwargs")
        params = """@final
class ParamSpec:
    @property
    def __name__(self) -> str: ...
    @property
    def __bound__(self) -> Any | None: ...
    @property
    def __covariant__(self) -> bool: ...
    @property
    def __contravariant__(self) -> bool: ...
    @property
    def __infer_variance__(self) -> bool: ...
    if sys.version_info >= (3, 13):
        def __new__(cls) -> Missing: ...
    elif sys.version_info >= (3, 12):
        def __new__(cls, name: str, *, bound: Any | None = None, contravariant: bool = False,
                    covariant: bool = False, infer_variance: bool = False,) -> Self: ...
    @property
    def args(self) -> ParamSpecArgs: ...
    @property
    def kwargs(self) -> ParamSpecKwargs: ...
    def __typing_subst__(self, arg: Any, /) -> Any: ...
    def __typing_prepare_subst__(self, alias: Any, args: Any, /) -> tuple[Any, ...]: ...
    def __or__(self, right: Any, /) -> _SpecialForm: ...
    def __ror__(self, left: Any, /) -> _SpecialForm: ...
"""
        body = projection + kwargs + params
        return base, source, body, projection, kwargs, params, factory

    def test_supplied_paramspec_family(self):
        base, source, body, projection, kwargs, params, factory = self.paramspec_library()
        self.write(self.lib / "builtins.pyi", base)
        path = self.lib / "typing.pyi"
        for target in ("linux", "win32"):
            self.write("main.py", CLIENTS["main.py"])
            self.write(path, source + body)
            self.check(platform=target)
            for old, new in (
                (projection, ""), (kwargs, ""), (params, "ParamSpec = 0\n"),
                (kwargs, projection), (params, params + params),
                ("@final", "@other"), ("@property", "@other"),
                ("-> ParamSpec:", "-> ParamSpecArgs:"),
                (kwargs, kwargs.replace("origin: ParamSpec", "origin: ParamSpecKwargs")),
                ("origin: ParamSpec", "origin: Any"), ("other: object, /", "other: object"),
                ("__hash__:", "other:"), ("ClassVar[None]", "ClassVar[object]"),
                ("ClassVar[None]", "ClassVar[None] = None"),
                ("ignore[assignment]", "ignore"), ("ignore[assignment]", "ignore[misc]"),
                ("ignore[assignment]", "ignore[assignment, misc]"),
                ("# type: ignore[assignment]", ""), ("-> bool: ...", "-> bool: ...  # type: ignore[assignment]"),
                ("-> ParamSpecArgs:", "-> ParamSpecKwargs:"), ("kwargs(self)", "args(self)"),
                ("*, bound", "bound"), ("infer_variance: bool = False", "infer_variance: bool = True"),
                ("arg: Any, /", "arg: Any"), ("tuple[Any, ...]", "tuple[Any]"),
                ("__ror__", "__or__"), ("elif sys", "elif fake"),
                (body, body + 'object = TypeVar("object")\n'),
                (body, body + 'ParamSpecArgs = TypeVar("ParamSpecArgs")\n'),
            ):
                with self.subTest(platform=target, mutation=new):
                    self.assertIn(old, body)
                    self.write(path, source + body.replace(old, new, 1))
                    self.check(None, platform=target)
            for old, new in ((factory, "TypeVar = 0"), ("ClassVar: _SpecialForm", "ClassVar = 0"),
                             ("Self: _SpecialForm", "Self = 0"), ("Any = object()", "Any = 0")):
                self.assertIn(old, source)
                self.write(path, source.replace(old, new, 1) + body)
                self.check(None, platform=target)
            self.write(path, source + params + kwargs + projection)
            self.check(platform=target, reverse=True)
            for client in ('from typing import ParamSpec\nP = ParamSpec("P")\n',
                           'from typing import ParamSpecArgs\nreveal_type(ParamSpecArgs)\n',
                           'from typing import ParamSpecKwargs\nreveal_type(ParamSpecKwargs.__origin__)\n'):
                self.write("main.py", client)
                self.check(None, platform=target)

    def factory_library(self):
        base, source, family, *_ = self.paramspec_library()
        base += """class staticmethod:
    def __init__(self, func: Callable[..., Any]) -> None: ...
"""
        self.write(self.lib / "builtins.pyi", base)
        source = source.replace("overload = 0", "").replace('_T = TypeVar("_T")', "")
        body = """class NewType:
    __name__: str
    def __init__(self, name: str, tp: Any) -> None: ...
    if sys.version_info >= (3, 11):
        @staticmethod
        def __call__(x: _Item, /) -> _Item: ...
    else:
        def __call__(self, x: Missing) -> Missing: ...
    __supertype__: type | NewType
    def __ror__(self, other: Any) -> _SpecialForm: ...
    def __or__(self, other: Any) -> _SpecialForm: ...
_F = TypeVar("_F", bound=Callable[..., Any])
_Args = ParamSpec("_Args")
_Item = TypeVar("_Item")
_T = TypeVar("_T")
_Class = TypeVar("_Class", bound=type[object])
def overload(func: _F) -> _F: ...
def no_type_check_decorator(decorator: Callable[_Args, _Item]) -> Callable[_Args, _Item]: ...
""" + self.private_declaration("_Container") + """List = _Container()
Dict = _Container()
AnyStr = TypeVar("AnyStr", str, bytes)
"""
        before, after = source.split("Key = TypeVar")
        return base, before + family, body + "Key = TypeVar" + after

    def test_supplied_factory_products(self):
        base, source, body = self.factory_library()
        path = self.lib / "typing.pyi"
        builtins = self.lib / "builtins.pyi"
        for target in ("linux", "win32"):
            self.write("main.py", CLIENTS["main.py"])
            self.write(path, source + body)
            self.check(platform=target)
            for old, new in (
                ("@staticmethod", "@classmethod"), ("@staticmethod", ""),
                ("@staticmethod", "@staticmethod\n        @staticmethod"),
                ("x: _Item, /", "x: _Item"), ("-> _Item:", "-> _T:"),
                ('_Item = TypeVar("_Item")', '_Item = TypeVar("_Item", covariant=True)'),
                ("__name__: str", "__name__: bytes"), ("type | NewType", "type | _Container"),
                ("tp: Any", "tp: object"), ("__ror__", "__or__"),
                ("class NewType:", "@final\nclass NewType:"),
                ("__name__: str", "__name__: str = unknown()"),
                ("__name__: str", "__name__: str  # type: ignore[misc]"),
                ("_Args = ParamSpec", "_Args = TypeVar"),
                ("bound=type[object]", "bound=type[str]"),
                ("str, bytes", "str, str"), ("_Container()", "_Container(1)"),
                ("Dict = _Container()", "Dict = NewType()"),
                ("typeargs: Any", "typeargs: str"), ("List =", "Unknown ="),
                ("List =", "Dict ="), ("__getitem__", "__init__"),
                ("class NewType:", 'staticmethod = TypeVar("staticmethod")\nclass NewType:'),
            ):
                with self.subTest(target=target, mutation=new):
                    self.assertIn(old, body)
                    self.write(path, source + body.replace(old, new, 1))
                    self.check(None, platform=target)
            self.write(path, source + body)
            for bad in (base.split("class staticmethod:")[0], base.replace("func: Callable", "func: Unknown")):
                self.write(builtins, bad)
                self.check(None, platform=target)
            self.write(builtins, base)
            self.check(platform=target)
            for client in ('from typing import NewType\nId = NewType("Id", int)\n',
                           'from typing import List\nx = List()\n'):
                self.write("main.py", client)
                self.check(None, platform=target)

    def generic_library(self):
        base, source, body = self.factory_library()
        base += """class classmethod:
    def __init__(self, func: Callable[..., Any]) -> None: ...
"""
        source = source.replace("Generic = 0\n", "")
        declarations = """@type_check_only
class _Index:
    if sys.version_info < (3, 12):
        __slots__ = ()
    if sys.version_info >= (3, 10):
        @classmethod
        def __class_getitem__(cls, args: TypeVar | ParamSpec | tuple[TypeVar | ParamSpec, ...]) -> _Final: ...
    else:
        @classmethod
        def __class_getitem__(cls, args: Missing) -> Missing: ...
Generic: type[_Index]
class _ProtocolMeta(ABCMeta):
    if sys.version_info >= (3, 12):
        def __init__(cls, *args: Any, **kwargs: Any) -> None: ...
def runtime_checkable(cls: _Class) -> _Class: ...
"""
        return base, source + body.replace("Key = TypeVar", declarations + "Key = TypeVar")

    def test_supplied_generic_provider(self):
        base, source = self.generic_library()
        path = self.lib / "typing.pyi"
        builtin = self.lib / "builtins.pyi"
        for target in ("linux", "win32"):
            self.write("main.py", CLIENTS["main.py"])
            self.write(builtin, base)
            self.write(path, source)
            self.check(platform=target)
            for old, new in (
                ("@type_check_only\nclass _Index", "@final\nclass _Index"),
                ("@classmethod", "@staticmethod"), ("@classmethod", ""),
                ("@classmethod", "@classmethod\n        @classmethod"),
                ("__class_getitem__", "__getitem__"), ("cls, args:", "self, args:"),
                ("args: TypeVar | ParamSpec", "args: TypeVar | Any"),
                ("tuple[TypeVar | ParamSpec", "tuple[TypeVar | TypeVar"),
                ("-> _Final:", "-> _SpecialForm:"),
                ("-> _Final: ...", "-> _Final: ...  # type: ignore[misc]"),
                ("type[_Index]", "type[_Container]"),
                ("@classmethod\n        def __class_getitem__(cls, args: Missing)",
                 "def __lt__(self, other: object) -> bool: ...\n        def unused(cls, args: Missing)"),
                ("-> _Final: ...", "-> _Final: ...\n        extra: Any"),
                ("< (3, 12):\n        __slots__", ">= (3, 12):\n        __slots__"),
                ("_ProtocolMeta(ABCMeta)", "_ProtocolMeta(object)"),
                ("**kwargs: Any", "**kwargs: object"),
                ("runtime_checkable(cls: _Class)", "runtime_checkable(cls: _Item)"),
                ("-> _Class:", "-> _Item:"),
                ("class _ProtocolMeta", 'classmethod = TypeVar("classmethod")\nclass _ProtocolMeta'),
            ):
                with self.subTest(target=target, mutation=new):
                    self.assertIn(old, source)
                    self.write(path, source.replace(old, new, 1))
                    self.check(None, platform=target)
            self.write(path, source)
            prefix, suffix = base.split("class classmethod:")
            for bad in (prefix, prefix + 'classmethod = TypeVar("classmethod")\n',
                        prefix + "class classmethod:" + suffix.replace("Callable", "Unknown")):
                self.write(builtin, bad)
                self.check(None, platform=target)
            self.write(builtin, base)
            self.check(platform=target)
            for client in ("_Index()", "_Index[int]", "_ProtocolMeta()", "Generic()",
                           "Generic[int]", "runtime_checkable(int)"):
                name = re.match(r"\w+", client).group()
                self.write("main.py", f"from typing import {name}\nx = {client}\n")
                self.check(None, platform=target)

    def protocol_library(self):
        base, source = self.generic_library()
        abc = LIBRARY["abc.pyi"] + """from typing import Callable
_Callback = TypeVar("_Callback", bound=Callable[..., Any])
def abstractmethod(funcobj: _Callback) -> _Callback: ...
"""
        source = source.replace("from abc import ABCMeta", "from abc import ABCMeta, abstractmethod")
        start = source.index("class Iterable(")
        end = source.index("class Sequence(")
        protocols = ""
        for name, method, result in (
            ("SupportsInt", "int", "int"), ("SupportsFloat", "float", "float"),
            ("SupportsComplex", "complex", "complex"), ("SupportsBytes", "bytes", "bytes"),
            ("SupportsIndex", "index", "int"), ("Sized", "len", "int"), ("Hashable", "hash", "int"),
        ):
            protocols += f"@runtime_checkable\nclass {name}(Protocol, metaclass=ABCMeta):\n"
            if name.startswith("Supports"):
                protocols += "    __slots__ = ()\n"
            protocols += f"    @abstractmethod\n    def __{method}__(self) -> {result}: ...\n"
        protocols += """@runtime_checkable
class SupportsAbs(Protocol[Value]):
    __slots__ = ()
    @abstractmethod
    def __abs__(self) -> Value: ...
@runtime_checkable
class SupportsRound(Protocol[Value]):
    __slots__ = ()
    @overload
    @abstractmethod
    def __round__(self) -> int: ...
    @overload
    @abstractmethod
    def __round__(self, ndigits: int, /) -> Value: ...
@runtime_checkable
class Iterable(Protocol[Value]):
    @abstractmethod
    def __iter__(self) -> Iterator[Value]: ...
@runtime_checkable
class Iterator(Iterable[Value], Protocol[Value]):
    @abstractmethod
    def __next__(self) -> Value: ...
    def __iter__(self) -> Iterator[Value]: ...
@runtime_checkable
class Reversible(Iterable[Value], Protocol[Value]):
    @abstractmethod
    def __reversed__(self) -> Iterator[Value]: ...
"""
        tail = source[end:].replace("Sequence(Iterable[Value])", "Sequence(Iterable[Value], metaclass=ABCMeta)")
        return {"typing": source[:start] + protocols + tail, "abc": abc, "builtins": base}

    def test_supplied_runtime_protocols(self):
        library = self.protocol_library()
        for name, text in library.items():
            self.write(self.lib / f"{name}.pyi", text)
        for target in ("linux", "win32"):
            self.write("main.py", CLIENTS["main.py"])
            self.check(platform=target)
            for module, old, new in (
                ("typing", "@runtime_checkable", "@final"),
                ("typing", "SupportsInt(Protocol", "SupportsInt(Generic"),
                ("typing", "SupportsInt(Protocol, metaclass=ABCMeta)", "SupportsInt(Protocol)"),
                ("typing", "    __slots__ = ()\n    @abstractmethod", "    @abstractmethod"),
                ("typing", "@abstractmethod", "@overload"),
                ("typing", "__int__(self)", "__int__(self, x: int)"),
                ("typing", "__float__(self) -> float", "__float__(self) -> int"),
                ("typing", "__complex__(self) -> complex", "__complex__(self) -> Any"),
                ("typing", "__bytes__(self) -> bytes", "__bytes__(self) -> Missing"),
                ("typing", "__index__(self)", "__int__(self)"),
                ("typing", "SupportsAbs(Protocol[Value]", "SupportsAbs(Protocol[Key]"),
                ("typing", "__abs__(self) -> Value", "__abs__(self) -> Other"),
                ("typing", "ndigits: int, /", "ndigits: int"),
                ("typing", "@overload\n    @abstractmethod", "@abstractmethod\n    @overload"),
                ("typing", "__hash__(self) -> int", "__hash__(self) -> bool"),
                ("typing", "__len__(self) -> int: ...", "__len__(self) -> int: ...  # type: ignore[misc]"),
                ("typing", "__iter__(self) -> Iterator[Value]", "__iter__(self) -> Iterator[Key]"),
                ("typing", "__next__(self) -> Value", "__next__(self) -> Any"),
                ("typing", "__reversed__(self) -> Iterator[Value]: ...",
                 "__reversed__(self) -> Iterator[Value]: ...\n    extra: int"),
                ("typing", "ABCMeta, abstractmethod", "ABCMeta"),
                ("abc", "def abstractmethod(funcobj: _Callback) -> _Callback: ...", ""),
                ("abc", '_Callback = TypeVar("_Callback", bound=Callable[..., Any])\n'
                 "def abstractmethod(funcobj: _Callback) -> _Callback: ...", "abstractmethod = object()"),
                ("abc", "-> _Callback:", "-> Any:"),
                ("abc", "bound=Callable[..., Any]", "bound=Any"),
                ("builtins", "class bytes: ...", ""),
                ("builtins", "class tuple(Generic[V]):", "class tuple(Generic[K], Generic[V]):"),
            ):
                with self.subTest(platform=target, module=module, mutation=old):
                    path = self.lib / f"{module}.pyi"
                    self.assertIn(old, library[module])
                    self.write(path, library[module].replace(old, new, 1))
                    self.check(None, platform=target)
                    self.write(path, library[module])
                    self.check(platform=target, reverse=True)
            for expr in ("SupportsInt()", "isinstance(1, SupportsInt)", "SupportsRound[int]"):
                self.write("main.py", f"from typing import SupportsInt, SupportsRound\nx = {expr}\n")
                self.check(None, platform=target)

    def special_library(self):
        source = LIBRARY["typing.pyi"]
        for name in ("Type", "Protocol", "Tuple", "Union", "Optional", "Final"):
            source = source.replace(f"{name} = 0\n", "")
        forms = '''import sys
class _Final:
    __slots__ = ("__weakref__",)
def final(value: _T) -> _T: ...
@final
class _SpecialForm(_Final):
    __slots__ = ("_name", "__doc__", "_getitem")
    def __getitem__(self, parameters: Any) -> object: ...
    if sys.version_info >= (3, 10):
        def __or__(self, other: Any) -> _SpecialForm: ...
        def __ror__(self, other: Any) -> _SpecialForm: ...
_T = TypeVar("_T")
Union: _SpecialForm
Protocol: _SpecialForm
Callable: _SpecialForm
Type: _SpecialForm
NoReturn: _SpecialForm
ClassVar: _SpecialForm
Optional: _SpecialForm
Tuple: _SpecialForm
Final: _SpecialForm
Literal: _SpecialForm
TypedDict: _SpecialForm
if sys.version_info >= (3, 11):
    Self: _SpecialForm
    Never: _SpecialForm
    Unpack: _SpecialForm
    Required: _SpecialForm
    NotRequired: _SpecialForm
    LiteralString: _SpecialForm
else:
    Never: Invalid
if sys.version_info >= (3, 10):
    Concatenate: _SpecialForm
    TypeAlias: _SpecialForm
    TypeGuard: _SpecialForm
Annotated: _SpecialForm
'''
        source = source.replace("Key = TypeVar", forms + "Key = TypeVar")
        self.write(self.lib / "typing.pyi", source)
        self.write("other.py", "")
        return source

    def signature_library(self):
        self.special_library()
        self.write(self.lib / "_typeshed.pyi", LIBRARY["_typeshed.pyi"] + """from typing import Any, TypeAlias
AnnotationForm: TypeAlias = Any
""")
        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "inspect_api: 3.0-\n")
        stub = """from typing import Any
from collections.abc import Mapping
from _typeshed import AnnotationForm as Result
def inspect_values(
    obj: Any, scope: dict[str, Any] | None = None, local: Mapping[str, Any] | None = None, extras: bool = False
) -> dict[str, Result]: ...
"""
        self.write(self.lib / "inspect_api.pyi", stub)
        self.write("main.py", """from inspect_api import inspect_values
reveal_type(inspect_values(1))
reveal_type(inspect_values(None, None, extras=True)["a"])
inspect_values(1, 2)
inspect_values(1, local="bad")
inspect_values(1, {"a": 1}, {"b": 2})
inspect_values(1, {1: 2})
""")
        return stub

    def test_nullable_mapping_signature(self):
        stub = self.signature_library()
        self.check("""main.py:2:13: note: Revealed type is "dict[str, Any]"
main.py:3:13: note: Revealed type is "Any"
main.py:4:19: error: Argument 2 to "inspect_values" has incompatible type "int"; expected "dict[str, Any] | None"  [arg-type]
main.py:5:25: error: Argument "local" to "inspect_values" has incompatible type "str"; expected "Mapping[str, Any] | None"  [arg-type]
main.py:7:20: error: Dict entry 0 has incompatible type "int": "int"; expected "str": "Any"  [dict-item]
""", platform="linux")
        self.write(self.lib / "inspect_api.pyi", stub.split("def ")[0] + """from typing import Optional
def collect(data: Optional[Mapping[int, Result]] = None) -> dict[int, str]: ...
""")
        self.write("main.py", """from inspect_api import collect
reveal_type(collect({1: 2}))
reveal_type(collect(None)[1])
""")
        self.check('main.py:2:13: note: Revealed type is "dict[int, str]"\n'
                   'main.py:3:13: note: Revealed type is "str"\n', platform="linux", reverse=True)

    def test_nullable_mapping_diagnostics(self):
        imports = self.signature_library().split("def ")[0]
        self.write(self.lib / "inspect_api.pyi", imports + """
def f(x: dict[str, object] | None = None) -> Mapping[str, Result] | None: ...
""")
        self.write("main.py", """from inspect_api import f
a: dict[str, int] = {"k": 1}
f(a)
reveal_type(f({"k": 1}))
""")
        self.check("""main.py:3:3: error: Argument 1 to "f" has incompatible type "dict[str, int]"; expected "dict[str, object] | None"  [arg-type]
main.py:3:3: note: "dict" is invariant -- see https://mypy.readthedocs.io/en/stable/common_issues.html#variance
main.py:3:3: note: Consider using "Mapping" instead, which is covariant in the value type
main.py:4:13: note: Revealed type is "typing.Mapping[str, Any] | None"
""", platform="linux")

    def test_nullable_mapping_signature_refusal(self):
        self.signature_library()
        for module, old, new in (
            ("inspect_api", "dict[str, Any]", "dict[str]"),
            ("inspect_api", "Mapping[str, Any]", "Mapping[str, Any, int]"),
            ("inspect_api", "dict[str, Result]", "dict[str, Unknown]"),
            ("inspect_api", "dict[str, Result]", "dict[str, Result()]"),
            ("inspect_api", "Mapping[str, Any] | None", "Mapping[str, Any] | int"),
            ("inspect_api", "from collections.abc import Mapping", ""),
            ("inspect_api", "from typing import Any", ""),
            ("inspect_api", "from _typeshed import AnnotationForm as Result", "from absent import Result"),
            ("inspect_api", "AnnotationForm as Result", "SupportsKeysAndGetItem as Result"),
            ("_typeshed", "TypeAlias = Any", "TypeAlias = int"),
            ("typing", "key: Key) -> Value", "key: Key) -> Any"),
            ("builtins", "dict(Mapping[K, V])", "dict(Mapping[V, K])"),
        ):
            with self.subTest(module=module, change=new):
                path = self.cwd / self.lib / f"{module}.pyi"
                original = path.read_text()
                self.assertIn(old, original)
                path.write_text(original.replace(old, new, 1))
                try:
                    self.check(None, platform="linux")
                finally:
                    path.write_text(original)
        self.write("main.py", "from inspect_api import Result\n")
        self.check('main.py:1:1: error: Module "inspect_api" does not explicitly export '
                   'attribute "Result"  [attr-defined]\n', platform="linux")

    @unittest.skipUnless(os.getenv("VERIFY_MYPY") == "1", "requires pinned mypy")
    def test_nullable_mapping_signature_wheel(self):
        import mypy
        stub = self.signature_library()
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        source = (stdlib / "typing_extensions.pyi").read_text()
        start = source.index("def get_type_hints(")
        declaration = source[start:source.index("def get_args(", start)]
        path = self.lib / "inspect_api.pyi"
        reduced = stub.split("def ")[0].replace(" as Result", "") + declaration
        self.write(path, reduced)
        self.write("main.py", """from inspect_api import get_type_hints
reveal_type(get_type_hints(1, localns=None, include_extras=True))
""")
        self.check('main.py:2:13: note: Revealed type is "dict[str, Any]"\n', platform="linux")
        self.write(path, reduced.replace("Mapping[str, Any]", "Mapping[str]"))
        self.check(None, platform="linux")
        code, out, err = self.run_tool(MYPY, *FLAGS, "--platform", "linux", "--custom-typeshed-dir",
                                       "reduced", "--no-silence-site-packages", "--no-incremental",
                                       "--cache-dir=/dev/null", "main.py")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("[type-arg]", out)

    @unittest.skipUnless(os.getenv("VERIFY_MYPY") == "1", "requires pinned mypy")
    def test_nullable_mapping_signature_changed_provider(self):
        self.signature_library()
        self.write("main.py", """from inspect_api import inspect_values
reveal_type(inspect_values(1)["a"])
""")
        provider = self.cwd / self.lib / "_typeshed.pyi"
        provider.write_text(provider.read_text().replace("TypeAlias = Any", "TypeAlias = int"))
        self.check(None, platform="linux")
        # Valid in mypy, but no longer the shared Any contract.
        oracle = self.run_tool(MYPY, *FLAGS, "--platform", "linux", "--custom-typeshed-dir",
                               "reduced", "--no-silence-site-packages", "--no-incremental",
                               "--cache-dir=/dev/null", "main.py")
        self.assertEqual(oracle, (0, 'main.py:2:13: note: Revealed type is "int"\n', ""))

    def fallback_library(self):
        self.write(self.lib / "typing.pyi", self.special_library() + self.private_declaration("_Alias"))
        self.write(self.lib / "builtins.pyi", LIBRARY["builtins.pyi"] + """C = TypeVar("C", covariant=True)
class frozenset(Generic[C]): ...
""")
        self.write(self.lib / "_typeshed.pyi", LIBRARY["_typeshed.pyi"] + """from typing import Any, TypeAlias
AnnotationForm: TypeAlias = Any
""")
        self.write(self.lib / "_collections_abc.pyi", """from typing import Generic, TypeVar, Iterable
K = TypeVar("K", covariant=True)
V = TypeVar("V", covariant=True)
class dict_items(Generic[K, V]): ...
class dict_keys(Generic[K, V], Iterable[K]): ...
class dict_values(Generic[K, V], Iterable[V]): ...
""")
        self.write(self.lib / "typing_extensions.pyi", FALLBACK)
        self.write("main.py", """from typing_extensions import TypedDict as Record
class Row(Record):
    value: int
def read(r: Row) -> None:
    reveal_type(r["value"])
    reveal_type(r["missing"])
    r["value"] = "bad"
""")

    def test_mapping_fallback(self):
        self.fallback_library()
        expected = """main.py:5:17: note: Revealed type is "int"
main.py:6:17: note: Revealed type is "Any"
main.py:6:19: error: TypedDict "Row" has no key "missing"  [typeddict-item]
main.py:7:18: error: Value of "value" has incompatible type "str"; expected "int"  [typeddict-item]
"""
        self.check(expected, platform="linux")
        renamed = FALLBACK.replace("_TypeVar", "_Var").replace("_T =", "_Item =").replace('"_T"', '"_Item"')
        self.write(self.lib / "typing_extensions.pyi", renamed)
        self.check(expected, reverse=True, platform="linux")
        self.write("main.py", (self.cwd / "main.py").read_text().replace("typing_extensions", "typing"))
        # The reduced typing provider has no fallback of its own.
        self.check(None, platform="linux")
        self.write("main.py", """from typing_extensions import TypedDict
Row = TypedDict("Row", {"value": int})
def read(r: Row) -> int:
    return r["value"]
""")
        self.check(platform="linux")
        self.write("main.py", "from typing_extensions import _TypedDict\n")
        self.check(None, platform="linux")

    def test_mapping_fallback_factory_origin(self):
        self.fallback_library()
        for declaration in ('class Row(Record):\n    value: int', 'Row = Record("Row", {"value": int})'):
            for source in ("from typing import TypedDict as Record", "import typing"):
                factory = "typing.TypedDict" if source == "import typing" else "Record"
                self.write("main.py", "from typing_extensions import TypedDict as Unused\n"
                           + source + "\n" + declaration.replace("Record", factory) + "\n")
                for reverse in (False, True):
                    self.check(None, platform="linux", reverse=reverse)

    def test_mapping_fallback_in_typing(self):
        src = LIBRARY["typing.pyi"] + """TypedDict = 0
NoReturn = 0
class _TypedDict(Mapping[str, object]):
    def __iter__(self) -> Iterator[str]: ...
    def copy(self: Other) -> Other: ...
    def setdefault(self, k: NoReturn, default: object) -> object: ...
    def pop(self, k: NoReturn, default: Other = ...) -> object: ...
    def update(self: Other, __m: Other) -> None: ...
    def __delitem__(self, k: NoReturn) -> None: ...
"""
        self.write(self.lib / "typing.pyi", src)
        self.write("other.py", "")
        self.write("main.py", """from typing import TypedDict
class Row(TypedDict):
    value: int
def read(r: Row) -> int:
    return r["value"]
""")
        self.check()
        for altered in (src.split("class _TypedDict")[0], src.replace("k: NoReturn", "k: int"),
                        src.replace("Mapping[str, object]", "Mapping[str, int]")):
            self.write(self.lib / "typing.pyi", altered)
            self.check(None)

    def test_mapping_fallback_closed(self):
        self.fallback_library()
        for module, old, new in (
            ("typing_extensions", "Mapping[str, object]", "Mapping[int, object]"),
            ("typing_extensions", "abc.ABCMeta", "abc.ABC"),
            ("typing_extensions", "ClassVar[bool]", "ClassVar[int]"),
            ("typing_extensions", "__mutable_keys__", "__readonly_keys__"),
            ("typing_extensions", "copy(self) -> Self", "copy(self) -> Any"),
            ("typing_extensions", "default: _T", "default: Any"),
            ("typing_extensions", "k: Never", "k: str"),
            ("typing_extensions", "m: Self, /", "m: Self"),
            ("typing_extensions", "-> dict_keys", "-> dict_items"),
            ("typing_extensions", "def __ror__", "def __or__"),
            ("typing_extensions", "ignore[misc]", "ignore"),
            ("typing_extensions", "# type: ignore[misc]", ""),
            ("typing_extensions", "class _TypedDict", "class _Other"),
            ("typing_extensions", "TypedDict as TypedDict", "TypedDict"),
            ("typing_extensions", "_TypeVar(\"_T\")", "_TypeVar(\"_T\", bound=int)"),
            ("typing_extensions", "import abc", "import abc\nimport absent"),
            ("typing_extensions", "import abc", "import abc\n    bad: int"),
            ("typing_extensions", "from collections.abc import Mapping", "from typing import Sequence as Mapping"),
            ("_collections_abc", "Iterable[V]", "Iterable[K]"),
            ("_collections_abc", "from typing import Generic",
             "from typing_extensions import TypedDict\nfrom typing import Generic"),
            ("collections/abc", "import sys", "import sys\nfrom typing_extensions import TypedDict"),
            ("_collections_abc", "dict_items", "Other"),
            ("_typeshed", "TypeAlias = Any", "TypeAlias = int"),
            ("typing", "key: Key) -> Value", "key: Key) -> Any"),
            ("builtins", "frozenset(Generic[C])", "frozenset(Generic[V])"),
            ("abc", "ABCMeta(type)", "ABCMeta(object)"),
        ):
            with self.subTest(module=module, old=old, new=new):
                path = self.cwd / self.lib / f"{module}.pyi"
                original = path.read_text()
                self.assertIn(old, original)
                path.write_text(original.replace(old, new, 1))
                try:
                    self.check(None, platform="linux")
                finally:
                    path.write_text(original)

    @unittest.skipUnless(os.getenv("VERIFY_MYPY") == "1", "requires pinned mypy")
    def test_mapping_fallback_wheel_body(self):
        import mypy
        self.fallback_library()
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        source = (stdlib / "typing_extensions.pyi").read_text()
        marker = "@type_check_only\nclass _TypedDict"
        body = source[source.index(marker):source.index("\nOrderedDict = _Alias()")]
        path = self.lib / "typing_extensions.pyi"
        reduced = FALLBACK[:FALLBACK.index(marker)] + body
        self.write(path, reduced)
        self.write("main.py", """from typing_extensions import TypedDict
class Row(TypedDict):
    value: int
def read(r: Row) -> int:
    return r["value"]
""")
        self.check(platform="linux")
        self.write(path, reduced.replace("Mapping[str, object]", "Mapping[str]"))
        self.check(None, platform="linux")
        code, out, err = self.run_tool(MYPY, *FLAGS, "--platform", "linux", "--custom-typeshed-dir",
                                       "reduced", "--no-silence-site-packages", "--no-incremental",
                                       "--cache-dir=/dev/null", "main.py")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("[type-arg]", out)

    def test_guarded_forms(self):
        source = self.special_library()
        facade = self.lib / "typing_extensions.pyi"
        self.write(facade, GUARDED_FORMS)
        client = "from typing_extensions import Concatenate as C, TypeGuard as G, Literal as L\n"
        self.write("main.py", client + "x: L[1] = 2\n")
        self.check('main.py:2:11: error: Incompatible types in assignment (expression has type "Literal[2]", '
                   'variable has type "Literal[1]")  [assignment]\n', platform="linux")
        for operation in ("x = C[int]", "x: G[int]", "x = G(1)", "x = C | G", "reveal_type(C)"):
            with self.subTest(operation=operation):
                self.write("main.py", client + operation + "\n")
                self.check(None, platform="linux")
        self.write("main.py", "from typing_extensions import Concatenate\n")
        for peer in ("Missing as Missing", "TypeGuard as Concatenate", "ParamSpecArgs as ParamSpecArgs"):
            with self.subTest(peer=peer):
                self.write(facade, GUARDED_FORMS.replace("TypeGuard as TypeGuard", peer))
                self.check(None, platform="linux")
        self.write(facade, GUARDED_FORMS.replace("Concatenate as Concatenate", "TypeGuard as Concatenate"))
        self.check('main.py:1:1: error: Module "typing_extensions" does not explicitly export attribute '
                   '"Concatenate"  [attr-defined]\n', platform="linux")
        self.write(facade, GUARDED_FORMS)
        for replacement in ("Concatenate: _Final", "Concatenate = 0", "Concatenate: _SpecialForm  # type: ignore"):
            with self.subTest(replacement=replacement):
                self.write(self.lib / "typing.pyi", source.replace("Concatenate: _SpecialForm", replacement))
                self.check(None, platform="linux")

    def test_guarded_forms_failed_peer(self):
        source = self.special_library()
        self.write(self.lib / "sys.pyi", "version_info: tuple[int, int]\nplatform: int\n")
        self.write("main.py", "from typing_extensions import Literal\n")
        self.write(self.lib / "typing_extensions.pyi", GUARDED_FORMS)
        self.check(None, platform="linux")

        def explain(name):
            code, out, err = self.run_tool(ROOT.parent / "check", "--cli", "--dependency-root", self.lib,
                                           "--platform", "linux", "--explain-interface",
                                           f"typing_extensions:{name}", "earlier.py", "main.py")
            self.assertEqual((code, out), (3, ""))
            self.assertIn("unsupported sys.platform declaration at row 2", err)
            return err

        self.assertIn("[special form provider; local contract only]", explain("Concatenate"))
        self.write(self.lib / "typing.pyi", source + "class Peer: ...\n")
        for member in ("Concatenate", "TypeGuard", "LiteralString", "Never"):
            with self.subTest(member=member):
                group = GUARDED_FORMS.replace("Concatenate as Concatenate", f"{member} as Alias")
                self.write(self.lib / "typing_extensions.pyi", group.replace("TypeGuard as TypeGuard", "Peer as Peer"))
                self.check(None, platform="linux")
                err = explain("Alias")
                self.assertIn(f"typing_extensions:Alias -> typing:{member}", err)
                self.assertIn("[special form provider; local contract only]", err)
                self.assertIn("typing_extensions.pyi:4:", err)
                self.assertNotIn("local contract only", explain("Peer"))
        self.write(self.lib / "typing_extensions.pyi", GUARDED_FORMS)
        self.write(self.lib / "typing.pyi", source.replace("Concatenate: _SpecialForm", "Concatenate: _Final"))
        err = explain("Concatenate")
        self.assertIn("typing_extensions.pyi:4:21: unsupported typing import", err)
        self.assertNotIn("local contract only", err)

    def test_special_imports(self):
        source = self.special_library()
        names = [line.split(":")[0].strip() for line in source.splitlines() if line.endswith(": _SpecialForm")]
        self.assertEqual(len(names), 21)
        for rename in (False, True):
            imports = ", ".join(f"{n} as Form{i}" if rename else n for i, n in enumerate(names))
            self.write("main.py", f"from typing import {imports}\n")
            self.check(platform="linux")

    def test_literal_string_clients(self):
        self.special_library()
        self.write(self.lib / "typing_extensions.pyi", "from typing import LiteralString as LiteralString\n")
        for module in ("typing", "typing_extensions"):
            with self.subTest(module=module):
                self.write("main.py", f'''from {module} import LiteralString as Label
def echo(value: Label) -> Label:
    return value
def copy(text: str) -> Label:
    return echo(text)
s: Label = "x"
a: str = echo(s)
bad: Label = 1
wrong: int = echo("x")
echo(1)
reveal_type(s)
''')
                self.check('main.py:8:14: error: Incompatible types in assignment (expression has type "int", '
                           'variable has type "str")  [assignment]\n'
                           'main.py:9:14: error: Incompatible types in assignment (expression has type "str", '
                           'variable has type "int")  [assignment]\n'
                           'main.py:10:6: error: Argument 1 to "echo" has incompatible type "int"; expected "str"  [arg-type]\n'
                           'main.py:11:13: note: Revealed type is "str"\n', platform="linux")

    def test_literal_string_identity(self):
        source = self.special_library()
        self.write("main.py", '''import typing as t
from typing import LiteralString as Word
x: t.LiteralString = "ok"
def to_text(text: Word) -> t.LiteralString:
    return text
''')
        self.check(platform="linux")
        for expr in ('x: Word[int] = 1', 'x = Word()', 'Word = 1'):
            self.write("main.py", f"from typing import LiteralString as Word\n{expr}\n")
            self.check(None, platform="linux")
        self.write("main.py", 'from typing import LiteralString\nx: LiteralString = "ok"\n')
        for replacement in ("LiteralString = 0", "LiteralString: _Final", ""):
            self.write(self.lib / "typing.pyi", source.replace("LiteralString: _SpecialForm", replacement))
            self.check(None, platform="linux")
        self.write(self.lib / "typing.pyi", source)
        self.write("main.py", 'class LiteralString: pass\nx: LiteralString = "ok"\n')
        self.check('main.py:2:20: error: Incompatible types in assignment (expression has type "str", '
                   'variable has type "LiteralString")  [assignment]\n', platform="linux")

    @staticmethod
    def literal_system(module):
        return f'''import sys
from {module} import LiteralString
version_info: tuple[int, int]
platform: LiteralString
labels: list[LiteralString]
if sys.platform == "linux":
    tag: LiteralString
else:
    tag: Invalid
'''

    def test_literal_string_bootstrap(self):
        source = self.special_library()
        system = self.literal_system("typing_extensions")
        relay = "from typing import LiteralString as LiteralString\n"
        client = 'from typing_extensions import LiteralString as Label\ns: Label = "ok"\n'
        self.write(self.lib / "typing_extensions.pyi", relay)
        self.write(self.lib / "sys.pyi", system)
        self.write("main.py", client)
        native = self.run_tool(ROOT.parent / "check", "--cli", "--dependency-root", self.lib,
                               "--platform", "linux", "main.py", "other.py")
        self.assertEqual(native, (3, "", "UNSUPPORTED\n"))
        self.check(None, platform="linux")
        self.check(None, platform="linux", reverse=True)
        if os.getenv("VERIFY_MYPY") == "1":
            oracle = self.run_tool(MYPY, *FLAGS, "--platform", "linux", "--custom-typeshed-dir", "reduced",
                                   "--no-silence-site-packages", "--no-incremental", "--cache-dir=/dev/null",
                                   "main.py", "other.py")
            self.assertEqual(oracle, (1, 'reduced/stdlib/sys.pyi:2:1: error: Module "typing_extensions" '
                                      'has no attribute "LiteralString"  [attr-defined]\n', ""))

        # A different spelling does not prove availability across a cycle.
        self.write(self.lib / "relay.pyi", relay)
        self.write(self.lib / "sys.pyi", system.replace("typing_extensions", "relay"))
        self.write("main.py", client.replace("typing_extensions", "relay"))
        self.check(None, platform="linux")
        self.check(None, platform="linux", reverse=True)

        # Remove the return edge by supplying the selected declarations directly.
        source = source.replace("import sys\n", "").replace("else:\n    Never: Invalid\n", "")
        source = re.sub(r"(?m)^( *)if sys.version_info.*:\n((?:\1    [^\n]*\n)+)",
                        lambda match: re.sub(r"(?m)^    ", "", match[2]), source)
        self.write(self.lib / "typing.pyi", source)
        self.write(self.lib / "sys.pyi", system)
        self.write("main.py", client)
        self.check(platform="linux")
        self.check(platform="linux", reverse=True)
        # Even without an explicit return path through typing, every
        # facade implicitly imports builtins, which can close the cycle.
        self.write(self.lib / "builtins.pyi", "import sys\n" + LIBRARY["builtins.pyi"])
        for reverse in (False, True):
            self.check(None, platform="linux", reverse=reverse)
        self.write(self.lib / "builtins.pyi", LIBRARY["builtins.pyi"])
        for invalid in ("import sys\n" + relay, relay.replace(" as LiteralString", ""),
                        relay + "from missing import Extra as Extra\n",
                        'import sys\nif sys.platform == "win32":\n    from absent import Future\nelse:\n    ' + relay):
            self.write(self.lib / "typing_extensions.pyi", invalid)
            self.check(None, platform="linux")

    def test_literal_string_core_warmup(self):
        typing = self.special_library()
        self.write(self.lib / "collections/__init__.pyi", "from typing import Mapping as Mapping\n")
        self.write(self.lib / "_collections_abc.pyi", "from typing import Iterable as Iterable\n")
        links = ["from collections import Mapping\n", "from collections.abc import Sequence\n",
                 "from _collections_abc import Iterable\n"]
        relay = "from typing import LiteralString as LiteralString\n"
        extension = self.lib / "typing_extensions.pyi"
        system = self.lib / "sys.pyi"
        body = self.literal_system("typing_extensions").replace("tag: Invalid", "tag: str")
        self.write(extension, relay)
        self.write(self.lib / "relay.pyi", relay)
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(expected=""):
                    self.check(expected, platform=target, reverse=reverse)

                prefix = "".join(reversed(links) if reverse else links)
                for module in ("typing", "typing_extensions", "relay"):
                    self.write(system, prefix + body.replace("typing_extensions", module))
                    self.write("main.py", f'from {module} import LiteralString as Label\ns: Label = "ok"\n')
                    check()
                    self.write("main.py", f'from {module} import LiteralString as Label\ns: Label = 1\n')
                    check('main.py:2:12: error: Incompatible types in assignment (expression has type "int", '
                          'variable has type "str")  [assignment]\n')

                self.write("main.py", 'from typing_extensions import LiteralString as Label\ns: Label = "ok"\n')
                renamed = body.replace("import LiteralString", "import LiteralString as Word").replace(
                    "platform: LiteralString", "platform: str").replace("[LiteralString]", "[Word]").replace(
                    "tag: LiteralString", "tag: Word")
                self.write(system, prefix + renamed)
                check()
                self.write(system, prefix + body)
                self.write(extension, "import sys\nif sys.version_info >= (3, 11):\n    " + relay)
                check()
                for bad in (relay.replace(" as LiteralString", ""), relay + "from missing import Extra as Extra\n",
                            relay + "class Unrelated: ...\n", relay.replace("import LiteralString", "import Any"),
                            f'import sys\nif sys.platform == "{target}":\n    ' + relay):
                    self.write(extension, bad)
                    check(None)
                self.write(extension, relay)

                self.write(self.lib / "_collections_abc.pyi",
                           "from typing import Iterable as Iterable\nclass Unrelated: ...\n")
                check(None)
                self.write(self.lib / "_collections_abc.pyi", "from typing import Iterable as Iterable\n")

                # A client loading a module isn't a dependency of builtins.
                # Check an implicit return path independently of typing -> sys.
                plain = typing.replace("import sys\n", "").replace("else:\n    Never: Invalid\n", "")
                plain = re.sub(r"(?m)^( *)if sys.version_info.*:\n((?:\1    [^\n]*\n)+)",
                               lambda match: re.sub(r"(?m)^    ", "", match[2]), plain)
                self.write(self.lib / "typing.pyi", plain)
                self.write(self.lib / "builtins.pyi", "import sys\n" + LIBRARY["builtins.pyi"])
                check()
                self.write(system, body)
                check(None)
                self.write(self.lib / "builtins.pyi", LIBRARY["builtins.pyi"])
                check()
                self.write(self.lib / "typing.pyi", typing)
                self.write(system, prefix.replace(links[0], "") +
                           "if sys.version_info >= (3, 10):\n    " + links[0] + body)
                check(None)  # Conservative: warmup evidence must be unconditional.

                # Same imported modules, but one core member is now outside
                # the builtin SCC. A direct sibling cannot seed the facade.
                for link in links:
                    self.write("other.py", link)
                    self.write(system, prefix.replace(link, "") + "from typing import LiteralString as Direct\n" + body)
                    check(None)
                    if os.getenv("VERIFY_MYPY") == "1":
                        clients = ["main.py", "other.py"]
                        if reverse:
                            clients.reverse()
                        oracle = self.run_tool(MYPY, *FLAGS, "--platform", target, "--custom-typeshed-dir", "reduced",
                                               "--no-silence-site-packages", "--no-incremental", "--cache-dir=/dev/null",
                                               *clients)
                        self.assertEqual(oracle, (1, 'reduced/stdlib/sys.pyi:5:1: error: Module "typing_extensions" '
                                                  'has no attribute "LiteralString"  [attr-defined]\n', ""))
                self.write("other.py", "")

    def test_sys_message_decorator(self):
        self.annotation_library()
        base = self.lib / "builtins.pyi"
        builtins = (self.cwd / base).read_text() + "class Exception(BaseException): ...\nclass Warning(Exception): ...\n"
        self.write(base, builtins)
        extension = self.lib / "typing_extensions.pyi"
        provider = """from typing import LiteralString as LiteralString, TypeVar as TypeVar
_Item = TypeVar("_Item")
class notice:
    message: LiteralString
    category: type[Warning] | None
    stacklevel: int
    def __init__(self, message: LiteralString, /, *, category: type[Warning] | None = ..., stacklevel: int = 1) -> None: ...
    def __call__(self, value: _Item, /) -> _Item: ...
"""
        path = self.lib / "sys.pyi"
        original = (self.cwd / path).read_text()
        binding = "from typing_extensions import notice as mark\n"
        method = 'def legacy(value: int) -> str: ...\n'
        use = '@mark("use replacement")\n' + method
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(extra, source=provider, expected=None):
                    self.write(extension, source)
                    self.write(path, original + extra)
                    self.check(expected, platform=target, reverse=reverse)

                check(binding + use, expected="")
                check(binding + method, expected="")
                check(binding + use, "import sys\n" + provider)
                for selected in ("linux", "win32"):
                    guarded = f'if sys.platform == "{selected}":\n    @mark(0)\n    ' + method
                    check(binding + guarded, expected=None if selected == target else "")
                check(binding + 'if sys.version_info >= (3, 12):\n    @mark("legacy")\n    ' + method, expected="")
                for client in ('from sys import legacy\nlegacy("bad")\n',
                               'from typing_extensions import notice\nnotice(1)\n', 'import sys\nsys.mark("x")\n'):
                    self.write("main.py", client)
                    check(binding + use)
                self.write("main.py", CLIENTS["main.py"])
                check(binding.replace("notice", "Warning") + use, provider.replace("notice", "Warning"))
                check(binding + use, provider.replace('_Item = TypeVar("_Item")\n', '') + '_Item = TypeVar("_Item")\n')
                check(binding + use, provider.replace("notice", "notice(int)"))
                check(binding.replace("notice", "retire") + use, provider.replace("notice", "retire"), "")
                for old, new in (
                    ("-> _Item", "-> int"), ("value: _Item", "value: str"),
                    ("message: LiteralString", "message: int"), ("stacklevel: int", "stacklevel: str"),
                    ("class notice:", "@unknown\nclass notice:"),
                    ("_Item = TypeVar", "_Item = Missing"), ("TypeVar as TypeVar", "Any as TypeVar"),
                    ("LiteralString as LiteralString", "Any as LiteralString"),
                    ("_Item = TypeVar(\"_Item\")", "_Item = TypeVar(\"_Item\", bound=int)"),
                ):
                    with self.subTest(target=target, reverse=reverse, mutation=new):
                        check(binding + use, provider.replace(old, new))
                check(binding, provider + "late: Missing\n")
                check(binding + use, provider + "class Other: ...\n")
                for bad in ("@mark(1)", "@mark(b'x')", "@mark(f'x')", "@mark", "@mark(message='x')", "@other('x')",
                            "@mark('x', 'y')", "@mark('x')\n@mark('y')"):
                    check(binding + bad + "\n" + method)
                for bad in (use + binding, binding + use.replace("int", "Missing"),
                            binding + use.replace("...", "return 1"), binding + use + method,
                            binding + "item: mark\n", binding + '@mark("x")\nitem: int\n',
                            binding + "mark: int\n" + use):
                    check(bad)
                self.write(base, builtins.replace("class Warning(Exception): ...", ""))
                check(binding + use)
                self.write(base, builtins)
                check(binding + use, expected="")

    def annotation_library(self):
        # Start with an acyclic target, then add return edges independently.
        typing = self.special_library().replace("import sys\n", "").replace("else:\n    Never: Invalid\n", "")
        typing = re.sub(r"(?m)^( *)if sys.version_info.*:\n((?:\1    [^\n]*\n)+)",
                        lambda match: re.sub(r"(?m)^    ", "", match[2]), typing)
        typing += '''class TextIO: ...
Send = TypeVar("Send", contravariant=True)
class AsyncGenerator(Generic[Value, Send]): ...
'''
        self.write(self.lib / "typing.pyi", typing)
        self.write(self.lib / "builtins.pyi", LIBRARY["builtins.pyi"] + "class BaseException: ...\n")
        self.write(self.lib / "types.pyi", "class FrameType: ...\nclass ModuleType: ...\nclass TracebackType: ...\nclass UnionType: ...\n")
        self.write(self.lib / "_io.pyi", "class TextIOWrapper: ...\n")
        self.write(self.lib / "io.pyi", "from _io import TextIOWrapper as TextIOWrapper\n")
        self.write(self.lib / "os.pyi", '''from typing import Generic, TypeVar
T = TypeVar("T", covariant=True)
class PathLike(Generic[T]): ...
''')
        for path, source in (("_collections_abc.pyi", "typing"), ("collections/abc.pyi", "_collections_abc")):
            self.write(self.lib / path, f"""from {source} import Mapping as Mapping, Sequence as Sequence
from {source} import AsyncGenerator as AsyncGenerator, Callable as Callable
""")
        (self.cwd / self.lib / "_typeshed.pyi").unlink()
        self.write(self.lib / "_typeshed/__init__.pyi", LIBRARY["_typeshed.pyi"] + '''from typing import Any, TypeAlias, Callable
from types import FrameType, TracebackType
from os import PathLike
MaybeNone: TypeAlias = Any
StrOrBytesPath: TypeAlias = str | bytes | PathLike[str] | PathLike[bytes]
ExcInfo: TypeAlias = tuple[type[BaseException], BaseException, TracebackType]
OptExcInfo: TypeAlias = ExcInfo | tuple[None, None, None]
ProfileFunction: TypeAlias = Callable[[FrameType, str, Any], object]
TraceFunction: TypeAlias = Callable[[FrameType, str, Any], TraceFunction | None]
''')
        self.write(self.lib / "_typeshed/importlib.pyi", '''from typing import Protocol
class MetaPathFinderProtocol(Protocol): ...
class PathEntryFinderProtocol(Protocol): ...
''')
        with (self.cwd / self.lib / "VERSIONS").open("a") as versions:
            versions.write("_io: 3.0-\nio: 3.0-\nos: 3.0-\n")
        self.write("main.py", CLIENTS["main.py"])
        self.write("other.py", CLIENTS["other.py"])
        self.write(self.lib / "sys.pyi", '''import sys
from _typeshed import MaybeNone, OptExcInfo, ProfileFunction, StrOrBytesPath, TraceFunction
from _typeshed.importlib import MetaPathFinderProtocol, PathEntryFinderProtocol
from builtins import object as _object
from collections.abc import AsyncGenerator, Callable, Sequence
from io import TextIOWrapper
from types import FrameType, ModuleType, TracebackType
from typing import Any, Final, NoReturn, Protocol, TextIO, TypeVar
version_info: tuple[int, int]
platform: str
last_traceback: TracebackType | None
meta_path: list[MetaPathFinderProtocol]
modules: dict[str, ModuleType]
path_hooks: list[Callable[[str], PathEntryFinderProtocol]]
path_importer_cache: dict[str, PathEntryFinderProtocol | None]
stdin: TextIO | MaybeNone
__stdin__: Final[TextIOWrapper | None]
displayhook: Callable[[object], Any]
item: _object
events: AsyncGenerator[Any, Any]
def _current_frames() -> dict[int, FrameType]: ...
def exc_info() -> OptExcInfo: ...
def getprofile() -> ProfileFunction | None: ...
def setprofile(function: ProfileFunction | None, /) -> None: ...
def gettrace() -> TraceFunction | None: ...
def settrace(function: TraceFunction | None, /) -> None: ...
if sys.platform == "linux":
    def activate_stack_trampoline(backend: str, /) -> None: ...
else:
    def activate_stack_trampoline(backend: str, /) -> NoReturn: ...
''')

    def test_dependency_only_provider_imports(self):
        self.annotation_library()
        imports = {
            "typing": "import collections",
            "abc": "import _typeshed",
            "_typeshed/__init__": "from abc import ABC",
            "builtins": "import types",
            "types": "from _typeshed import SupportsKeysAndGetItem",
            "io": "import abc",
            "_io": "import builtins",
            "_typeshed/importlib": "from collections.abc import Sequence",
            "os": "from abc import ABC",
        }
        sources = {}
        for module, edge in imports.items():
            path = self.cwd / self.lib / (module + ".pyi")
            sources[path] = edge + "\n" + path.read_text()
            path.write_text(sources[path])

        def both(expected=""):
            for platform in ("linux", "win32"):
                for reverse in (False, True):
                    self.check(expected, platform=platform, reverse=reverse)

        both()
        for path, source in sources.items():
            with self.subTest(provider=path.name):
                path.write_text(source + "from abc import Missing\n")
                both(None)
                path.write_text(source)
        for module, extra in (
            ("types", "import builtins"),  # builtins imports types
            ("types", "import absent"),
            ("types", "import types"),
            ("types", "import collections.abc"),
            ("types", "from abc import ABC as ABC"),
            ("types", "from abc import ABC as FrameType"),
            ("types", "late: Missing"),
            ("abc", "from builtins import type"),  # earlier ABCMeta base
        ):
            with self.subTest(module=module, extra=extra):
                path = self.cwd / self.lib / (module + ".pyi")
                path.write_text(sources[path] + extra + "\n")
                both(None)
                path.write_text(sources[path])
        both()

    def test_module_dependency_requires_complete_peer(self):
        self.annotation_library()
        root = self.cwd / self.lib
        typing = (root / "typing.pyi").read_text()
        consumer = "import collections\n" + typing
        self.write(self.lib / "typing.pyi", consumer)
        peer = root / "collections/__init__.pyi"
        valid = "from abc import ABC as ABC\n"
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(expected=None):
                    self.check(expected, platform=target, reverse=reverse)

                peer.write_text(valid)
                check("")
                for bad in (None, "from abc import Missing as Missing\n", valid + "late: Missing\n",
                            '__all__ = ["ABC"]\n', "from collections import ABC as ABC\n",
                            "class Hidden: ...\n", "from abc import ABC\n"):
                    if bad is None:
                        peer.unlink()
                    else:
                        peer.write_text(bad)
                    check()
                    peer.write_text(valid)
                for edge in ("import collections as collections", "import collections as other",
                             "import collections\nclass X(collections.ABC): ...",
                             "from abc import ABC\nclass X(ABC): ..."):
                    self.write(self.lib / "typing.pyi", edge + "\n" + typing)
                    check()
                self.write(self.lib / "typing.pyi", consumer)
                for client in ("from typing import collections\n", "import typing\nreveal_type(typing.collections)\n"):
                    self.write("main.py", client)
                    check()
                self.write("main.py", CLIENTS["main.py"])
                check("")

    def test_opaque_class_reexports(self):
        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "re: 3.0-\nleaf: 3.0-\nrelay: 3.0-\nbridge: 3.0-\n")
        typing = LIBRARY["typing.pyi"]

        def both(expected=""):
            for platform in ("linux", "win32"):
                for reverse in (False, True):
                    self.check(expected, platform=platform, reverse=reverse)

        for module, first, second in (("re", "Match", "Pattern"), ("leaf", "Token", "Rule")):
            pair = f"{first} as {first}, {second} as {second}"
            direct = f"from {module} import {pair}\n"
            body = f"class {first}: ...\nclass {second}: ...\n"
            edge = f"from relay import {pair}\n"
            middle = f"from bridge import {pair}\n"
            provider = self.lib / f"{module}.pyi"
            root = self.lib / "typing.pyi"
            bridge = self.lib / "bridge.pyi"
            self.write(provider, body)
            self.write(root, direct + typing)
            both()
            self.write(root, edge + typing)
            self.write(self.lib / "relay.pyi", middle)
            self.write(bridge, direct)
            both()
            for path, bad, good in (
                (provider, f"class {first}: ...\n", body),
                (provider, body.replace(f"class {second}:", f"class {second}(Missing):"), body),
                (provider, body + "class Unrelated:\n    field: Missing\n", body),
                (provider, body + "class int: ...\n", body),
                (provider, body + f"class {first}: ...\n", body),
                (provider, body + "import missing_peer\n", body),
                (provider, body + "class __debug__: ...\n", body),
                (provider, body + "class Bad: ...  # type: ignore\n", body),
                (bridge, edge, direct),
                (bridge, direct + f"from {module} import {first} as {second}\n", direct),
                (bridge, direct.replace(f" as {first}", ""), direct),
                (root, edge + direct + typing, edge + typing),
                (bridge, direct.replace(f" as {second}", ""), direct),
                (bridge, direct.replace(f"{second} as", f"{first} as"), direct),
                (bridge, direct + "from abc import Missing as Missing\n", direct),
                (bridge, direct + f"class {second}: ...\n", direct),
                (root, edge + typing + f"class {first}: ...\n", edge + typing),
                (root, edge + typing.replace("-> int", f"-> {second}"), edge + typing),
                (root, typing.replace("-> int", f'-> "{first}"') + edge, edge + typing),
                (Path("main.py"), f"from typing import {first}\nx: {first}\n", CLIENTS["main.py"]),
                (Path("main.py"), f"from relay import {second}\nx = {second}()\n", CLIENTS["main.py"]),
            ):
                with self.subTest(module=module, path=path, bad=bad):
                    self.write(path, bad)
                    both(None)
                    self.write(path, good)
            both()

    def test_opaque_member_aliases(self):
        self.annotation_library()
        protocols = self.cwd / self.lib / "_typeshed/__init__.pyi"
        types = self.cwd / self.lib / "types.pyi"
        original = protocols.read_text() + "AnnotationForm: TypeAlias = Any\n"
        # Even a usable typing origin reached through a facade stays opaque.
        renamed = "from collections.abc import Sequence as AbstractSet\n"
        protocols.write_text(renamed + original)
        body = types.read_text()
        imports = "from _typeshed import AnnotationForm, MaybeNone, SupportsKeysAndGetItem\n"
        types.write_text(imports + body)

        def both(expected=""):
            for platform in ("linux", "win32"):
                for reverse in (False, True):
                    self.check(expected, platform=platform, reverse=reverse)

        both()
        for name in ("int", "str", "object", "sys", "type", "Iterable"):
            with self.subTest(shadow=name):
                protocols.write_text(original + f"from typing import Sequence as {name}\n")
                both(None)
        for source in (
            renamed + original + "from typing import Iterator as AbstractSet\n",
            renamed + original + "class Extra(AbstractSet): ...\n",
            original.replace("import Any, TypeAlias", "import Any as Alias, TypeAlias"),
        ):
            with self.subTest(line=source.splitlines()[-1]):
                protocols.write_text(source)
                both(None)
        protocols.write_text(renamed + original)
        for extra in ("from _typeshed import AbstractSet", "from abc import ABC as ABC",
                      "from _typeshed import AnnotationForm as AnnotationForm"):
            types.write_text(extra + "\n" + body)
            both(None)
        types.write_text(imports + body)
        both()

    def test_unused_provider_forwarding_still_needs_a_declaration(self):
        self.annotation_library()
        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "relay: 3.0-\nbridge: 3.0-\n")
        types = self.cwd / self.lib / "types.pyi"
        types.write_text("from relay import ABC, ABC as Other\n" + types.read_text())
        self.write(self.lib / "relay.pyi", "from bridge import ABC as ABC\n")
        valid = "from abc import ABC as ABC\n"
        for source in (valid, "from relay import ABC as ABC\n", '__all__ = ["ABC"]\n',
                       "from abc import ABC\n", valid):
            with self.subTest(bridge=source):
                self.write(self.lib / "bridge.pyi", source)
                for platform in ("linux", "win32"):
                    for reverse in (False, True):
                        self.check("" if source == valid else None, platform=platform, reverse=reverse)

    def test_typing_protocol_imports(self):
        typing = self.lib / "typing.pyi"
        provider = self.lib / "_typeshed.pyi"
        source = LIBRARY["_typeshed.pyi"].replace("__key: K)", "key: K, /)") + '''from typing import Iterator
T = TypeVar("T")
C = TypeVar("C", contravariant=True)
class IdentityFunction(Protocol):
    def __call__(self, x: T, /) -> T: ...
class SupportsGetItem(Protocol[C, V]):
    def __getitem__(self, key: C, /) -> V: ...
class Viewable(Protocol[V]):
    def __len__(self) -> int: ...
    def __iter__(self) -> Iterator[V]: ...
class SupportsGetItemViewable(Protocol[K, V]):
    def __len__(self) -> int: ...
    def __iter__(self) -> Iterator[K]: ...
    def __getitem__(self, key: K, /) -> V: ...
'''
        direct = ("from _typeshed import IdentityFunction, SupportsGetItem, SupportsGetItemViewable, "
                  "SupportsKeysAndGetItem, Viewable\n" + LIBRARY["typing.pyi"])

        def both(expected=""):
            for platform in ("linux", "win32"):
                for reverse in (False, True):
                    self.check(expected, platform=platform, reverse=reverse)

        self.write(typing, direct)
        self.write(provider, source)
        both()
        for old, new in (
            ("-> T:", "-> K:"),
            ("contravariant=True", "covariant=True"),
            (', contravariant=True', ''),
            ('T = TypeVar("T")', 'T = TypeVar("T", covariant=True)'),
            ('T = TypeVar("T")', 'T = TypeVar("T", contravariant=True)'),
            ('from typing import Iterator', 'from abc import ABC as Iterator'),
            ('from typing import Iterator', 'from typing import Iterable as Iterator'),
            ('C = TypeVar("C", contravariant=True)', 'C = TypeVar("C", contravariant=True, default=int)'),
            ('T = TypeVar("T")', 'T = TypeVar("T", default=int)'),
            ("Iterator[K]", "Iterator[V]"),
            ("from typing import Iterator", 'Iterator = TypeVar("Iterator")'),
            ("key: K, /", "key: K"),
            ("-> int:", "-> Missing:"),
            ("key: C", "key: V"),
            ("def __iter__(self) -> Iterator[V]: ...", ""),
            ("-> T: ...", "-> T: ...\n    def extra(self) -> Missing: ..."),
        ):
            with self.subTest(old=old):
                self.write(provider, source.replace(old, new, 1))
                both(None)
        self.write(provider, source)
        for extra in ("from abc import ABC as Viewable", 'Viewable = TypeVar("Viewable")',
                      "from _typeshed import Missing"):
            self.write(typing, direct + extra + "\n")
            both(None)
        self.write(typing, direct)
        self.write(self.lib / "abc.pyi", LIBRARY["abc.pyi"] + "late: Missing\n")
        both(None)
        self.write(self.lib / "abc.pyi", LIBRARY["abc.pyi"])
        both()

        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "relay: 3.0-\nbridge: 3.0-\n")
        default = '_Input = TypeVar("_Input", contravariant=True, default=int)\n'
        private = source.replace('C = TypeVar("C", contravariant=True)\n', default)
        self.write(provider, private.replace("Protocol[C,", "Protocol[_Input,").replace("key: C", "key: _Input"))
        both(None)
        self.write(provider, source + default)
        both()
        forwarded = source.replace("from typing import Iterator", "from relay import Iterator")
        self.write(provider, forwarded)
        self.write(typing, "from _typeshed import Viewable as Snapshot\n" + direct)
        self.write(self.lib / "relay.pyi", "from bridge import Iterator as Iterator\n")
        iterator = "from typing import Iterator as Iterator\n"
        for bridge in (iterator, "from typing import Iterable as Iterator\n",
                       "from typing import Iterator\n", "from relay import Iterator as Iterator\n",
                       '__all__ = ["Iterator"]\n', iterator):
            self.write(self.lib / "bridge.pyi", bridge)
            both("" if bridge == iterator else None)
        self.write(provider, source)
        self.write(typing, "from _typeshed import Viewable as Snapshot\n" + direct + "class X(Snapshot): ...\n")
        both(None)
        self.write(typing, direct.replace("from _typeshed import IdentityFunction, ",
                                          "from relay import IdentityFunction\nfrom _typeshed import "))
        self.write(self.lib / "relay.pyi", "from bridge import IdentityFunction as IdentityFunction\n")
        valid = "from _typeshed import IdentityFunction as IdentityFunction\n"
        for bridge in (valid, "from relay import IdentityFunction as IdentityFunction\n",
                       '__all__ = ["IdentityFunction"]\n', "from _typeshed import IdentityFunction\n",
                       "from abc import ABC as IdentityFunction\n", valid):
            with self.subTest(bridge=bridge):
                self.write(self.lib / "bridge.pyi", bridge)
                both("" if bridge == valid else None)

    def test_external_annotations(self):
        self.annotation_library()
        for platform in ("linux", "win32"):
            for reverse in (False, True):
                self.check(platform=platform, reverse=reverse)

    def wildcard_library(self):
        self.annotation_library()
        source = self.cwd / self.lib / "_collections_abc.pyi"
        with source.open("a") as stub:
            stub.write('__all__ = ["Mapping", "Sequence", "Callable", "AsyncGenerator"]\n')
        self.write(self.lib / "collections/abc.pyi", """from _collections_abc import *
from _collections_abc import __all__ as __all__
""")

    def test_wildcard_annotations(self):
        self.wildcard_library()
        for platform in ("linux", "win32"):
            for reverse in (False, True):
                self.check(platform=platform, reverse=reverse)

        source = self.cwd / self.lib / "_collections_abc.pyi"
        source.write_text(source.read_text().replace("Sequence as Sequence", "Sequence"))
        self.check(platform="linux")

        # An unrelated chain uses implicit stub exports and a tuple.
        self.write(self.lib / "streams.pyi", "from _io import TextIOWrapper as TextIOWrapper\n")
        self.write(self.lib / "bridge.pyi", 'from streams import *\n__all__ = ("TextIOWrapper",)\n')
        self.write(self.lib / "relay.pyi", "from bridge import *\n")
        system = self.cwd / self.lib / "sys.pyi"
        system.write_text(system.read_text().replace("from io import", "from relay import"))
        with (self.cwd / self.lib / "VERSIONS").open("a") as versions:
            versions.write("bridge: 3.0-\nstreams: 3.0-\nrelay: 3.0-\n")
        self.check(platform="linux")

    def test_wildcard_refusal(self):
        self.wildcard_library()
        self.write(self.lib / "other_api.pyi", "from typing import Sequence as Sequence\n")
        self.write(self.lib / "cycle.pyi", "from collections.abc import *\n")
        self.write(self.lib / "fake.pyi", "class Sequence: ...\n")
        facade = "collections/abc"
        source = "_collections_abc"
        star = "from _collections_abc import *"
        metadata = "from _collections_abc import __all__ as __all__"
        self.check_annotation_mutations([
            *(("sys", "__stdin__", name) for name in (
                "__getattr__", "__getattribute__", "__name__", "__annotations__",
                "__builtins__", "__package__", "__doc__", "__file__",
            )),
            ("sys", "Callable, Sequence", "Callable as __name__, Sequence"),
            ("sys", "Callable, Sequence", "Callable as Callback, Sequence"),
            ("types", "class UnionType: ...", ""),
            ("typing", "class TextIO: ...", "import sys\nclass TextIO: ..."),
            (source, "from typing import AsyncGenerator", "from collections.abc import AsyncGenerator"),
            (source, '"Sequence"', 'b"Sequence"'),
            (source, '"Sequence", "Callable"', '"Sequence"]\n__all__ += ["Callable"'),
            (source, ', "Callable"', ''),
            (source, '"Callable"', '"Absent"'),
            (source, '"Callable"', '"Sequence"'),
            (source, '"Callable"', '"_Callable"'),
            (source, '"Callable"', 'export_name()'),
            (source, '__all__ =', '__all__ = []\n__all__ ='),
            (source, '__all__ =', '__all__ = []\n__all__.append("Bogus")\n__all__ +='),
            (source, '__all__ =', '__all__ = ("Mapping",)\n__all__ +='),
            (source, 'Sequence as Sequence', 'Sequence as Hidden'),
            (source, ', Sequence as Sequence', '\nfrom fake import Sequence as Sequence'),
            (source, '__all__ =', 'def __getattr__(name: str) -> Any: ...\n__all__ ='),
            (source, '__all__ =', 'from typing import Missing as Missing\n__all__ ='),
            (facade, star, "from absent import *"),
            (facade, star, "from cycle import *"),
            (facade, metadata, "from other_api import *"),
            (facade, metadata, "from typing import Sequence as Sequence"),
            (facade, metadata, "from typing import Sequence"),
            (facade, metadata, star),
            (facade, metadata, 'from other_api import __all__ as __all__'),
            (facade, metadata, 'from _collections_abc import __all__ as names'),
            (facade, metadata, 'unused: Missing'),
            ("typing", "Generic[Value, Send]", "Generic[Send, Value]"),
        ])

    def test_provider_export_lists(self):
        self.annotation_library()
        root = self.cwd / self.lib
        types = root / "types.pyi"
        body = types.read_text()
        typing = root / "typing.pyi"
        original = typing.read_text()
        builtins = root / "builtins.pyi"
        plain = builtins.read_text()
        operator = "    def __add__(self, other: list[V]) -> list[V]: ...\n"
        full = plain.replace("class dict(", operator + "class dict(")
        base = '__all__ = ["FrameType", "TracebackType",]\n'
        selected = "import sys\n" + base + '''if sys.version_info >= (3, 12):
    __all__ += ["ModuleType"]
if sys.version_info >= (3, 13):
    __all__ += ["Missing"]
'''
        for platform in ("linux", "win32"):
            for reverse in (False, True):
                def check(label, exports, valid=False, library=plain, provider=original):
                    with self.subTest(label=label, platform=platform, reverse=reverse):
                        types.write_text(exports + body)
                        typing.write_text(provider)
                        builtins.write_text(library)
                        self.check("" if valid else None, platform=platform, reverse=reverse)

                check("types", base, True)
                check("typing", "", True, provider='__all__ = ["Any", "Mapping"]\n' + original)
                check("late missing", base, provider=original + '__all__ = ["Any", "Missing"]\n')
                check("self", '__all__ = ["FrameType", "__all__"]\n')
                check("duplicate", base + base)
                check("dynamic", base + '__all__.append("ModuleType")\n')
                check("opaque", 'from abc import ABC as Alias\n__all__ = ["Alias"]\n')
                check("inactive declaration", 'import sys\n__all__ = ["Absent"]\n'
                      'if sys.version_info >= (3, 13):\n    class Absent: ...\n')
                check("invalid sibling", base + 'class Broken: ...\n')
                check("no operator", selected)
                check("incompatible in-place operator", selected, library=full.replace(
                    operator, operator + "    def __iadd__(self, other: int) -> int: ...\n"))
                check("missing list", base, library=plain[:plain.index("class list(")] + plain[plain.index("class dict("):])
                defaulted = full.replace('K = TypeVar', '_Item = TypeVar("_Item", default=int)\nK = TypeVar')
                check("unused default", selected, True, defaulted)
                check("used default", selected, library=defaulted.replace("other: list[V]", "other: list[_Item]"))
                check("listed default", selected, library=defaulted + '__all__ = ["_Item"]\n')
                check("bad operator", selected, library=full.replace("other: list[V]", "other: int"))
                check("missing selected", selected.replace("ModuleType", "Absent"), library=full)
                check("repeat selected", selected.replace("ModuleType", "FrameType"), library=full)
                check("repaired", selected, True, full, '__all__ = ["Any", "Mapping"]\n' + original)

    def test_listed_provider_needs_grounded_forward(self):
        self.annotation_library()
        root = self.cwd / self.lib
        with (root / "VERSIONS").open("a") as versions:
            versions.write("relay: 3.0-\nbridge: 3.0-\n")
        (root / "io.pyi").write_text('from relay import TextIOWrapper\n__all__ = ["TextIOWrapper"]\n')
        (root / "relay.pyi").write_text("from bridge import TextIOWrapper as TextIOWrapper\n")
        valid = "from _io import TextIOWrapper as TextIOWrapper\n"
        for label, source in (("grounded", valid), ("missing", '__all__ = ["TextIOWrapper"]\n'),
                              ("circular", "from relay import TextIOWrapper as TextIOWrapper\n"),
                              ("repair", valid)):
            (root / "bridge.pyi").write_text(source)
            for platform in ("linux", "win32"):
                for reverse in (False, True):
                    with self.subTest(label=label, platform=platform, reverse=reverse):
                        self.check("" if source == valid else None, platform=platform, reverse=reverse)

    def test_external_annotation_bindings(self):
        self.annotation_library()
        self.annotation_bindings()

    def test_wildcard_bindings(self):
        self.wildcard_library()
        self.annotation_bindings()

    def test_cyclic_annotation_bindings(self):
        self.cyclic_annotations()
        self.annotation_bindings()

    def annotation_bindings(self):
        path = self.cwd / self.lib / "sys.pyi"
        source = path.read_text()
        renamed = source.replace("_object", "RootObject").replace(
            "from io import TextIOWrapper", "from types import FrameType as TextIOWrapper"
        ).replace("__stdin__", "__backup__")
        for name, alias in (("Final", "Frozen"), ("Callable", "Callback"),
                            ("AsyncGenerator", "Stream"), ("MaybeNone", "Nullable"),
                            ("TraceFunction", "Trace"), ("ModuleType", "Module")):
            renamed = re.sub(rf"\b{name}\b", alias, renamed)
            renamed = re.sub(rf"^(from .* import .*?)\b{alias}\b", rf"\g<1>{name} as {alias}",
                             renamed, flags=re.MULTILINE)
        for platform in ("linux", "win32"):
            for reverse in (False, True):
                for valid in (renamed, source.replace("__stdin__: Final[TextIOWrapper | None]",
                                                      "__stream__: TextIOWrapper | None")):
                    path.write_text(valid)
                    self.check(platform=platform, reverse=reverse)
                for invalid in (renamed.replace("__backup__", "__getattr__"),
                                renamed.replace("Stream[Any, Any]", "Stream[Any]"),
                                renamed.replace("str, Module]", "str, ModuleType]")):
                    path.write_text(invalid)
                    self.check(None, platform=platform, reverse=reverse)

    def cyclic_annotations(self):
        self.annotation_library()
        root = self.cwd / self.lib
        for module in ("typing", "types", "builtins", "_typeshed/__init__", "_typeshed/importlib",
                       "os", "io", "_io", "collections/abc", "_collections_abc"):
            path = root / f"{module}.pyi"
            path.write_text("import sys\n" + path.read_text())
        return root

    def test_cyclic_annotations(self):
        root = self.cyclic_annotations()
        system = root / "sys.pyi"
        imports, body = system.read_text().split("version_info:", 1)
        for rows in (imports.splitlines(), list(reversed(imports.splitlines()))):
            system.write_text("\n".join(rows) + "\nversion_info:" + body)
            for platform in ("linux", "win32"):
                for reverse in (False, True):
                    self.check(platform=platform, reverse=reverse)

    def test_independent_return_edges(self):
        self.annotation_library()
        for module, old, new in [
            ("types", "class UnionType: ...", "class UnionType: ...\nimport sys"),
            ("collections/abc", "Callable as Callable", "Callable as Callable\nimport sys"),
        ]:
            path = self.cwd / self.lib / f"{module}.pyi"
            source = path.read_text()
            path.write_text(source.replace(old, new))
            for platform in ("linux", "win32"):
                for reverse in (False, True):
                    self.check(platform=platform, reverse=reverse)
            path.write_text(source)

    def test_selected_annotation_inputs(self):
        root = self.cyclic_annotations()
        path = root / "types.pyi"
        source = path.read_text()
        for selected in ("linux", "win32"):
            guard = f'sys.platform == "{selected}"'
            path.write_text(source.replace("class FrameType: ...",
                                           f"if {guard}:\n    class FrameType: ...\nelse:\n    unused: Missing"))
            for platform in ("linux", "win32"):
                for reverse in (False, True):
                    self.check("" if platform == selected else None, platform=platform, reverse=reverse)

    def test_external_annotation_refusal(self):
        self.annotation_library()
        self.annotation_mutations()

    def test_cyclic_annotation_refusal(self):
        self.cyclic_annotations()
        self.annotation_mutations()

    def annotation_mutations(self):
        changes = [
            ("types", "class FrameType: ...", "FrameType = 0"),
            ("types", "class ModuleType: ...", "class ModuleType: pass\nunused: Missing"),
            ("types", "class UnionType: ...", "import sys"),
            ("types", "class UnionType: ...", ""),
            ("types", "class FrameType: ...", "from sys import FrameType as FrameType"),
            ("types", "class TracebackType: ...", ""),
            ("_typeshed/__init__", "MaybeNone: TypeAlias = Any", "MaybeNone: TypeAlias = MaybeNone"),
            ("_typeshed/__init__", "from os import PathLike", "from missing import PathLike"),
            ("_collections_abc", "from typing import AsyncGenerator", "from collections.abc import AsyncGenerator"),
            ("types", "class TracebackType: ...", "class TracebackType: ...  # type: ignore[misc]"),
            ("io", " as TextIOWrapper", ""),
            ("_io", "class TextIOWrapper: ...", "class TextIOWrapper:\n    hidden: Missing"),
            ("os", "covariant=True", "covariant=False"),
            ("_typeshed/importlib", "(Protocol)", "(object)"),
            ("_typeshed/__init__", "MaybeNone: TypeAlias = Any", "MaybeNone: TypeAlias = int"),
            ("_typeshed/__init__", "PathLike[bytes]", "PathLike[str]"),
            ("_typeshed/__init__", "ExcInfo | tuple", "OptExcInfo | tuple"),
            ("_typeshed/__init__", "FrameType, str, Any", "Missing, str, Any"),
            ("_typeshed/__init__", "TraceFunction | None", "ProfileFunction | None"),
            ("_typeshed/__init__", "TraceFunction: TypeAlias = Callable[[FrameType, str, Any], TraceFunction | None]",
             "TraceFunction: TypeAlias = TraceFunction"),
            ("builtins", "class BaseException: ...", ""),
            ("typing", "class TextIO: ...", "TextIO = 0"),
            ("typing", "Generic[Value, Send]", "Generic[Send, Value]"),
            ("_collections_abc", "Sequence as Sequence", "Sequence"),
            ("collections/abc", "Callable as Callable", "Callable"),
            ("collections/abc", "Callable as Callable", "Callable as Callable\nfrom absent import Unused"),
            ("sys", "from types import", "from counterfeit import"),
            ("sys", "object as _object", "object as _other"),
            ("sys", "from io import TextIOWrapper", "from types import FrameType as Stream"),
            ("sys", "from types import FrameType,", "from types import FrameType as ModuleType,"),
            ("sys", "__stdin__", "__getattr__"),
            ("sys", "__stdin__", "__getattribute__"),
            ("sys", "__stdin__", "__annotations__"),
            ("sys", "__stdin__", "__builtins__"),
            ("sys", "item: _object", "__getattr__: _object"),
            ("sys", "object as _object", "object as __name__"),
            ("sys", "list[Callable[[str]", "list[Callable[[Unknown]"),
            ("sys", "events: AsyncGenerator[Any, Any]", "events: AsyncGenerator[Any]"),
            ("sys", "FrameType]: ...", "Final[FrameType]]: ..."),
            ("sys", "import sys", "import sys\nfrom absent import Unused"),
        ]
        self.write(self.lib / "counterfeit.pyi", (self.cwd / self.lib / "types.pyi").read_text())
        self.check_annotation_mutations(changes)

    def check_annotation_mutations(self, changes):
        self.write("prior.py", 'bad: int = "wrong"\nreveal_type(bad)\n')
        for platform in ("linux", "win32"):
            for order in (("main.py", "other.py"), ("other.py", "main.py")):
                args = (ROOT.parent / "check", "--cli", "--dependency-root", self.lib,
                        "--platform", platform, "prior.py", *order)
                original = self.run_tool(*args)
                self.assertEqual(original[0], 1)
                self.assertIn("error:", original[1])
                self.assertIn("note:", original[1])
                for module, old, new in changes:
                    with self.subTest(platform=platform, order=order, module=module, change=new):
                        path = self.cwd / self.lib / f"{module}.pyi"
                        source = path.read_text()
                        self.assertIn(old, source)
                        try:
                            path.write_text(source.replace(old, new))
                            self.assertEqual(self.run_tool(*args), (3, "", "UNSUPPORTED\n"))
                        finally:
                            path.write_text(source)
                        self.assertEqual(self.run_tool(*args), original)

    def overload_system(self):
        provider = self.special_library().replace("overload = 0\n", "").replace(
            "Key = TypeVar", '''_F = TypeVar("_F", bound=Callable[..., Any])
def overload(func: _F) -> _F: ...
Key = TypeVar''')
        self.write(self.lib / "typing.pyi", provider)
        self.write("main.py", 'from typing import LiteralString\ns: LiteralString = "text"\n')
        return provider, '''from typing import LiteralString, overload
version_info: tuple[int, int]
platform: str
@overload
def intern(string: LiteralString, /) -> LiteralString: ...
@overload
def intern(string: str, /) -> str: ...  # type: ignore[misc]
'''

    def test_overload_filters(self):
        _, system = self.overload_system()
        path = self.lib / "sys.pyi"
        for platform in ("linux", "win32"):
            for code in ("misc", "overload-cannot-match", "assignment,misc"):
                self.write(path, system.replace("misc", code))
                self.check(platform=platform)
            for code in ("", "assignment", "overload-overlap"):
                comment = f"  # type: ignore[{code}]" if code else ""
                self.write(path, system.replace("  # type: ignore[misc]", comment))
                self.check(None, platform=platform)
                rc, out, err = self.run_tool(ROOT.parent / "check", "--cli", "--dependency-root", self.lib,
                                             "--platform", platform, "--explain-interface",
                                             "typing:LiteralString", "main.py", "other.py")
                self.assertEqual((rc, out), (3, ""))
                self.assertIn("overload-cannot-match at row 7", err)
                if os.getenv("VERIFY_MYPY") == "1":
                    expected = ("reduced/stdlib/sys.pyi:7:1: error: Overloaded function signature 2 will never "
                                "be matched: signature 1's parameter type(s) are the same or broader  "
                                "[overload-cannot-match]\n")
                    if code:
                        expected += ('reduced/stdlib/sys.pyi:7:1: note: Error code "overload-cannot-match" '
                                     'not covered by "type: ignore" comment\n')
                    oracle = self.run_tool(MYPY, *FLAGS, "--platform", platform, "--custom-typeshed-dir",
                                           "reduced", "--no-silence-site-packages", "--no-incremental",
                                           "--cache-dir=/dev/null", "main.py", "other.py")
                    self.assertEqual(oracle, (1, expected, ""))

    def test_overload_group_proof(self):
        provider, system = self.overload_system()
        path = self.lib / "sys.pyi"
        prefix, group = system.split("@", 1)
        group = "@" + group.replace("intern", "normalize").replace("string:", "text:")
        first, second = group.split("@overload\n")[1:]
        first = "@overload\n" + first
        second = "@overload\n" + second
        unrelated = second.split("  #")[0].replace(": str,", ": bytes,") + "\n"
        self.write(path, prefix + first + unrelated + second + group.replace("normalize", "convert"))
        self.check(platform="linux")
        self.write(path, prefix + first + second * 7)
        self.check(platform="win32")
        guarded = "import sys\n" + prefix + 'if sys.platform == "linux":\n' + "".join(
            "    " + line for line in group.splitlines(True)) + "else:\n    x: Missing\n"
        self.write(path, guarded)
        self.check(platform="linux")
        self.check(None, platform="win32")
        self.write(path, guarded.replace("ignore[misc]", "ignore[assignment]").replace("x: Missing", "x: str"))
        self.check(None, platform="linux")
        self.check(platform="win32")
        self.write(path, "import sys\n" + prefix + first + 'if sys.platform == "win32":\n    x: str\n' + second)
        self.check(None, platform="linux")
        self.write(path, prefix + first + unrelated)
        self.check(platform="linux")
        self.write(path, prefix + first.replace(": LiteralString,", ": object,") + second)
        self.check(platform="linux")
        for bad in (
            group + "def normalize(x: object) -> str: ...\n",
            "def normalize(x: object) -> str: ...\n" + group,
            group + "def other(x: __Missing) -> int: ...\n",
            group + "def other(__debug__: int) -> str: ...\n",
            first + second.replace("text:", "__debug__:"),
            first + "@other\n" + second, "@other\n" + group,
            group + "def other() -> int: ...  # type: ignore[misc]\n",
            first, first + second * 8, first + unrelated + group, first + "gap: int\n" + second,
            group.replace("[misc]", ""), group.replace("misc", "misc,unknown"),
            group.replace("misc", "misc-extra"), group.replace("str,", "Missing,"),
            group.replace(": str,", ": bytes,"), group.replace("text:", "def:"),
            group + "gap: int\n" + group, group.replace("normalize", "str"),
            group.replace("-> str", "-> Missing"), group.replace(", /", ", *args"),
            group.replace("...", "return text"), group.replace("@overload", "@other"),
            group.replace("  # type: ignore[misc]", "").replace("@overload", "@overload  # type: ignore[misc]"),
            group.replace("  # type: ignore[misc]", "").replace("...\n", "...  # type: ignore[misc]\n", 1),
            first + second.replace(": str,", ": object,").replace("-> str", "-> int"),
            group + "bad: Missing\n", group + "from absent import Something\n",
        ):
            with self.subTest(bad=bad):
                self.write(path, prefix + bad)
                self.check(None, platform="linux")
        for bad in (system.replace(", overload", ""), system.replace("LiteralString, ", ""),
                    system.replace(", overload", "") + "from typing import overload\n",
                    system.replace("LiteralString, overload", "LiteralString, overload as fake")):
            self.write(path, bad)
            self.check(None, platform="linux")
        self.write(self.lib / "typing_extensions.pyi", "from typing import LiteralString as LiteralString\n")
        self.write(path, system.replace("LiteralString, overload", "overload\nfrom typing_extensions import LiteralString"))
        self.check(None, platform="linux")
        self.write(path, system)
        for old, new in (("def overload(func: _F) -> _F: ...", "overload = 0"),
                         ("bound=Callable[..., Any]", "bound=Any"),
                         ("LiteralString: _SpecialForm", "LiteralString = 0")):
            self.write(self.lib / "typing.pyi", provider.replace(old, new))
            self.check(None, platform="linux")

    def test_literal_string_target(self):
        source = self.special_library()
        system = self.literal_system("typing")
        self.write("main.py", '''from typing import LiteralString as Label
s: Label = "ok"
''')
        self.write(self.lib / "sys.pyi", system)
        self.check(platform="linux")
        # A sibling branch is not on LiteralString's dependency path.
        unrelated = source + 'if sys.platform == "win32":\n    Extra: Missing\n'
        self.write(self.lib / "typing.pyi", unrelated)
        for reverse in (False, True):
            self.check(platform="linux", reverse=reverse)
        for change in (
            unrelated.replace('"win32"', '"linux"'),
            "import sys\n" + source.replace("import sys\n", "").replace(
                "Any = object()", 'if sys.platform == "linux":\n    Any = object()'),
            source.replace("    LiteralString: _SpecialForm",
                           '    if sys.platform == "win32":\n        Extra: Missing\n    else:\n        LiteralString: _SpecialForm'),
            source.replace("    LiteralString: _SpecialForm",
                           '    if sys.platform == "win32":\n        Extra: Missing\n    elif sys.version_info >= (3, 11):\n        LiteralString: _SpecialForm'),
        ):
            self.write(self.lib / "typing.pyi", change)
            for reverse in (False, True):
                self.check(None, platform="linux", reverse=reverse)
        self.write(self.lib / "typing.pyi", source)
        self.check(None)
        self.check(None, platform="win32")
        for file, original, mutations in (
            ("sys.pyi", system, (
                system.replace("from typing import LiteralString", ""),
                system.replace("platform: LiteralString", 'if sys.platform == "linux":\n    platform: LiteralString'),
                system.replace("from typing", 'if sys.platform == "linux":\n    from typing'),
                system.replace("labels: list[LiteralString]", "labels: LiteralString[str]"),
            )),
            ("typing.pyi", source, (
                source.replace("LiteralString: _SpecialForm", "LiteralString: _Final"),
                source.replace("LiteralString: _SpecialForm", "LiteralString = 0"),
                source.replace("LiteralString: _SpecialForm", ""),
                source.replace("if sys.version_info >= (3, 11):", 'if sys.platform == "linux":'),
            )),
            ("builtins.pyi", LIBRARY["builtins.pyi"], (LIBRARY["builtins.pyi"].replace("class str: ...", ""),)),
        ):
            for changed in mutations:
                with self.subTest(file=file, changed=changed):
                    self.write(self.lib / file, changed)
                    self.check(None, platform="linux")
            self.write(self.lib / file, original)
        self.check(reverse=True, platform="linux")

    def test_special_identity(self):
        self.special_library()
        self.write("main.py", """from typing import Optional as Literal, Literal as Optional, Final as Const
x: Literal[int] = None
y: Optional[1] = 1
z: Const[str] = "s"
bad: Optional[1] = 2
""")
        self.check('main.py:5:20: error: Incompatible types in assignment (expression has type "Literal[2]", '
                   'variable has type "Literal[1]")  [assignment]\n', platform="linux")

    def test_special_facade(self):
        self.special_library()
        self.write(self.lib / "typing_extensions.pyi", 'from typing import Literal as One\n__all__ = ["One"]\n')
        self.write("main.py", 'from typing_extensions import One as Choice\nx: Choice[1] = 1\n')
        self.check(platform="linux")
        self.write(self.lib / "typing_extensions.pyi", "from typing import Literal as One\n")
        self.check('main.py:1:1: error: Module "typing_extensions" does not explicitly export attribute '
                   '"One"  [attr-defined]\n', platform="linux")

    def test_special_selection(self):
        source = self.special_library()
        self.write("main.py", "from typing import Never\n")
        for inactive in ("Never: _Final", "Never: _SpecialForm", "Never = 0"):
            self.write(self.lib / "typing.pyi", source.replace("Never: Invalid", inactive))
            self.check(platform="linux")
        only_inactive = source.replace("    Never: _SpecialForm\n", "").replace("Never: Invalid", "Never: _SpecialForm")
        self.write(self.lib / "typing.pyi", only_inactive)
        self.check(None, platform="linux")

    def test_special_peers(self):
        self.special_library()
        facade = "from typing import Literal as Literal\n"
        self.write("main.py", "from typing_extensions import Literal as Choice\nx: Choice[1] = 1\n")
        self.write(self.lib / "typing_extensions.pyi", facade)
        self.check(platform="linux")
        for missing in ("import absent\n", "from absent import Missing\n", "from typing import Absent\n"):
            for text in (facade + missing, missing + facade):
                self.write(self.lib / "typing_extensions.pyi", text)
                self.check(None, platform="linux")
        self.write(self.lib / "typing_extensions.pyi", facade)
        self.write("typing.pyi", "Literal: _SpecialForm\n")
        self.check(None, platform="linux")

    def test_special_refusal(self):
        source = self.special_library()
        self.write("main.py", "from typing import Never, Literal\n")
        for old, new in (
            ("_getitem\"", "_other\""), ("parameters: Any", "parameters: str"),
            ("-> object", "-> Any"), ("@final", "@type_check_only"),
            ("_SpecialForm(_Final)", "_SpecialForm(object)"),
            ("def final(value: _T)", "def final(value: Any)"),
            ("import sys", "import sys\nsys = 0"),
            ("Union: _SpecialForm", "Union: _SpecialForm\n_SpecialForm = 0"),
            ("Literal: _SpecialForm", ""),
            ("Literal: _SpecialForm", "Literal = 0"),
            ("Literal: _SpecialForm", "Literal: _Final"),
            ("Literal: _SpecialForm", "Literal = _SpecialForm()"),
            ("Literal: _SpecialForm", "Literal: _SpecialForm  # type: ignore"),
            ("Literal: _SpecialForm", "Invented: _SpecialForm"),
            ("Never: _SpecialForm", "Never: Invalid"),
            ("Never: _SpecialForm", "Future: _SpecialForm"),
            ("3, 11", "3, 13"),
            ("Annotated: _SpecialForm", "Annotated: Missing"),
        ):
            with self.subTest(new=new):
                self.write(self.lib / "typing.pyi", source.replace(old, new))
                self.check(None, platform="linux")
        self.write(self.lib / "typing.pyi", source)
        for expr in ("x = Never()", "x = Never[int]", "x = Never | Literal", "x = Literal.__getitem__(1)",
                     "x: Never[int] = 1", "x: Literal[int] = 1", "Literal = 1"):
            with self.subTest(expr=expr):
                self.write("main.py", f"from typing import Never, Literal\n{expr}\n")
                self.check(None, platform="linux")

    def decorator_library(self):
        source = LIBRARY["typing.pyi"].replace("overload = 0", '''Callable = 0
_Fn = TypeVar("_Fn", bound=Callable[..., Any])
def overload(func: _Fn) -> _Fn: ...
def no_type_check(arg: _Fn) -> _Fn: ...
def override(method: _Fn, /) -> _Fn: ...''')
        self.write(self.lib / "typing.pyi", source)
        self.write(self.lib / "typing_extensions.pyi",
                   "from typing import overload as overload, override as override, no_type_check as no_type_check\n")
        self.write("other.py", "")
        return source

    def test_forwarding_contract(self):
        source = self.decorator_library().replace("def overload", """ParamSpec = 0
_P = ParamSpec("_P")
_R = TypeVar("_R")
def no_type_check_decorator(decorator: Callable[_P, _R]) -> Callable[_P, _R]: ...
def overload""")
        self.write(self.lib / "typing.pyi", source)
        self.write(self.lib / "typing_extensions.pyi",
                   "from typing import no_type_check_decorator as no_type_check_decorator\n")
        for provider in ("typing", "typing_extensions"):
            prefix = f"from {provider} import no_type_check_decorator as wrap\n"
            label = "def label(x: int, /, *, flag: str) -> str: return flag\n"
            self.write("main.py", prefix + label + 's: str = wrap(label)(1, flag="yes")\n')
            self.check()
            self.write("main.py", prefix + label + "g = wrap(decorator=label)\nreveal_type(g)\ng(1, flag=3)\n")
            self.check('main.py:4:13: note: Revealed type is "def (int, *, flag: str) -> str"\n'
                       'main.py:5:11: error: Argument "flag" has incompatible type "int"; expected "str"  [arg-type]\n')
            self.write("main.py", prefix + '@wrap\ndef decorated() -> int: return "wrong"\n')
            self.check(None)
        self.write("main.py", prefix + label + "wrap(label)\n")
        for old, new in (
            ("ParamSpec = 0", "ParamSpec = 1"),
            ('ParamSpec("_P")', 'TypeVar("_P")'),
            ('TypeVar("_R")', 'TypeVar("_R", bound=Callable[..., Any])'),
            ("-> Callable[_P, _R]", "-> Callable[_R, _P]"),
            ("-> Callable[_P, _R]", "-> Callable[_P, _Fn]"),
            ("def no_type_check_decorator", "@overload\ndef no_type_check_decorator"),
        ):
            with self.subTest(change=new):
                self.write(self.lib / "typing.pyi", source.replace(old, new))
                self.check(None)

    def test_decorator_effects(self):
        self.decorator_library()
        for provider in ("typing", "typing_extensions"):
            with self.subTest(provider=provider):
                self.write("main.py", f"""from {provider} import overload as mark
@mark
def f(x: int) -> int: ...
@mark
def f(x: str) -> str: ...
def f(x: object) -> object: return x
reveal_type(f(1))
""")
                self.check('main.py:7:13: note: Revealed type is "int"\n')
                self.write("main.py", f"""from {provider} import override as mark
class Base:
    def read(self) -> int: return 1
class Derived(Base):
    @mark
    def read(self) -> int: return "bad"
""")
                self.check('main.py:6:35: error: Incompatible return value type (got "str", expected "int")  [return-value]\n')
                self.write("main.py", f'from {provider} import no_type_check as mark\nx: int = "bad"\n')
                self.check('main.py:2:10: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n')
        self.write("main.py", """import typing as t
class Base:
    def read(self) -> int: return 1
class Derived(Base):
    @t.override
    def read(self) -> int: return 2
""")
        self.check()

    def test_decorator_contract_refusals(self):
        source = self.decorator_library()
        self.write("main.py", "from typing import no_type_check, overload, override\n")
        self.check()
        for old, new in (
            ("bound=Callable[..., Any]", "bound=Callable[..., int]"),
            ("bound=Callable[..., Any]", "bound=type[object]"),
            ("bound=Callable[..., Any]", "bound=Callable[[int], Any]"),
            ('TypeVar("_Fn"', 'TypeVar("_Different"'),
            ("Callable = 0", "Callable = TypeVar('Callable')"),
            ("Callable = 0", "from other import Callable"),
            ("def no_type_check(arg: _Fn) -> _Fn",
             '_G = TypeVar("_G", bound=Callable[..., Any])\ndef no_type_check(arg: _Fn) -> _G'),
            ("arg: _Fn", "arg: Any"),
            ("arg: _Fn", "arg: _Fn, /"),
            ("func: _Fn", "func: _Fn, /"),
            ("func: _Fn", "__func: _Fn"),
            ("method: _Fn, /", "method: _Fn"),
            ("method: _Fn, /", "*, method: _Fn"),
            ("arg: _Fn", "arg: _Fn = ..."),
            ("def no_type_check", "@overload\ndef no_type_check"),
            ("arg: _Fn) -> _Fn: ...", "arg: _Fn) -> _Fn: return arg"),
            ("arg: _Fn) -> _Fn: ...", "arg: _Fn) -> _Fn: ...  # type: ignore"),
            ("def overload(func: _Fn) -> _Fn: ...", "overload = 0"),
        ):
            with self.subTest(change=new):
                changed = source.replace(old, new)
                self.assertNotEqual(changed, source)
                self.write(self.lib / "typing.pyi", changed)
                self.check(None)

    def test_unsupported_decorator_uses(self):
        self.decorator_library()
        for body in (
            'from typing import no_type_check as skip\n@skip\ndef f() -> int: return "bad"',
            'from typing_extensions import no_type_check\n@no_type_check\nclass C: ...',
            'from typing import override\n@override\ndef f() -> int: return 1',
            'from typing import override\nclass C:\n    @override\n    def f(self) -> int: return 1',
            'from typing import override\nclass B:\n    def f(self) -> int: return 1\nclass C(B):\n    @override\n    def f(self) -> str: return "bad"',
            'from typing import overload\n@overload\ndef f(x: int) -> int: return x',
            'from typing import no_type_check\nreveal_type(no_type_check)',
            'from typing import override\noverride(1)',
        ):
            with self.subTest(body=body):
                self.write("main.py", body + "\n")
                self.check(None)
        self.write(self.lib / "typing_extensions.pyi",
                   'from typing import no_type_check as override\n__all__ = ["override"]\n')
        self.write("main.py", """from typing_extensions import override
class Base:
    def read(self) -> int: return 1
class Child(Base):
    @override
    def read(self) -> int: return 2
""")
        self.check(None)

    def test_ordinary_decorator_names(self):
        self.decorator_library()
        self.write("helper.py", "def override(x: int) -> str: return 'ok'\n")
        self.write("main.py", "from helper import override\nreveal_type(override(1))\n")
        self.check('main.py:2:13: note: Revealed type is "str"\n')
        self.write("main.py", "from helper import override\n@override\ndef f() -> int: return 1\n")
        self.check(None)

    def cast_library(self):
        source = LIBRARY["typing.pyi"].replace("overload = 0", '''Callable = 0
_F = TypeVar("_F", bound=Callable[..., Any])
def overload(func: _F) -> _F: ...''') + '''_T = TypeVar("_T")
@overload
def cast(typ: type[_T], val: Any) -> _T: ...
@overload
def cast(typ: str, val: Any) -> Any: ...
@overload
def cast(typ: object, val: Any) -> Any: ...
'''
        self.write(self.lib / "typing.pyi", source)
        self.write(self.lib / "typing_extensions.pyi", "from typing import cast as cast\n")
        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "proxy: 3.0-\n")
        self.write("other.py", "")
        return source

    def test_cast_callers(self):
        self.cast_library()
        self.write(self.lib / "proxy.pyi", 'from typing import cast as convert\n__all__ = ["convert"]\n')
        for statement, call in (("from typing import cast", "cast"),
                                ("import typing as t", "t.cast"),
                                ("from typing_extensions import cast as as_type", "as_type"),
                                ("import typing_extensions as ext", "ext.cast"),
                                ("from proxy import convert", "convert")):
            with self.subTest(statement=statement):
                self.write("main.py", f'''{statement}
def read(x: int) -> str:
    return "ok"
reveal_type({call}(int, "wrong"))
value: str = {call}("int", read("bad"))
reveal_type({call}(str, {call}(int, 2)))
def narrow(x: object) -> int:
    return {call}(int, x)
''')
                self.check('main.py:4:13: note: Revealed type is "int"\n'
                           'main.py:5:14: error: Incompatible types in assignment (expression has type '
                           '"int", variable has type "str")  [assignment]\n'
                           f'main.py:5:{27 + len(call)}: error: Argument 1 to "read" has incompatible '
                           'type "str"; expected "int"  [arg-type]\n'
                           'main.py:6:13: note: Revealed type is "str"\n')

    def test_cast_binding_identity(self):
        self.cast_library()
        self.write("main.py", 'from proxy import cast\nreveal_type(cast("int", "wrong"))\n')
        self.write(self.lib / "proxy.pyi", "from typing import cast\n")
        self.check('main.py:1:1: error: Module "proxy" does not explicitly export attribute "cast"  [attr-defined]\n'
                   'main.py:2:13: note: Revealed type is "int"\n')
        self.write(self.lib / "proxy.pyi", "def cast(typ: str, val: int) -> bytes: ...\n")
        self.check('main.py:2:13: note: Revealed type is "bytes"\n'
                   'main.py:2:25: error: Argument 2 to "cast" has incompatible type "str"; expected "int"  [arg-type]\n')
        self.write("main.py", 'from typing import cast\nreveal_type(cast(int, unknown))\n')
        self.check('main.py:2:13: note: Revealed type is "int"\n'
                   'main.py:2:23: error: Name "unknown" is not defined  [name-defined]\n')

        self.write("main.py", """def cast(typ: str, val: int) -> str:
    return typ
reveal_type(cast("int", "wrong"))
""")
        self.check('main.py:3:13: note: Revealed type is "str"\n'
                   'main.py:3:25: error: Argument 2 to "cast" has incompatible type "str"; expected "int"  [arg-type]\n')

    def test_cast_missing_peers(self):
        source = self.cast_library()
        private = self.private_declaration("_Mixer")
        self.write("main.py", 'from proxy import cast\nreveal_type(cast(int, "x"))\n')
        for mixed in (False, True):
            self.write(self.lib / "typing.pyi", source + (private if mixed else ""))
            proxy = "from typing import cast as cast\n"
            if mixed:
                proxy += "from typing import _Mixer as Tool\n"
            self.write(self.lib / "proxy.pyi", proxy)
            self.check('main.py:2:13: note: Revealed type is "int"\n')
            for missing in ("import absent\n", "from absent import Missing as Tool2\n"):
                for bad in (missing + proxy, proxy + missing):
                    self.write(self.lib / "proxy.pyi", bad)
                    for reverse in (False, True):
                        self.check(None, reverse=reverse)

    def test_cast_atomic_refusal(self):
        source = self.cast_library()
        self.write("main.py", 'from typing_extensions import cast\nreveal_type(cast(int, "x"))\n')
        expected = 'main.py:2:13: note: Revealed type is "int"\n'
        self.check(expected)
        self.write(self.lib / "proxy.pyi", "from typing_extensions import cast as cast\n")
        self.write("main.py", 'from proxy import cast\nreveal_type(cast(int, "x"))\n')
        self.check(expected)
        for old, new in (
            ('_T = TypeVar("_T")', '_T = TypeVar("_T", covariant=True)'),
            ("bound=Callable[..., Any]", "bound=type"),
            ("def overload(func: _F) -> _F: ...", "overload = 0"),
            ("def overload(func: _F) -> _F", "def overload(func: _F) -> Any"),
            ("Callable = 0", ""),
            ("type[_T]", "type[Other]"),
            ("val: Any) -> _T", "val: Any) -> Any"),
            ("@overload\ndef cast(typ: str", "def cast(typ: str"),
            ("typ: str, val: Any", "typ: str, val: int"),
            ("typ: object, val: Any) -> Any", "typ: object, val: Any) -> str"),
            ("@overload\ndef cast(typ: object, val: Any) -> Any: ...", ""),
            ("def cast(typ: str, val: Any) -> Any: ...", "def cast(typ: str, val: Any) -> Any: ...  # type: ignore"),
        ):
            with self.subTest(old=old):
                self.assertIn(old, source)
                self.write(self.lib / "typing.pyi", source.replace(old, new, 1))
                self.check(None)
        self.write(self.lib / "typing.pyi", source + "@overload\ndef cast(typ: int, val: Any) -> Any: ...\n")
        self.check(None)
        self.write(self.lib / "typing.pyi", source.replace("_T", "_Result"))
        self.check(expected)
        self.write(self.lib / "typing_extensions.pyi", "from typing import cast as cast\nfrom absent import Missing\n")
        self.check(None)
        self.write(self.lib / "typing_extensions.pyi", "from typing import cast as cast\n")
        self.check(expected)
        for args in ("Missing, 1", "int", "int, 2, 3", "int, bad()"):
            self.write("main.py", f"from typing import cast\nreveal_type(cast({args}))\n")
            self.check(None)

    def private_declaration(self, name):
        return """_FT = TypeVar("_FT", bound=Callable[..., Any] | type)
def type_check_only(func_or_cls: _FT) -> _FT: ...
@type_check_only
class _Alias:
    def __getitem__(self, typeargs: Any) -> Any: ...
""".replace("_Alias", name)

    def test_type_only_data_protocol(self):
        typing = self.special_library() + self.private_declaration("_Alias")
        self.write(self.lib / "typing.pyi", typing)
        self.write(self.lib / "types.pyi", "class TracebackType: ...\nclass UnionType: ...\n")
        path = self.lib / "sys.pyi"
        source = """import sys
from typing import Any, Callable, Protocol, type_check_only
from builtins import object as _object
from types import TracebackType
version_info: tuple[int, int]
platform: str
@type_check_only
class Event(Protocol):
    code: int
    trace: TracebackType | None
    message: str | None
    object: _object
notify: Callable[[Event], Any]
def dispatch(item: Event, /) -> Any: ...
"""
        builtin = self.lib / "builtins.pyi"
        classes = LIBRARY["builtins.pyi"] + "class BaseException: ...\n"
        self.write(builtin, classes)
        actual = source.split("@type_check_only")[0] + """@type_check_only
class UnraisableHookArgs(Protocol):
    exc_type: type[BaseException]
    exc_value: BaseException | None
    exc_traceback: TracebackType | None
    err_msg: str | None
    object: _object

unraisablehook: Callable[[UnraisableHookArgs], Any]

def __unraisablehook__(unraisable: UnraisableHookArgs, /) -> Any: ...
def addaudithook(hook: Callable[[str, tuple[Any, ...]], Any]) -> None: ...
"""
        renamed = (source.replace("Event", "Payload").replace("code", "status")
                   .replace("Protocol, type_check_only", "Protocol as Base, type_check_only as marker")
                   .replace("(Protocol)", "(Base)").replace("@type_check_only", "@marker"))
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(stub, expected=""):
                    self.write(path, stub)
                    self.check(expected, platform=target, reverse=reverse)

                check(source)
                check(actual)
                for bad in ("type[Missing]", "type[Any]", "type[TracebackType, int]"):
                    check(actual.replace("type[BaseException]", bad), None)
                for old in ("BaseException | None", "TracebackType | None", "str | None", "object: _object",
                            "[UnraisableHookArgs]", "unraisable: UnraisableHookArgs", "tuple[Any, ...]"):
                    check(actual.replace(old, "Missing"), None)
                for path_bad, good, missing in (
                    (builtin, classes, LIBRARY["builtins.pyi"]),
                    (self.lib / "types.pyi", "class TracebackType: ...\nclass UnionType: ...\n",
                     "class UnionType: ...\n"),
                ):
                    self.write(path_bad, missing)
                    check(actual, None)
                    self.write(path_bad, good)
                    check(actual)
                for use in ("import sys\nsys.__unraisablehook__(1)\n",
                            "from sys import UnraisableHookArgs\nx = UnraisableHookArgs()\n"):
                    self.write("main.py", use)
                    check(actual, None)
                self.write("main.py", CLIENTS["main.py"])
                check(renamed)
                for broken in (
                    source.replace("@type_check_only", "@missing"),
                    source.replace("(Protocol)", "(Any)"),
                    source.replace("code: int", "code: Missing"),
                    source.replace("object: _object", "object: object"),
                    source.replace("object: _object", "object: Missing"),
                    source.replace("message:", "code:"),
                    source.replace("code: int", "code: int = 1"),
                    source.replace("code: int", "def read(self) -> int: ..."),
                    source.replace("[Event]", "[Missing]"),
                    source.replace("item: Event", "item: Event[int]"),
                    source + "late: Missing\n",
                ):
                    check(broken, None)
                for broken in (typing.replace("Protocol: _SpecialForm", "Protocol = 0"),
                               typing.replace("-> _FT", "-> Any")):
                    self.write(self.lib / "typing.pyi", broken)
                    check(source, None)
                self.write(self.lib / "typing.pyi", typing)
                check(source)

    def private_library(self, name="_Alias"):
        src = LIBRARY["typing.pyi"] + "Callable = 0\n" + self.private_declaration(name)
        self.write(self.lib / "typing.pyi", src)
        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "proxy: 3.0-\n")
        self.write("other.py", "")
        return src

    @unittest.skipUnless(os.getenv("VERIFY_MYPY") == "1", "requires pinned mypy")
    def test_reduced_wheel_members(self):
        # Exact class/decorator declarations; the surrounding library is reduced.
        import ast
        import mypy

        self.assertEqual(version("mypy"), "1.20.2")
        stub = (Path(mypy.__file__).parent / "typeshed/stdlib/typing.pyi").read_text()
        rows = stub.splitlines(keepends=True)
        declarations = {}
        for node in ast.parse(stub).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                name = node.name
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
            else:
                continue
            if name in {"_Final", "final", "_SpecialForm", "_T"}:
                start = node.decorator_list[0] if getattr(node, "decorator_list", []) else node
                declarations[name] = "".join(rows[start.lineno - 1:node.end_lineno])
        self.assertEqual(len(declarations), 4)
        self.write(self.lib / "typing.pyi", LIBRARY["typing.pyi"] + "import sys\n" + "".join(declarations.values()))
        self.write("other.py", "")
        self.write("main.py", """from typing import _SpecialForm as Token
t = Token()
reveal_type(t[int])
reveal_type(t | t)
reveal_type(t.__ror__(3))
reveal_type(t.__getitem__(1))
x: int = t[int]
""")
        self.check('main.py:3:13: note: Revealed type is "typing._SpecialForm"\n'
                   'main.py:4:13: note: Revealed type is "typing._SpecialForm"\n'
                   'main.py:5:13: note: Revealed type is "typing._SpecialForm"\n'
                   'main.py:6:13: note: Revealed type is "object"\n'
                   'main.py:7:10: error: Incompatible types in assignment (expression has type '
                   '"<typing special form>", variable has type "int")  [assignment]\n', platform="linux")

    def test_private_named_members(self):
        source = self.private_library().replace(
            "    def __getitem__(self, typeargs: Any) -> Any: ...",
            "    def size(self) -> int: ...\n"
            "    def paint(self, label: str, count: int) -> bytes: ...",
        ).replace("_Alias", "_Palette")
        self.write(self.lib / "typing.pyi", source)
        self.write(self.lib / "proxy.pyi", "from typing import _Palette as Color\ndef palette() -> Color: ...\n")
        self.write("main.py", """from proxy import palette
p = palette()
reveal_type(p.size())
reveal_type(p.paint("red", 2))
""")
        notes = ('main.py:3:13: note: Revealed type is "int"\n'
                 'main.py:4:13: note: Revealed type is "bytes"\n')
        self.check(notes)
        self.write(self.lib / "typing.pyi", source.replace("-> bytes", "-> str"))
        self.check(notes.replace("bytes", "str"))
        for change in ("-> Missing", "-> list[str]"):
            self.write(self.lib / "typing.pyi", source.replace("-> bytes", change))
            self.check(None)
        self.write(self.lib / "typing.pyi", source.replace("def paint", "def renamed"))
        self.check(None)
        self.write(self.lib / "typing.pyi", source)
        self.check(notes)

        proxy = self.lib / "proxy.pyi"
        original = (self.cwd / proxy).read_text()
        self.write(proxy, original + "from absent import Missing\n")
        for reverse in (False, True):
            self.check(None, reverse=reverse)
        self.write(proxy, original)
        self.check(notes)
        self.write("main.py", """from proxy import palette
p = palette()
p.paint(1, "x")
p.paint("a")
p.paint("a", 1, 2)
""")
        self.check("""main.py:3:9: error: Argument 1 to "paint" of "_Palette" has incompatible type "int"; expected "str"  [arg-type]
main.py:3:12: error: Argument 2 to "paint" of "_Palette" has incompatible type "str"; expected "int"  [arg-type]
main.py:4:1: error: Missing positional argument "count" in call to "paint" of "_Palette"  [call-arg]
main.py:5:1: error: Too many arguments for "paint" of "_Palette"  [call-arg]
""")

    def test_private_operator_contract(self):
        source = self.private_library() + '''import sys
class _Anchor:
    __slots__ = ("__weakref__",)
def final(value: _V) -> _V: ...
@final
class _Expr(_Anchor):
    __slots__ = ("_tag", "_payload")
    def lookup(self, tag: int) -> str: ...
    def __getitem__(self, key: Any) -> object: ...
    if sys.version_info >= (3, 11):
        def __ror__(self, operand: Any) -> _Expr: ...
        def __or__(self, operand: Any) -> _Expr: ...
_V = TypeVar("_V")
'''
        self.write(self.lib / "typing.pyi", source)
        self.write(self.lib / "proxy.pyi", "from typing import _Expr as Node\ndef get() -> Node: ...\n")
        prefix = "from proxy import get\na = get()\n"
        self.write("main.py", prefix + '''reveal_type(a[int])
reveal_type(a | 3)
reveal_type(a.__ror__(1))
reveal_type(a.lookup(1))
''')
        notes = ('main.py:3:13: note: Revealed type is "object"\n'
                 'main.py:4:13: note: Revealed type is "typing._Expr"\n'
                 'main.py:5:13: note: Revealed type is "typing._Expr"\n'
                 'main.py:6:13: note: Revealed type is "str"\n')
        self.check(notes, platform="linux")
        for old, new in (
            ("_Anchor):", "_Unknown):"), ("__weakref__", "_field"),
            ("_payload", "_tag"), ("_payload", "_field-name"),
            ("@final", "@other"), ("value: _V", "value: Any"),
            ('TypeVar("_V")', 'TypeVar("_V", covariant=True)'),
            ("key: Any", "key: str"), ("-> object", "-> Any"),
            ("def __ror__", "def __or__"), ("operand: Any", "operand: str"),
            ("-> _Expr", "-> _Anchor"), ("3, 11", "3, 13"),
            ("import sys", ""), ("sys.version_info", "sys.unknown"),
            ("    def __getitem__(self, key: Any) -> object: ...", ""),
            ("        def __or__(self, operand: Any) -> _Expr: ...", ""),
            ("-> str: ...", "-> str: ...  # type: ignore"),
            ("-> str: ...", "-> str: ...\n    extra: Missing"),
        ):
            with self.subTest(change=(old, new)):
                self.assertIn(old, source)
                self.write(self.lib / "typing.pyi", source.replace(old, new))
                self.check(None, platform="linux")
        self.write(self.lib / "typing.pyi", source)
        self.check(notes, reverse=True)
        self.write("main.py", prefix + 'a.lookup("wrong")\nx: int = a[int]\na.__or__()\n')
        self.check('main.py:3:10: error: Argument 1 to "lookup" of "_Expr" has incompatible type "str"; expected "int"  [arg-type]\n'
                   'main.py:4:10: error: Incompatible types in assignment (expression has type "object", variable has type "int")  [assignment]\n'
                   'main.py:5:1: error: Too few arguments for "__or__" of "_Expr"  [call-arg]\n')
        for caller in ("a.missing(0)", "a | unknown", "a.lookup(*args)", "a._tag"):
            self.write("main.py", prefix + "reveal_type(a)\n" + caller + "\n")
            self.check(None)

    def test_private_value(self):
        self.private_library()
        self.write(self.lib / "proxy.pyi", "from typing import _Alias\nOrderedDict = _Alias()\n")
        self.write("main.py", """from typing import _Alias as Token
from proxy import OrderedDict
def identity(x: Token) -> Token:
    return x
a = identity(Token())
reveal_type(a)
reveal_type(a[int])
reveal_type(OrderedDict)
reveal_type(OrderedDict[str, int])
""")
        self.check('main.py:6:13: note: Revealed type is "typing._Alias"\n'
                   'main.py:7:13: note: Revealed type is "Any"\n'
                   'main.py:8:13: note: Revealed type is "typing._Alias"\n'
                   'main.py:9:13: note: Revealed type is "Any"\n')
        self.write("main.py", "from proxy import OrderedDict\nx: OrderedDict[str, int]\n")
        self.check(None)
        if os.getenv("VERIFY_MYPY") == "1":
            result = self.run_tool(MYPY, *FLAGS, "--custom-typeshed-dir", "reduced",
                                   "--no-incremental", "--cache-dir=/dev/null", "main.py")
            self.assertEqual(result[0], 1)
            self.assertIn('Variable "proxy.OrderedDict" is not valid as a type  [valid-type]', result[1])

    def test_private_visibility(self):
        self.private_library("_Factory")
        self.write("main.py", "from proxy import _Factory\nreveal_type(_Factory())\n")
        note = 'main.py:2:13: note: Revealed type is "typing._Factory"\n'
        for binding in ("_Factory", "_Factory as _Factory"):
            self.write(self.lib / "proxy.pyi", f"from typing import {binding}\n")
            error = ('main.py:1:1: error: Module "proxy" does not explicitly export '
                     'attribute "_Factory"  [attr-defined]\n' if binding == "_Factory" else "")
            self.check(error + note)
        self.write(self.lib / "proxy.pyi", '''import sys
if sys.version_info >= (3, 13):
    from absent import _Factory
else:
    from typing import _Factory
__all__ = ["_Factory"]
''')
        self.check(note)

    def test_private_cycle(self):
        self.private_library("_Factory")
        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "peer: 3.0-\n")
        self.write(self.lib / "proxy.pyi", """from typing import _Factory as Local
from peer import Peer
class Node:
    peer: Peer
    factory: Local
""")
        peer = self.lib / "peer.pyi"
        src = """from proxy import Node
class Peer:
    node: Node
"""
        self.write(peer, src)
        self.write("main.py", "from proxy import Node\nn: Node\nreveal_type(n.factory)\n")
        self.write("other.py", "from peer import Peer\np: Peer\n")
        note = 'main.py:3:13: note: Revealed type is "typing._Factory"\n'
        for reverse in (False, True):
            self.check(note, reverse=reverse)
            self.write(peer, src.replace("node: Node", "node: Missing"))
            self.check(None, reverse=reverse)
            (self.cwd / peer).unlink()
            self.check(None, reverse=reverse)
            self.write(peer, src)
            self.check(note, reverse=reverse)

    def test_private_closed_proof(self):
        original = self.private_library()
        self.write("main.py", "from proxy import make\nvalue = make()\n")
        proxy = "from typing import _Alias as T\ndef make() -> T: ...\n"
        self.write(self.lib / "proxy.pyi", proxy)
        self.check()
        for old, new in (
            ("-> Any: ...", "-> bytes: ..."), ("typeargs: Any", "typeargs: int"),
            ("@type_check_only", "@unknown"), ("-> _FT", "-> Any"),
            (" | type", ""), ("class _Alias:", "class _Alias: ..."),
            ("class _Alias:", "class _Missing:"), ("@type_check_only", ""),
            ("Callable = 0", "Callable = 1"), ("Any = object()", "Any = 0"),
        ):
            with self.subTest(change=(old, new)):
                self.write(self.lib / "typing.pyi", original.replace(old, new))
                self.check(None)
        self.write(self.lib / "typing.pyi", original)
        for name, change in (("typing.pyi", "    extra: int\n"), ("typing.pyi", "extra = 1\n"),
                             ("abc.pyi", "class Unknown: ...\n"), ("proxy.pyi", "class T: ...\n"),
                             ("proxy.pyi", "def unrelated() -> Missing: ...\n")):
            path = self.cwd / self.lib / name
            source = path.read_text()
            path.write_text(source + change)
            self.check(None)
            path.write_text(source)
        for name in ("typing", "abc", "builtins", "proxy"):
            path = self.cwd / self.lib / f"{name}.pyi"
            source = path.read_text()
            path.unlink()
            self.check(None)
            path.write_text(source)
        self.check()
        self.write("main.py", "from typing_extensions import OrderedDict\n")
        for rhs in ("_Alias()", 'b"changed"'):
            self.write(self.lib / "typing_extensions.pyi", f"from typing import _Alias\nOrderedDict = {rhs}\n")
            self.check(None)

    def test_independent_builtin_operators(self):
        src = "import sys\n" + LIBRARY["builtins.pyi"]
        branch = "if sys.version_info >= (3, 13):\n    from missing import Future\n"
        for reverse in (False, True):
            self.write(self.lib / "builtins.pyi", src + branch)
            self.check(reverse=reverse)
            for changed in (
                src.replace("class str: ...", "if sys.version_info >= (3, 12):\n    class str: ..."),
                src.replace('V = TypeVar("V")', 'if sys.version_info >= (3, 12):\n    V = TypeVar("V")'),
                src.replace("__ge__", "__gt__"),
                src.replace("def __eq__", "if sys.version_info >= (3, 12):\n        def __eq__"),
                src.replace("def __eq__(self, other: object) -> bool", "def __eq__(self, other: object) -> int"),
                src + branch.replace("13", "12").replace("from missing import Future", "unrelated: int"),
                src + "tuple: int\n",
            ):
                self.write(self.lib / "builtins.pyi", changed + branch)
                self.check(None, reverse=reverse)

    def test_both_directions(self):
        for reverse in (False, True):
            self.check(reverse=reverse)
        self.write("main.py", CLIENTS["main.py"].replace("fetch(1)", 'fetch("bad")'))
        self.check('main.py:3:11: error: Argument 1 to "fetch" has incompatible type "str"; '
                   'expected "int"  [arg-type]\n')
        self.write("main.py", CLIENTS["main.py"])
        self.write("other.py", CLIENTS["other.py"].replace("Mapping[str, int]", "Mapping[str, str]"))
        self.check('other.py:8:24: error: Incompatible types in assignment (expression has type '
                   '"Mapping[str, int]", variable has type "Mapping[str, str]")  [assignment]\n',
                   reverse=True)

    def test_renamed_slots_and_selected_facade(self):
        self.write(self.lib / "typing.pyi", LIBRARY["typing.pyi"].replace("Value", "Element"))
        self.write(self.lib / "collections/abc.pyi", """import sys
if sys.version_info < (3, 11):
    from legacy import Mapping as Mapping
elif sys.version_info == (3, 12):
    from typing import Mapping as Mapping
else:
    from future import Mapping as Mapping
""")
        self.write("left.pyi", '__all__ = ["Left", "fetch"]\n' + CLIENTS["left.pyi"])
        self.check()

    def test_relative_submodule_provider(self):
        (self.cwd / self.lib / "sys.pyi").unlink()
        package = self.lib / "sys"
        init = package / "__init__.pyi"
        source = '''import sys
version_info: tuple[int, int]
platform: str
if sys.version_info >= (3, 12):
    if sys.platform == "linux":
        from . import _monitoring
    else:
        from . import _observer
'''
        peer = "import sys\nfrom typing import Sequence as Sequence\n"
        for target, name in (("linux", "_monitoring"), ("win32", "_observer")):
            child = package / f"{name}.pyi"
            self.write(init, source)
            # Neither a top-level namesake nor the inactive sibling is the provider.
            self.write(self.lib / f"{name}.pyi", "")
            for sibling in ("_monitoring", "_observer"):
                self.write(package / f"{sibling}.pyi", "bad: Unknown\n")
            for reverse in (False, True):
                with self.subTest(target=target, reverse=reverse):
                    def refuse():
                        self.check(None, platform=target, reverse=reverse)

                    self.write(child, peer)
                    self.check(platform=target, reverse=reverse)
                    (self.cwd / child).unlink()
                    refuse()
                    self.write(child, peer + "bad: Unknown\n")
                    refuse()
                    self.write(child, "from typing import Missing as Missing\n")
                    refuse()
                    self.write(child, peer)
                    self.write(package / name / "__init__.pyi", "")
                    refuse()
                    (self.cwd / package / name / "__init__.pyi").unlink()
                    self.write(init, source.replace("from . import", "from .. import"))
                    refuse()
                    self.write(init, source + f"monitoring = {name}\n")
                    self.check(platform=target, reverse=reverse)
                    self.write(init, source)
                    self.check(platform=target, reverse=reverse)

    def test_selected_value_aliases(self):
        (self.cwd / self.lib / "sys.pyi").unlink()
        package = self.lib / "sys"
        init = package / "__init__.pyi"
        child = package / "_events.pyi"
        peer = "import sys\nfrom typing import Sequence as Sequence\n"
        head = "import sys\nversion_info: tuple[int, int]\nplatform: str\n"
        callback = "def notify(value: int, /) -> str: ...\n"
        hook = "__original__ = notify\n"
        module = "if sys.version_info >= (3, 12):\n    from . import _events\n    events = _events\n"
        good = head + callback + hook + module
        self.write("bad_client.py", 'bad: int = "wrong"\nreveal_type(bad)\n')
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(expected=""):
                    self.check(expected, platform=target, reverse=reverse)

                self.write(init, good)
                self.write(child, peer)
                check()
                for changed in (
                    head + hook + callback, head + "notify: int\n" + hook,
                    good.replace("value: int", "value: Unknown"),
                    good.replace("from . import", "from typing import"),
                    good.replace("from . import _events", "from typing import Any as _events"),
                    good.replace("from . import _events", "from typing import Sequence as _events"),
                    good.replace("events = _events", "events = sys"),
                    good + "field: events\n", good + "field: __original__\n",
                    good + "copy = notify(1)\n", good + "copy = events.Sequence\n",
                    good + "__getattr__ = notify\n", good + "late: Missing\n",
                ):
                    with self.subTest(changed=changed, platform=target, reverse=reverse):
                        self.write(init, changed)
                        check(None)
                self.write(init, good)
                for broken in (peer + "bad: Unknown\n", "from typing import Missing as Missing\n",
                               "from sys._events import Sequence as Sequence\n"):
                    self.write(child, broken)
                    check(None)
                self.write(child, peer)
                for name, origin in (("__original__", "sys:notify"), ("events", "module:sys._events")):
                    self.write("use.py", f"from sys import {name}\n")
                    args = (ROOT.parent / "check", "--cli", "--platform", target,
                            "--dependency-root", self.lib)
                    self.assertEqual(self.run_tool(*args, "bad_client.py", "use.py"), (3, "", "UNSUPPORTED\n"))
                    slot = f"sys:{name}"
                    code, out, err = self.run_tool(*args, "--explain-interface", slot, "use.py")
                    self.assertEqual((code, out), (3, ""))
                    self.assertIn(f"{slot} -> {origin}", err)
                check()

    def test_compound_provider_guards(self):
        system = LIBRARY["sys.pyi"] + "platform: str\n"
        self.write(self.lib / "sys.pyi", system)
        provider = self.lib / "collections/abc.pyi"
        good = "from typing import Mapping as Mapping, Sequence as Sequence"
        bad = "from future import Mapping as Mapping"

        def branch(condition, yes=bad, no=good):
            self.write(provider, f"import sys\nif {condition}:\n    {yes}\nelse:\n    {no}\n")

        # Mirror both outcomes: a selected missing dependency must refuse
        # atomically, while the same inactive import must not enter the graph.
        for condition, linux, windows in (
            ('sys.platform == "darwin" and sys.version_info >= (3, 12)', False, False),
            ('sys.platform == "linux" and sys.version_info >= (3, 12)', True, False),
            ('sys.platform == "win32" and sys.version_info >= (3, 12)', False, True),
            ('sys.platform == "linux" or sys.platform == "win32" and sys.version_info >= (3, 13)', True, False),
            ('(sys.platform == "linux" or sys.platform == "win32") and sys.version_info >= (3, 13)', False, False),
        ):
            for target, selected in (("linux", linux), ("win32", windows)):
                with self.subTest(condition=condition, target=target):
                    yes, no = (good, bad) if selected else (bad, good)
                    branch(condition, no, yes)
                    self.check(None, platform=target, reverse=True)
                    if os.getenv("VERIFY_MYPY") == "1":
                        oracle = self.run_tool(MYPY, *FLAGS, "--platform", target, "--custom-typeshed-dir",
                                               "reduced", "--no-silence-site-packages", "--no-incremental",
                                               "--cache-dir=/dev/null", "main.py", "other.py")
                        self.assertEqual((oracle[0], oracle[2]), (1, ""))
                        row = 3 if selected else 5
                        self.assertIn(f"{provider}:{row}:1: error:", oracle[1])
                        self.assertIn("  [import-not-found]", oracle[1])
                    branch(condition, yes, no)
                    self.check(platform=target)

        for condition in (
            'sys.version_info >= (3, 13) and sys.platform != "win32"',
            'sys.version_info >= (3, 12) or sys.platform.startswith("lin")',
            'sys.platform == "linux" and unknown',
            'sys.platform == "linux" or sys.version_info >= (3, 12, 1)',
        ):
            branch(condition, good, good)
            self.check(None, platform="linux")

        branch('sys.version_info >= (3, 13) and sys.platform == "win32"')
        self.check(None)
        for invalid in (LIBRARY["sys.pyi"], system + "platform: str\n", system + "late: Missing\n"):
            self.write(self.lib / "sys.pyi", invalid)
            self.check(None, platform="linux", reverse=True)
            self.write(self.lib / "sys.pyi", system)
            self.check(platform="linux")

        self.write(provider, LIBRARY["collections/abc.pyi"])
        guarded = '''import sys
if sys.platform != "win32" and sys.version_info >= (3, 12):
    abiflags: str
else:
    windows: int
'''
        self.write(self.lib / "sys.pyi", guarded + system)
        for target in ("linux", "win32"):
            self.check(None, platform=target)
        self.write(self.lib / "builtins.pyi", LIBRARY["builtins.pyi"].replace(
            "class object:", "class object:\n    def __ne__(self, other: object) -> bool: ..."))
        for target in ("linux", "win32"):
            self.check(platform=target)
        self.write(self.lib / "sys.pyi", guarded.replace("abiflags: str", "platform: str") + LIBRARY["sys.pyi"])
        self.check(None, platform="linux")

    def test_platform_inequality(self):
        system = '''import sys
if sys.platform != "win32":
    abiflags: str
else:
    windows: int
version_info: tuple[int, int]
platform: str
'''
        path = self.lib / "builtins.pyi"
        base = LIBRARY["builtins.pyi"]
        method = "    def __ne__(self, other: object) -> bool: ..."
        inherited = base.replace("class object:", "class object:\n" + method)
        direct = base.replace("class str: ...", "class str:\n" + method.replace("other: object", "value: object, /"))
        left = CLIENTS["left.pyi"] + '''if sys.platform != "win32":
    def result() -> str: ...
else:
    def result() -> int: ...
'''
        self.write("left.pyi", left)
        self.write("main.py", "from left import result\nreveal_type(result())\n")
        self.write(self.lib / "sys.pyi", system)
        for source in (direct, inherited):
            self.write(path, source)
            self.check(None)
            for target, result in (("linux", "str"), ("win32", "int")):
                self.check(f'main.py:2:13: note: Revealed type is "{result}"\n', platform=target)

        def refuse(code=None, reverse=False):
            self.check(None, platform="linux", reverse=reverse)
            if code and os.getenv("VERIFY_MYPY") == "1":
                oracle = self.run_tool(MYPY, *FLAGS, "--platform", "linux", "--custom-typeshed-dir", "reduced",
                                       "--no-silence-site-packages", "--no-incremental", "--cache-dir=/dev/null",
                                       "main.py", "other.py")
                self.assertEqual((oracle[0], oracle[2]), (1, ""))
                self.assertIn(f"  [{code}]\n", oracle[1])

        for invalid, code in (
            (base, "operator"),
            (inherited.replace("__ne__", "__lt__"), "operator"),
            (inherited.replace("other: object", "other: int", 1), "operator"),
            # Even if mypy permits a truthy result, we require bool.
            (inherited.replace("-> bool", "-> int", 1), None),
            (inherited.replace(method, method + "\n" + method), "no-redef"),
            (inherited.replace(method, "    @staticmethod\n" + method), None),
            (inherited.replace(method, method + "  # type: ignore[misc]"), None),
            (inherited.replace(method, '    if sys.platform != "win32":\n    ' + method), None),
            (inherited.replace("class str: ...", "class str:\n    __ne__: int"), "operator"),
            (inherited.replace("class str: ...", "class str:\n" + method.replace("object", "int")), "override"),
            (direct.replace("value: object", "value: int"), "operator"),
            (direct + "class bool: ...\n", None),
        ):
            with self.subTest(mutation=invalid):
                self.write(path, invalid)
                refuse(code)
        self.write(path, inherited)
        for condition in ('sys.platform.startswith("win")', 'sys.version_info != (3, 12)'):
            self.write("left.pyi", left.replace('sys.platform != "win32"', condition))
            self.check(None, platform="linux")
        self.write("left.pyi", left)
        for late, code in (("sys: int", "no-redef"), ("platform: str", "no-redef"), ("late: Missing", "name-defined")):
            self.write(self.lib / "sys.pyi", system + late + "\n")
            refuse(code, reverse=True)
        self.special_library()
        self.write(self.lib / "sys.pyi", self.literal_system("typing").replace('== "linux"', '!= "win32"'))
        self.check('main.py:2:13: note: Revealed type is "str"\n', platform="linux")

    def test_platform_requires_proved_member_and_target(self):
        guard = "sys.version_info >= (3, 12)"
        left = CLIENTS["left.pyi"].replace(guard, 'sys.platform == "linux"')
        self.write("left.pyi", left)
        self.check(None, platform="linux")
        system = LIBRARY["sys.pyi"] + "platform: str\n"
        self.write(self.lib / "sys.pyi", system)
        self.write(self.lib / "collections/abc.pyi", LIBRARY["collections/abc.pyi"].replace(
            "sys.version_info >= (3, 13)", 'sys.platform == "win32"'))
        self.check(None)
        self.check(None, platform="win32")
        self.check(platform="linux")
        for condition in ('sys.platform != "win32"', 'sys.platform.startswith("lin")'):
            self.write("left.pyi", CLIENTS["left.pyi"].replace(guard, condition))
            self.check(None, platform="linux")
            if os.getenv("VERIFY_MYPY") == "1":
                oracle = self.run_tool(MYPY, *FLAGS, "--platform", "linux", "--custom-typeshed-dir", "reduced",
                                       "--no-silence-site-packages", "--no-incremental", "--cache-dir=/dev/null",
                                       "main.py", "other.py")
                message = ('Unsupported left operand type for != ("str")  [operator]' if "!=" in condition
                           else '"str" has no attribute "startswith"  [attr-defined]')
                self.assertEqual(oracle, (1, f"left.pyi:4:4: error: {message}\n", ""))
        self.write("left.pyi", left)
        for invalid in (system.replace("str", "int"), system + "platform: str\n"):
            self.write(self.lib / "sys.pyi", invalid)
            self.check(None, platform="linux")

    def test_tuple_version_provider(self):
        path = self.lib / "sys.pyi"
        record = """class _Record(tuple[int, int, int, str, int]):
    major: int
    minor: int
    micro: int
    releaselevel: str
    serial: int
"""
        system = "import sys\n" + record + """version_info: _Record
if sys.version_info > (3, 12):
    unused: Missing
else:
    selected: int
"""
        self.write(path, system)
        guard = "sys.version_info >= (3, 12)"
        for op in (">=", "==", "<="):
            self.write("left.pyi", CLIENTS["left.pyi"].replace(">=", op))
            self.check()
        self.write("left.pyi", CLIENTS["left.pyi"].replace(guard, "sys.version_info != (3, 13)"))
        self.check(None)
        if os.getenv("VERIFY_MYPY") == "1":
            oracle = self.run_tool(MYPY, *FLAGS, "--custom-typeshed-dir", "reduced",
                                   "--no-silence-site-packages", "--no-incremental",
                                   "--cache-dir=/dev/null", "main.py", "other.py")
            self.assertEqual(oracle, (1, 'left.pyi:4:4: error: Unsupported left operand type for != '
                                      '("_Record")  [operator]\n', ""))
        self.write("left.pyi", CLIENTS["left.pyi"])
        for old, new in (
            ("version_info: _Record", "version_info: _Missing"),
            ("version_info:", f"if {guard}:\n    version_info:"),
            (record, f"if {guard}:\n" + "".join("    " + line for line in record.splitlines(True))),
            ("tuple[", "Missing, tuple["), ("tuple[", "list["),
            ("str, int]", "int, int]"), ("str, int]", "str]"),
            ("major: int", "major: bool"), ("minor: int", "major: int"),
            ("micro: int", "micro: int = 0"), ("serial: int", ""),
            ("releaselevel: str", "releaselevel: Missing"),
            ("serial: int", f"if {guard}:\n        serial: int"),
            ("serial: int", "serial: int\n    def __gt__(self, other: object) -> bool: ..."),
            ("class _Record", "@final\nclass _Record"),
            ("class _Record", "tuple: int\nclass _Record"),
            ("version_info:", "_Record: str\nversion_info:"),
            ("selected: int", "int: str"), ("selected: int", "str: int"),
            ("> (3, 12)", ">= (3, 12)"),
        ):
            with self.subTest(change=(old, new)):
                self.write(path, system.replace(old, new))
                self.check(None)

        self.write(path, system.replace("_Record", "_version_info"))
        self.check(reverse=True)
        builtins = LIBRARY["builtins.pyi"]
        guarded = "import sys\n" + builtins + "if sys.version_info >= (3, 13):\n    from missing import Future\n"
        self.write(self.lib / "builtins.pyi", guarded)
        self.check()
        self.write(self.lib / "builtins.pyi", guarded.replace("3, 13", "3, 12"))
        self.check(None)
        relay = "from typing import Generic as Generic\n"
        self.write(self.lib / "builtins.pyi", builtins.replace(
            "from typing import TypeVar, Generic,", "from relay import Generic\nfrom typing import TypeVar,"))
        self.write(self.lib / "relay.pyi", relay)
        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "relay: 3.0-\n")
        self.check()
        # This module cycle is harmless: Generic has an unconditional origin.
        guarded_relay = "import sys\n" + relay + f"if {guard}:\n    from typing import Any as Any\n"
        self.write(self.lib / "relay.pyi", guarded_relay)
        for reverse in (False, True):
            self.check(reverse=reverse)
        for broken in (guarded_relay.replace("Any as Any", "Missing as Missing"),
                       "from relay import Generic as Generic\n",
                       f"import sys\nif {guard}:\n    " + relay):
            self.write(self.lib / "relay.pyi", broken)
            for reverse in (False, True):
                self.check(None, reverse=reverse)
        for altered in (builtins.replace("__ge__", "__ne__"),
                        builtins.replace("class tuple(Generic[V])", "class tuple"),
                        builtins.replace("class str: ...", f"import sys\nif {guard}:\n    class str: ...")):
            self.write(self.lib / "builtins.pyi", altered)
            self.check(None)
        self.write(self.lib / "builtins.pyi", builtins)
        for peer in ("typing.pyi", "builtins.pyi", "_typeshed.pyi", "abc.pyi"):
            (self.cwd / self.lib / peer).unlink()
            self.check(None)
            self.write(self.lib / peer, LIBRARY[peer])
        self.check()

    def check_callback_records(self, typing, system, path, peer, types, extended):
        callback_lib = typing + """Send = TypeVar("Send", contravariant=True)
class AsyncGenerator(Generic[Value, Send]): ...
"""
        self.write(self.lib / "typing.pyi", callback_lib)
        abc = self.lib / "collections/abc.pyi"
        exports = "from typing import AsyncGenerator as AsyncGenerator, Callable as Callable\n"
        self.write(abc, LIBRARY["collections/abc.pyi"] + exports)
        dependencies = "from types import FrameType\nfrom typing import AsyncGenerator, Callable\n"
        alias = "_Notify: TypeAlias = Callable[[AsyncGenerator[Any, Any]], None] | None\n"
        pair = """@final
@type_check_only
class _Events(structseq[_Notify], tuple[_Notify, _Notify]):
    if sys.version_info >= (3, 10):
        __match_args__: Final = ("start", "stop")
    @property
    def start(self) -> _Notify: ...
    @property
    def stop(self) -> _Notify: ...
events: _Events
"""
        hooks = dependencies + alias + pair
        setter = "def install(start: _Notify = ..., stop: _Notify = ...) -> None: ...\n"
        contract = hooks + setter
        for target in ("linux", "win32"):
            for reverse in (False, True):
                for valid in (contract, contract + "copy = install\n",
                              hooks + "def put(fn: _Notify, /, *args: tuple[int, ...]) -> None: ...\nalias = put\n",
                              contract.replace("_Notify", "_AsyncgenHook").replace(
                        "install(start:", "set_asyncgen_hooks(firstiter:").replace("stop:", "finalizer:"),
                        dependencies + alias.replace("[[AsyncGenerator[Any, Any]], None] | None", "[[str], int]") +
                        "def apply(fn: _Notify, /) -> int: ...\n"):
                    self.write(path, system + valid)
                    self.check(platform=target, reverse=reverse)
                for bad in (dependencies + setter + alias, contract + "late: Missing\n",
                            hooks + "def put(*args: _Notify) -> None: ...\n",
                            hooks + "def put(**kwargs: _Notify) -> None: ...\n",
                            contract.replace(" = ...", " = 1") + "copy = install\n",
                            contract + "copy = install\nsecond = copy\n",
                            contract.replace("stop: _Notify", "stop: _Missing"),
                            contract.replace("start: _Notify", "start: list[_Notify]"),
                            contract.replace("start: _Notify", "start: _Notify | None"),
                            contract.replace("start: _Notify", "start: _Notify[int]"),
                            contract.replace("-> None:", "-> _Notify:"),
                            contract.replace(" = ...", " = None"),
                            contract.replace("stop: _Notify = ...", "stop: _Notify"),
                            contract.replace("stop: _Notify", "start: _Notify"),
                            contract.replace("AsyncGenerator[Any, Any]", "AsyncGenerator[Any]")):
                    with self.subTest(target=target, reverse=reverse, mutation=bad):
                        self.write(path, system + bad)
                        self.check(None, platform=target, reverse=reverse)
                self.write(path, system + contract)
                for client in ("from sys import install\ninstall(1)\n", "from sys import install\ninstall()\n", "import sys\nsys.install(None)\n",
                               "from sys import _Notify\nx: _Notify\n"):
                    self.write("main.py", client)
                    self.check(None, platform=target, reverse=reverse)
                self.write("main.py", CLIENTS["main.py"])
                self.check(platform=target, reverse=reverse)
                for valid in (hooks + extended, extended + hooks,
                              hooks.replace("from typing import", "from collections.abc import"),
                              hooks.replace("_Notify", "_Handler").replace("_Events", "_Pair"),
                              hooks.replace("[[AsyncGenerator[Any, Any]], None] | None", "[[int, str], bool]")):
                    self.write(path, system + valid)
                    self.check(platform=target, reverse=reverse)
                for bad in (
                    hooks + extended.replace("-> bool", "-> _Notify"),
                    hooks.replace("-> _Notify", "-> _Other").replace(alias, alias + alias.replace("_Notify", "_Other")),
                    hooks.replace("AsyncGenerator[Any, Any]", "AsyncGenerator[Any, _Notify]"),
                    hooks.replace("-> _Notify", "-> _Notify[int]"),
                    hooks.replace("stop(self)", "start(self)"),
                    hooks.replace("stop(self)", "stop(self, extra: int)"),
                    hooks + extended.replace("bounds", "count"),
                    extended.replace("bounds", "total") + hooks,
                    alias + dependencies + pair, dependencies + pair + alias, dependencies + alias * 2 + pair,
                    hooks.replace("AsyncGenerator, Callable", "AsyncGenerator, Any as Callable"),
                    hooks.replace("AsyncGenerator, Callable", "Sequence as AsyncGenerator, Callable"),
                    hooks.replace("Callable\n", "Callable as Other\n"),
                    hooks.replace("AsyncGenerator,", "AsyncGenerator as Other,"),
                    hooks.replace("AsyncGenerator[Any, Any]", "AsyncGenerator[Any]"),
                    hooks.replace("Any, Any", "Any, Missing"),
                    hooks.replace("[[AsyncGenerator[Any, Any]]", "[...]"),
                    hooks.replace("]], None", "]], Missing"), hooks.replace("| None", "| int"),
                    hooks.replace("_Notify,", "int,"), hooks.replace("-> _Notify", "-> Any"),
                    hooks.replace("-> _Notify", "-> _Notify | None"),
                    hooks.replace("structseq[_Notify]", "structseq[Any]"),
                    hooks.replace("events:", "other: _Notify\nevents:"),
                    hooks + "late: Missing\n",
                ):
                    with self.subTest(target=target, reverse=reverse, mutation=bad):
                        self.write(path, system + bad)
                        self.check(None, platform=target, reverse=reverse)
                self.write(path, system + hooks)
                self.write(peer, "class FrameType: ...\n")
                self.check(None, platform=target, reverse=reverse)
                self.write(peer, types)
                self.write(self.lib / "typing.pyi", callback_lib.replace("contravariant=True", "covariant=True"))
                self.check(None, platform=target, reverse=reverse)
                self.write(self.lib / "typing.pyi", callback_lib)
                self.write(path, system + hooks + extended)
                for use in ("events.start(1)", "events.stop", "events[0](1)", "_Notify(1)"):
                    symbol = "_Notify" if use.startswith("_") else "events"
                    self.write("main.py", f"from sys import {symbol}\n{use}\n")
                    self.check(None, platform=target, reverse=reverse)
                self.write("main.py", CLIENTS["main.py"])
                self.check(platform=target, reverse=reverse)
        self.write(abc, LIBRARY["collections/abc.pyi"])
        self.write(self.lib / "typing.pyi", typing)

    @staticmethod
    def independent_forms(typing):
        # In a minimal typing/sys cycle mypy looks up builtins.str before
        # it exists. Supply the selected 3.12 methods without a back edge.
        return (typing.replace("import sys\n", "")
                .replace("    if sys.version_info >= (3, 10):\n", "")
                .replace("        def __", "    def __"))

    def test_inline_string_choices(self):
        typing = self.special_library()
        typing = self.independent_forms(typing[:typing.index("if sys.version_info >= (3, 11)")] +
                                        typing[typing.index("Key = TypeVar"):])
        provider = self.lib / "typing.pyi"
        self.write(provider, typing)
        path = self.lib / "sys.pyi"
        source = """import sys
from typing import Literal
version_info: tuple[int, int]
platform: str
byteorder: Literal["little", "big"]
float_repr_style: Literal["short", "legacy"]
def getdefaultencoding() -> Literal["utf-8"]: ...
"""
        renamed = source.replace("Literal", "Choice").replace("import Choice", "import Literal as Choice")
        renamed = renamed.replace("byteorder", "mode").replace('"little", "big"', "'red', 'green'")
        renamed = renamed.replace("getdefaultencoding", "label").replace("utf-8", "custom")
        for target in ("linux", "win32"):
            for reverse in (False, True):
                for valid in (source, renamed):
                    self.write(path, valid)
                    self.check(platform=target, reverse=reverse)
                for bad in (source.replace('"little"', "str"), source.replace('"utf-8"', "str"),
                            source + "late: Missing\n"):
                    self.write(path, bad)
                    self.check(None, platform=target, reverse=reverse)
                    if os.getenv("VERIFY_MYPY") == "1":
                        clients = ["main.py", "other.py"]
                        oracle = self.run_tool(MYPY, *FLAGS, "--platform", target, "--custom-typeshed-dir", "reduced",
                                               "--no-silence-site-packages", "--no-incremental", "--cache-dir=/dev/null",
                                               *(clients[::-1] if reverse else clients))
                        self.assertEqual((oracle[0], oracle[2]), (1, ""))
                        self.assertIn("[name-defined]" if "Missing" in bad else "[valid-type]", oracle[1])
                for bad in (
                    source.replace("from typing import Literal\n", ""),
                    source.replace("import Literal", "import Optional as Literal"),
                    source.replace("import Literal", "import Literal as Other"),
                    source.replace('"utf-8"', ""), source.replace('"legacy"', "1"),
                    source.replace('"big"', "'little'"), source + "str: int\n",
                    source.replace('"utf-8"', ",".join(f'"{i}"' for i in range(33))),
                    source + "Literal: int\n", source + "def getdefaultencoding() -> str: ...\n",
                ):
                    self.write(path, bad)
                    self.check(None, platform=target, reverse=reverse)
                self.write(path, source)
                for replacement in ("Literal = 0", "Literal: _Final", ""):
                    self.write(provider, typing.replace("Literal: _SpecialForm", replacement))
                    self.check(None, platform=target, reverse=reverse)
                self.write(provider, typing)
                self.check(platform=target, reverse=reverse)

    def test_inline_string_bootstrap(self):
        typing = self.special_library()
        plain = self.independent_forms(typing[:typing.index("if sys.version_info >= (3, 11)")] +
                                       typing[typing.index("Key = TypeVar"):])
        base = LIBRARY["builtins.pyi"]
        links = ("from collections import Mapping\nfrom collections.abc import Sequence\n"
                 "from _collections_abc import Iterable\n")
        self.write(self.lib / "collections/__init__.pyi", "from typing import Mapping as Mapping\n")
        self.write(self.lib / "_collections_abc.pyi", "from typing import Iterable as Iterable\n")
        literal = 'from typing import Literal\nmode: Literal["left", "right"]\n'
        source = "import sys\nversion_info: tuple[int, int]\nplatform: str\n" + literal
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(system, provider, builtin, expected=None):
                    self.write(self.lib / "sys.pyi", system)
                    self.write(self.lib / "typing.pyi", provider)
                    self.write(self.lib / "builtins.pyi", builtin)
                    self.check(expected, platform=target, reverse=reverse)

                # The oracle can assert on builtins.str in these cold cycles.
                # Neither case is an oracle match.
                check(source, typing, base)
                check(source, plain, "import sys\n" + base)
                check(links + source, typing, base, "")
                check(links + source, plain, "import sys\n" + base, "")
                for bad in ("", "class str(int): ...", 'import sys\nif sys.version_info >= (3, 10):\n    class str: ...'):
                    check(links + source, typing, base.replace("class str: ...", bad))
                for old, new in (("Literal: _SpecialForm", ""),
                                 ("Literal: _SpecialForm", "if sys.version_info >= (3, 11):\n    Literal: _SpecialForm"),
                                 ("class _SpecialForm(_Final):", "class _SpecialForm(object):"),
                                 ("Any = object()", "Any = Missing")):
                    check(links + source, typing.replace(old, new), base)
                check(links + source, typing, base, "")

    def test_child_cannot_seed_warmup(self):
        self.special_library()
        (self.cwd / self.lib / "sys.pyi").unlink()
        self.write(self.lib / "collections/__init__.pyi", "from typing import Mapping as Mapping\n")
        self.write(self.lib / "_collections_abc.pyi", "from typing import Iterable as Iterable\n")
        self.write(self.lib / "typing_extensions.pyi", "from typing import LiteralString as LiteralString\n")
        system = self.lib / "sys/__init__.pyi"
        child = self.lib / "sys/_helper.pyi"
        body = self.literal_system("typing_extensions").replace("tag: Invalid", "tag: str")
        links = "from collections import Mapping\nfrom collections.abc import Sequence\n"
        missing = "from _collections_abc import Iterable as Iterable\n"
        edge = "from . import _helper\n"
        for target in ("linux", "win32"):
            for reverse in (False, True):
                for selection in (edge, 'if sys.platform == "linux":\n    ' + edge,
                                  'if sys.platform == "win32":\n    ' + edge):
                    self.write(child, missing)
                    self.write(system, links + body + selection)
                    self.check(None, platform=target, reverse=reverse)
                self.write(system, links + missing + body + edge)
                self.write(child, missing + "late: Missing\n")
                self.check(None, platform=target, reverse=reverse)
                self.write(child, missing)
                self.check(platform=target, reverse=reverse)

    def structseq_library(self):
        typing = self.special_library()
        typing = typing[:typing.index("if sys.version_info >= (3, 11)")] + """Self: _SpecialForm
TypeAlias: _SpecialForm
_FT = TypeVar("_FT", bound=Callable[..., Any] | type)
def type_check_only(func_or_cls: _FT) -> _FT: ...
""" + typing[typing.index("Key = TypeVar"):]
        builtins = LIBRARY["builtins.pyi"] + """from typing import Callable, Any
class property:
    def __init__(self, fget: Callable[..., Any]) -> None: ...
"""
        protocols = LIBRARY["_typeshed.pyi"] + """from typing import Generic, Final, Any, Self
class structseq(Generic[V]):
    n_fields: Final[int]
    n_unnamed_fields: Final[int]
    n_sequence_fields: Final[int]
    def __new__(cls, sequence: Iterable[V], dict: dict[str, Any] = ...) -> Self: ...
"""
        facade = "from typing import TypeAlias as TypeAlias\n"
        for name, text in (("typing", typing), ("builtins", builtins), ("_typeshed", protocols),
                           ("typing_extensions", facade)):
            self.write(self.lib / f"{name}.pyi", text)
        imports = """import sys
from _typeshed import structseq
from typing import Any, Final, Literal, final, type_check_only
from typing_extensions import TypeAlias
"""
        slots = ("major", "minor", "micro", "releaselevel", "serial")
        record = """_Base: TypeAlias = structseq[Any]
_Level: TypeAlias = Literal["alpha", "beta", "candidate", "final"]
@final
@type_check_only
class _Record(_Base, tuple[int, int, int, _Level, int]):
    if sys.version_info >= (3, 10):
        __match_args__: Final = """ + repr(slots) + "\n"
        for slot in slots:
            result = "_Level" if slot == "releaselevel" else "int"
            record += f"    @property\n    def {slot}(self) -> {result}: ...\n"
        return typing, builtins, protocols, facade, imports, record + "version_info: _Record\n"

    def test_forward_type_only_namespace(self):
        _, _, _, _, imports, suffix = self.structseq_library()
        path = self.lib / "sys.pyi"
        namespace = """runtime: _Runtime
@type_check_only
class _Runtime:
    label: str
    revision: _Record
    count: int
    def __getattr__(instance, key: str) -> Any: ...
"""
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(source, expected=""):
                    self.write(path, imports + source + suffix)
                    self.check(expected, platform=target, reverse=reverse)

                check(namespace)
                field, body = namespace.split("\n", 1)
                guarded = field + "\nif sys.version_info >= (3, 12):\n" + indent(body, "    ")
                check(guarded)
                check(guarded.replace("3, 12", "3, 13"), None)
                for old, new, code in (
                    ("runtime: _Runtime", "runtime: _Missing", "name-defined"),
                    ("revision: _Record", "revision: Missing", "name-defined"),
                    ("@type_check_only", "@missing", "name-defined"),
                    ("count: int", "label: int", "no-redef"),
                    ("key: str", "key: Missing", "name-defined"),
                    ("-> Any", "-> Missing", "name-defined"),
                    ("key: str", "key: int", "misc"),
                    ("key: str", "instance: str", None),
                    ("key: str", "__debug__: str", None),
                    ("instance, key", "__debug__, key", None),
                    ("revision: _Record", "revision: _Runtime", None),
                    ("-> Any", "-> int", None),
                    ("__getattr__", "__getattribute__", None),
                    ("...", "return 1", None),
                    ("@type_check_only", "@final", None),
                    ("@type_check_only", "", None),
                    ("_Runtime:", "_Runtime(Protocol):", None),
                    ("count: int", "str: int", None),
                    ("...", "...\n    late: int", None),
                    ("...", "...\nlate: Missing", "name-defined"),
                ):
                    with self.subTest(target=target, reverse=reverse, old=old, new=new):
                        check(namespace.replace(old, new), None)
                        if code and os.getenv("VERIFY_MYPY") == "1" and not reverse:
                            oracle = self.run_tool(MYPY, *FLAGS, "--platform", target,
                                                   "--custom-typeshed-dir", "reduced", "--no-silence-site-packages",
                                                   "--no-incremental", "--cache-dir=/dev/null", "main.py", "other.py")
                            self.assertEqual((oracle[0], oracle[2]), (1, ""))
                            self.assertIn(f"  [{code}]\n", oracle[1])
                check(namespace)
                repaired = self.run_tool(ROOT.parent / "check", "--cli", "--dependency-root", self.lib,
                                         "--platform", target, "earlier.py", "main.py", "other.py")
                self.assertEqual(repaired, (1,
                    'earlier.py:1:12: error: Incompatible types in assignment (expression has type "str", '
                    'variable has type "int")  [assignment]\n'
                    'earlier.py:2:13: note: Revealed type is "int"\n', "SUPPORTED\n"))
                for symbol, use in (("runtime", "runtime.label"), ("runtime", "runtime.unknown"),
                                    ("_Runtime", "_Runtime()")):
                    self.write("main.py", f"from sys import {symbol}\nreveal_type({use})\n")
                    check(namespace, None)
                self.write("main.py", CLIENTS["main.py"])
                check(namespace)

    def test_structseq_version_provider(self):
        typing, builtins, protocols, facade, imports, suffix = self.structseq_library()
        system = imports + suffix
        path = self.lib / "sys.pyi"
        self.write(self.lib / "typing.pyi", self.independent_forms(typing))
        self.write(path, system + "mode: Literal['a', 'b']\ndef label() -> Literal['c']: ...\n")
        for target in ("linux", "win32"):
            self.check(platform=target)
        self.write(self.lib / "typing.pyi", typing)
        self.write(path, system)
        self.check()
        extended = """@final
@type_check_only
class _Reading(_Base, tuple[str, int]):
    @property
    def label(self) -> str: ...
    @property
    def total(self) -> int: ...
    @property
    def stable(self) -> bool: ...
    @property
    def bounds(self) -> tuple[int, str]: ...
reading: _Reading
"""
        for target in ("linux", "win32"):
            for reverse in (False, True):
                self.write(path, system + extended)
                self.check(platform=target, reverse=reverse)
                self.write(path, system + extended.replace("tuple[str, int]", "tuple[str, int, bool]"))
                self.check(platform=target, reverse=reverse)
                for old, new in (
                    ("tuple[str, int]", "tuple[int, str]"), ("-> int:", "-> bool:"),
                    ("tuple[str, int]", "tuple[str, int, bool, int]"),
                    ("    @property\n    def stable(self) -> bool: ...\n    @property\n"
                     "    def bounds(self) -> tuple[int, str]: ...\n", ""),
                    ("tuple[str, int]", "tuple[str, ...]"), ("stable", "total"),
                    ("bounds", "stable"), ("bounds", "count"), ("stable", "index"),
                    ("bounds", "__getitem__"), ("stable", "n_fields"), ("label", "count"),
                    ("stable", "label"), ("bounds", "total"), ("stable", "__match_args__"), ("stable", "tuple"),
                    ("bounds(self)", "bounds(self, x: int)"), ("-> bool", "-> Missing"),
                    ("tuple[int, str]", "tuple[int, Missing]"), ("tuple[int, str]", "tuple[int, ...]"),
                    ("tuple[int, str]", "tuple[]"), ("tuple[int, str]", "tuple[int, tuple[str]]"),
                    ("tuple[int, str]", "tuple[" + ", ".join(["int"] * 33) + "]"),
                    ("reading:", "".join(f"    @property\n    def extra{i}(self) -> int: ...\n"
                                        for i in range(29)) + "reading:"),
                    ("-> bool: ...", "-> bool: return True"),
                    ("    @property\n    def stable", "    def stable"),
                    ("    @property\n    def label",
                     '    __match_args__: Final = ("label", "total")\n    @property\n    def label'),
                    ("reading:", "later: Missing\nreading:"),
                ):
                    with self.subTest(target=target, reverse=reverse, mutation=(old, new)):
                        self.assertIn(old, extended)
                        self.write(path, system + extended.replace(old, new))
                        self.check(None, platform=target, reverse=reverse)
                        self.write(path, system + extended)
                        self.check(platform=target, reverse=reverse)
                for use in ("reading[0]", "reading[2]", "reading.stable", "_Reading.__match_args__",
                            "match reading:\n    case _Reading(a, b): pass"):
                    symbol = "reading, _Reading" if use.startswith("match") else (
                        "_Reading" if use.startswith("_") else "reading")
                    self.write("main.py", f"from sys import {symbol}\n{use}\n")
                    self.check(None, platform=target, reverse=reverse)
                self.write("main.py", CLIENTS["main.py"])
                self.check(platform=target, reverse=reverse)
        peer = self.lib / "types.pyi"
        types = "class FrameType: ...\nclass UnionType: ...\n"
        self.write(peer, types)
        self.check_callback_records(typing, system, path, peer, types, extended)
        fixed = """from types import FrameType
_Mode: TypeAlias = Literal["read", "write"]
_Policy: TypeAlias = Literal["strict", "lazy"] | None
@final
@type_check_only
class _Settings(_Base, tuple[_Mode, _Policy, str | None]):
    if sys.version_info >= (3, 10):
        __match_args__: Final = ("mode", "policy", "detail")
    @property
    def mode(self) -> _Mode: ...
    @property
    def policy(self) -> _Policy: ...
    @property
    def detail(self) -> str | None: ...
settings: _Settings
"""
        for target in ("linux", "win32"):
            for reverse in (False, True):
                self.write(path, system + fixed.replace("_Mode", "_Operation").replace("_Policy", "_Choice"))
                self.check(platform=target, reverse=reverse)
                for bad in ("class FrameType: ...\n", types.replace("UnionType:", "UnionType(int):"),
                            types + "invalid: Missing\n"):
                    self.write(peer, bad)
                    self.check(None, platform=target, reverse=reverse)
                self.write(peer, types)
                for old, new in (
                    ('"read"', "Unknown"), ("Literal[", "Fake["), ("TypeAlias", "Fake"),
                    ('"lazy"] | None', '"lazy"] | Unknown'), ("_Mode,", "_Absent,"),
                    ("_Policy,", "_Mode,"), ("-> _Mode", "-> _Policy"), ("-> _Policy", "-> str"),
                    ("-> str | None", "-> str"), ("str | None]", "str]"), ("_Mode,", "_Mode | None,"),
                    ("_Base,", "_Mode,"), ("detail(self)", "detail(self, n: int)"),
                    ('"detail"', '"mode"'), ("_Policy, str | None", "_Policy"),
                    ("_Policy, str | None", "_Policy, str | None, int"),
                    ("settings:", "late: Missing\nsettings:"),
                ):
                    with self.subTest(target=target, reverse=reverse, change=new):
                        self.write(path, system + fixed.replace(old, new))
                        self.check(None, platform=target, reverse=reverse)
        self.write(peer, "")
        repeated = """@final
@type_check_only
class _Stats(_Base, tuple[int, ...]):
    if sys.version_info >= (3, 13):
        __match_args__: Final = ("size",)
    elif sys.version_info >= (3, 11):
        __match_args__: Final = ("size", "ready")
    @property
    def size(self) -> int: ...
    if sys.version_info >= (3, 11):
        @property
        def ready(self) -> bool: ...
stats: _Stats
"""
        for target in ("linux", "win32"):
            self.write(path, (system + repeated).replace("_Base", "_Container"))
            self.check(platform=target)
            for old, new in (
                ("_Base", "_Fake"), ("int, ...", "str, ..."), ("int, ...", "int, int"),
                ("ready(self)", "size(self)"), ("ready(self)", "ready(self, x: int)"),
                ("-> bool", "-> str"), ("ready", "index"), ("size", "sys"),
                ("(3, 13)", "(3, 12)"), ('"ready"', '"other"'), ("@property", "@other"),
                ("stats:", "    unused: Missing\nstats:"), ("stats:", "later: Missing\nstats:"),
            ):
                with self.subTest(target=target, change=new):
                    self.write(path, system + repeated.replace(old, new))
                    for reverse in (False, True):
                        self.check(None, platform=target, reverse=reverse)
        extra = """metrics: _Metrics
@final
@type_check_only
class _Metrics(structseq[float], tuple[int, float]):
    if sys.version_info >= (3, 10):
        __match_args__: Final = ("digits", "scale",)
    @property
    def digits(self) -> int: ...
    @property
    def scale(self) -> float: ...
def snapshot() -> _Metrics: ...
"""
        self.write(path, system + extra)
        self.check()
        for old, new in (
            ("structseq[float]", "structseq[int]"), ("tuple[int, float]", "tuple[int, int]"),
            ('"scale"', '"digits"'), ("@property", "@unknown"), ("-> float", "-> Missing"),
            ("scale(self)", "scale(self, arg: int)"), ("(3, 10)", "(3, 13)"),
            ("def snapshot", "    hidden: str\ndef snapshot"), ("metrics: _Metrics", "metrics: _Other"),
            ("@final", "@type_check_only"), ("digits", "index"), ("scale", "digits"),
            ("def snapshot", "def _Metrics"), ("def snapshot", "def structseq"),
            ("def snapshot", "def property"), ("-> _Metrics:", "-> _Metrics[int]:"),
        ):
            with self.subTest(record_change=new):
                self.write(path, system + extra.replace(old, new))
                for reverse in (False, True):
                    self.check(None, reverse=reverse)
        self.write(path, extra + system)
        self.check(None)
        self.write(path, system + extra)
        self.check(reverse=True)

        self.write(path, system)
        # Self and TypeAlias describe construction and alias metadata only.
        # Neither can introduce comparison methods or change the base order.
        guard = "if sys.version_info >= (3, 10):\n    "
        staged = typing.replace("Self: _SpecialForm\nTypeAlias:", guard + "Self: _SpecialForm\n    TypeAlias:")
        forwarded = "import sys\n" + guard + facade
        self.write(self.lib / "typing.pyi", staged)
        self.write(self.lib / "typing_extensions.pyi", forwarded)
        for reverse in (False, True):
            self.check(reverse=reverse)
        for name, source, changed in (
            ("typing", staged, staged.replace("def type_check_only", guard + "def type_check_only")),
            ("typing", staged, staged.replace("Literal: _SpecialForm", guard + "Literal: _SpecialForm")),
            ("typing", staged, staged + guard + "Extra: Missing\n"),
            ("typing_extensions", forwarded, forwarded + guard + "from typing import Extra as Extra\n"),
            ("_typeshed", protocols, protocols + "    def __eq__(self, x: object) -> bool: ...\n"),
            ("_typeshed", protocols, protocols + "int: str\n"),
        ):
            with self.subTest(provider=name, change=changed):
                self.write(self.lib / f"{name}.pyi", changed)
                for reverse in (False, True):
                    self.check(None, reverse=reverse)
                self.write(self.lib / f"{name}.pyi", source)
        self.write(self.lib / "typing.pyi", typing)
        self.write(self.lib / "typing_extensions.pyi", facade)
        for old, new in (
            ("structseq[Any]", "structseq[int]"), ("_Base, tuple", "Missing, tuple"),
            ("_Level, int]", "str, int]"), ('"candidate"', '"preview"'),
            ("_Level:", "if sys.version_info >= (3, 10):\n    _Level:"),
            ("@final\n", ""), ("@type_check_only", "@final"),
            ("(3, 10)", "(3, 13)"), ("'minor'", "'major'"),
            ("__match_args__: Final", "minor: Final"),
            ("@property", "@unknown"), ("-> _Level", "-> str"),
            ("serial(self)", "serial(self, value: int)"),
            ("major(self)", "major(cls)"), ("-> int", "-> bool"),
            ("version_info:", "property: int\nversion_info:"),
            ("import sys", ""), ("from _typeshed import structseq", ""),
            ("import Any,", "import"), ("Literal, final", "Literal"),
        ):
            with self.subTest(change=(old, new)):
                self.write(path, system.replace(old, new))
                self.check(None)
        self.write(path, system)
        for name, original, altered in (
            ("builtins", builtins, LIBRARY["builtins.pyi"]),
            ("builtins", builtins, builtins.replace("fget: Callable[..., Any]", "fget: int")),
            ("_typeshed", protocols, LIBRARY["_typeshed.pyi"]),
            ("_typeshed", protocols, protocols.replace("Generic[V]", "Generic[K]")),
            ("_typeshed", protocols, protocols.replace("Final[int]", "Final[str]")),
            ("_typeshed", protocols, protocols.replace("-> Self", "-> Any")),
            ("_typeshed", protocols, protocols + "    def __ge__(self, other: object) -> bool: ...\n"),
            ("typing", typing, typing.replace("-> _FT", "-> Any")),
            ("typing_extensions", facade, "from typing import TypeAlias\n"),
        ):
            with self.subTest(peer=name):
                self.write(self.lib / f"{name}.pyi", altered)
                self.check(None)
                self.write(self.lib / f"{name}.pyi", original)
        self.check(reverse=True)

        if os.getenv("VERIFY_MYPY") == "1":
            import ast
            import mypy

            # Preserve both aliases, decorators, metadata guard and getters
            # verbatim from the wheel. Only the surrounding peers are reduced.
            src = (Path(mypy.__file__).parent / "typeshed/stdlib/sys/__init__.pyi").read_text()
            rows = src.splitlines(keepends=True)
            declarations = []
            for node in ast.parse(src).body:
                if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and (
                        node.target.id in {"_UninstantiableStructseq", "_ReleaseLevel", "version_info"}):
                    start = node
                elif isinstance(node, ast.ClassDef) and node.name == "_version_info":
                    start = node.decorator_list[0]
                else:
                    continue
                declarations.extend(rows[start.lineno - 1:node.end_lineno])
            self.write(path, imports + "".join(declarations))
            self.check()
            namespace = rows[271] + "".join(rows[275:285])
            self.assertIn("def __getattr__", namespace)
            self.write(path, imports + namespace + "".join(declarations))
            for target in ("linux", "win32"):
                self.check(platform=target)
            # Exercise full secondary records and ordinary stubs from the
            # pinned wheel together, not just renamed synthetic controls.
            selected = []
            for node in ast.parse(src).body:
                if isinstance(node, ast.ClassDef) and node.name in {"_float_info", "_int_info", "_hash_info"}:
                    start = node.decorator_list[0]
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and (
                        node.target.id in {"float_info", "int_info", "hash_info", "pycache_prefix", "tracebacklimit"}):
                    start = node
                elif isinstance(node, ast.FunctionDef) and node.name in {
                        "getsizeof", "getrefcount", "setswitchinterval", "getallocatedblocks"}:
                    start = node
                else:
                    continue
                selected.append("".join(rows[start.lineno - 1:node.end_lineno]))
            self.assertEqual(len(selected), 12)
            self.write(path, imports + "".join(selected + declarations))
            for target in ("linux", "win32"):
                self.check(platform=target)
            self.write("left.pyi", CLIENTS["left.pyi"].replace(">=", "=="))
            self.check(reverse=True)

    def test_optional_immutable_set_annotations(self):
        system = self.lib / "sys.pyi"
        builtins = self.lib / "builtins.pyi"
        base = LIBRARY["builtins.pyi"]
        provider = base + 'Item = TypeVar("Item", covariant=True)\nclass frozenset(Generic[Item]): ...\n'
        prefix = "import sys\nplatform: str\nversion_info: tuple[int, int]\n"
        source = prefix + "if sys.version_info >= (3, 10):\n    names: frozenset[str]\n"
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(stub, expected=None):
                    self.write(system, stub)
                    self.check(expected, platform=target, reverse=reverse)

                self.write(builtins, provider)
                check(source, "")
                check(source.replace("names: frozenset[str]", "codes: frozenset[tuple[int, bytes]]"), "")
                check(prefix + "def copy(items: frozenset[int]) -> list[frozenset[int]]: ...\n", "")
                for arg in ("", "Missing", "str, int", "list[Missing]", "dict[str]"):
                    check(source.replace("[str]", f"[{arg}]"))
                check(source.replace("[str]", ""))
                check(source.replace("[str]", "[str] = 0"))
                check(source + "late: Missing\n")
                check(prefix + "from typing import Any as frozenset\nvalues: frozenset[str]\n")
                check(source + "frozenset: int\n")
                for invalid in (base, base + 'frozenset = TypeVar("frozenset")\n',
                                "import sys\n" + provider.replace("class frozenset",
                                    "if sys.version_info >= (3, 13):\n    class frozenset"),
                                provider.replace("Generic[Item]", "Generic[V]"),
                                provider.replace("Generic[Item]", "Generic[Item, V]")):
                    self.write(builtins, invalid)
                    check(source)
                self.write(builtins, base)
                check(source.replace("3, 10", "3, 13"), "")
                self.write(builtins, provider)
                for client in ("from sys import names\nreveal_type(names)\n",
                               "import sys\nsys.names.add('x')\n", "items = frozenset('abc')\n"):
                    self.write("main.py", client)
                    check(source)
                self.write("main.py", CLIENTS["main.py"])
                check(source, "")
                self.assertEqual(self.run_tool(
                    ROOT.parent / "check", "--cli", "--dependency-root", self.lib, "--platform", target,
                    "earlier.py", "main.py", "other.py"), (
                    1, 'earlier.py:1:12: error: Incompatible types in assignment (expression has type "str", '
                    'variable has type "int")  [assignment]\nearlier.py:2:13: note: Revealed type is "int"\n',
                    "SUPPORTED\n"))

    def test_special_provider_functions(self):
        system = self.lib / "sys.pyi"
        prefix = LIBRARY["sys.pyi"] + "platform: str\nfrom typing import Any\n"
        self.write(self.lib / "builtins.pyi", LIBRARY["builtins.pyi"] + "class BaseException: ...\n")
        self.write(self.lib / "types.pyi", "class TracebackType: ...\nclass UnionType: ...\n")
        prefix += "from types import TracebackType\n"
        declarations = """def __displayhook__(object: object, /) -> None: ...
def __excepthook__(exctype: type[BaseException], value: BaseException, traceback: TracebackType | None, /) -> None: ...
"""
        renamed = "def __snapshot__(data: bytes, /) -> int: ...\n"
        reserved = (
            "__debug__", "__getattr__", "__getattribute__", "__setattr__", "__delattr__", "__dir__",
            "__all__", "__class__", "__dict__", "__loader__", "__cached__", "__annotate__",
            "__name__", "__doc__", "__package__", "__spec__", "__file__", "__builtins__",
            "__annotations__", "__path__",
        )
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(body, expected=None):
                    self.write(system, prefix + body)
                    self.check(expected, platform=target, reverse=reverse)

                check(declarations, "")
                check(renamed, "")
                for name in reserved:
                    with self.subTest(target=target, reverse=reverse, name=name):
                        check(renamed.replace("__snapshot__", name))
                        check(f"{name}: int\n")
                        check(f"from typing import Any as {name}\n")
                for bad in (
                    declarations.replace("-> None", "-> Missing", 1),
                    declarations.replace("type[BaseException]", "type[Any]"),
                    declarations + "def __unraisablehook__(unraisable: UnraisableHookArgs, /) -> Any: ...",
                    declarations + "late: Unknown\n",
                    declarations + "__displayhook__ = 1\n",
                    declarations + declarations,
                    renamed.replace("...", "pass"),
                    renamed.replace("__snapshot__", "__snapshot"),
                ):
                    with self.subTest(target=target, reverse=reverse, body=bad):
                        check(bad)
                check(declarations, "")

    def test_private_union_declarations(self):
        typing = self.special_library()
        types = "class FrameType: ...\nclass UnionType: ...\n"
        self.write(self.lib / "types.pyi", types)
        self.write(self.lib / "typing_extensions.pyi", "from typing import TypeAlias as TypeAlias\n")
        system = self.lib / "sys.pyi"
        prefix = """import sys
from typing import TypeAlias, NoReturn
from types import FrameType
platform: str
version_info: tuple[int, int]
"""
        alias = "_Choice: TypeAlias = str | int | None\n"
        use = "def stop(status: _Choice = None, /) -> NoReturn: ...\n"
        source = prefix + alias + use
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(stub, expected=None):
                    self.write(system, stub)
                    self.check(expected, platform=target, reverse=reverse)

                check(source, "")
                check(source.replace("_Choice", "_ExitCode").replace("stop(", "exit(").replace(
                    "from typing import TypeAlias, NoReturn",
                    "from typing import NoReturn\nfrom typing_extensions import TypeAlias"), "")
                check(source.replace("TypeAlias", "Marker").replace("import Marker", "import TypeAlias as Marker")
                      .replace("str | int | None", "None | bytes"), "")
                chain = prefix + alias + "_Nested: TypeAlias = bool | _Choice\n"
                check(chain + use.replace("_Choice", "_Nested") +
                      "values: list[_Nested]\ndef lookup(key: _Choice) -> _Nested: ...\n", "")
                check(source.replace(" | None", "").replace(" = None", ""), "")
                for expr in ("int", "str | Missing | None", "_Choice | None", "str | str | None",
                             "str | None |", "str | None = 0", "FrameType | None", "NoReturn | None"):
                    check(source.replace("str | int | None", expr))
                check(source.replace(" = None,", " = 1,"), "")
                for bad in (source.replace(" | None", ""), source.replace(" = None,", " = 1.5,"),
                            source.replace("status: _Choice", "status: list[_Choice]"),
                            source.replace("status: _Choice", "status: _Missing"),
                            source.replace("TypeAlias, NoReturn", "Any as TypeAlias, NoReturn"),
                            source.replace("_Choice", "Public"), prefix + use + alias,
                            prefix + alias + alias + use, source + "_Choice: int\n",
                            source + "str: int\n", source + "late: Missing\n",
                            chain.replace("_Choice: TypeAlias = str", "_Choice: TypeAlias = _Nested"),
                            source.replace("str | int | None", "int | None  # type: ignore[misc]")):
                    check(bad)
                for peer, original, malformed in (
                    ("types.pyi", types, types.replace("class UnionType: ...", "")),
                    ("types.pyi", types, types.replace("UnionType:", "UnionType(int):")),
                    ("typing.pyi", typing, typing.replace("TypeAlias: _SpecialForm", "TypeAlias = 0")),
                    ("typing.pyi", typing, typing.replace("NoReturn: _SpecialForm", "NoReturn = 0")),
                ):
                    self.write(self.lib / peer, malformed)
                    check(source)
                    self.write(self.lib / peer, original)
                for client in ("from sys import _Choice\nx: _Choice\n", "import sys\nsys.stop(0)\n",
                               "from sys import stop\nstop(None)\n"):
                    self.write("main.py", client)
                    check(source)
                self.write("main.py", CLIENTS["main.py"])
                check(source, "")

    def test_exception_annotations(self):
        self.special_library()
        path = self.lib / "sys.pyi"
        builtin = self.lib / "builtins.pyi"
        classes = LIBRARY["builtins.pyi"] + "class BaseException: ...\n"
        self.write(builtin, classes)
        self.write(self.lib / "types.pyi", "class TracebackType: ...\nclass UnionType: ...\n")
        prefix = """import sys
from typing import Any, Callable
from types import TracebackType
version_info: tuple[int, int]
platform: str
"""
        source = prefix + """excepthook: Callable[[type[BaseException], BaseException, TracebackType | None], Any]
last_type: type[BaseException] | None
last_value: BaseException | None
if sys.version_info >= (3, 12):
    last_exc: BaseException
    def _current_exceptions() -> dict[int, BaseException | None]: ...
if sys.version_info >= (3, 11):
    def exception() -> BaseException | None: ...
"""
        nested = prefix + "def install(fn: Callable[[type[int]], type[BaseException]], /) -> None: ...\n"
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(stub, expected=""):
                    self.write(path, stub)
                    self.check(expected, platform=target, reverse=reverse)

                check(source)
                check(nested)
                check(prefix + "kind: type[TracebackType]\n")
                check(prefix.replace("import TracebackType", "import TracebackType as Trace") +
                      "kind: type[Trace]\n")
                for item in ("Any", "Callable", "Literal", "BaseException | None", "type[int]"):
                    check(prefix + f"kind: type[{item}]\n", None)
                check(prefix + "from typing import Any as int\nkind: type[int]\n", None)
                check(prefix + "from typing import Any as BaseException\nvalue: BaseException\n")
                check(prefix + "from typing import Sequence as type\nvalue: type[int]\n")
                check(source.replace("Callable", "Hook").replace("Any, Hook", "Any, Callable as Hook")
                      .replace("excepthook", "notify").replace("last_type", "kind"))
                for broken in (
                    source.replace("type[BaseException]", "type[Missing]", 1),
                    source.replace("TracebackType | None", "Missing | None"),
                    nested.replace("type[int]", "type[int, str]"),
                    nested.replace("type[BaseException]", "type[Missing]"),
                    source + "late: Unknown\n",
                    prefix + "from typing import Any as BaseException\nvalue: type[BaseException]\n",
                    prefix + "from typing import Any as type\nvalue: type[int]\n",
                    source + "BaseException: int\n",
                    source + "type: int\n",
                ):
                    check(broken, None)
                for broken in (
                    LIBRARY["builtins.pyi"],
                    classes.replace("class type: ...", ""),
                    classes.replace("class BaseException: ...", "import sys\nif sys.platform == 'linux':\n    class BaseException: ..."),
                    classes.replace("class BaseException: ...", "class BaseException(int): ..."),
                    classes.replace("class BaseException: ...", 'BaseException = TypeVar("BaseException")'),
                ):
                    self.write(builtin, broken)
                    check(source, None)
                    check(nested, None)
                    self.write(builtin, classes)
                self.write(self.lib / "types.pyi", "class UnionType: ...\n")
                check(source, None)
                self.write(self.lib / "types.pyi", "class TracebackType: ...\nclass UnionType: ...\n")
                check(source)
                self.write("main.py", "import sys\nsys.exception()\n")
                check(source, None)
                self.write("main.py", CLIENTS["main.py"])

    def test_provider_variadic_signatures(self):
        typing = self.special_library()
        system = self.lib / "sys.pyi"
        prefix = """import sys
from typing import Any
platform: str
version_info: tuple[int, int]
"""
        hook = "def breakpointhook(*args: Any, **kwargs: Any) -> Any: ...\n"
        audit = "def audit(event: str, /, *args: Any) -> None: ...\n"
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(source, expected=None):
                    self.write(system, source)
                    self.check(expected, platform=target, reverse=reverse)

                check(prefix + hook, "")
                check(prefix + audit, "")
                check(prefix.replace("import Any", "import Any as Value") +
                      "def send(*items: Value) -> int: ...\n"
                      "def receive(**options: bytes,) -> None: ...\n"
                      "def log(key: str = ..., /, *xs: int, **ys: Value) -> str: ...\n", "")
                for params in ("*", "*args", "**kwargs", "*args:", "**: int", "***x: str",
                               "*x: int, *y: str", "**x: int, **y: str", "**x: int, *y: str",
                               "*x: int, **x: str", "x: str, /, *x: int", "*x: int, /",
                               "/, *x: int", "x: int, /, /, *y: int", "*x: int = ...",
                               "**x: int = ...", "*x: Missing", "**x: list[Missing]",
                               "*__debug__: int", "**x: int, y: int", "*x: int, y: int"):
                    with self.subTest(params=params):
                        check(prefix + f"def send({params}) -> None: ...\n")
                source = prefix + hook + "__breakpointhook__ = breakpointhook\n" + audit
                check(source, "")
                for change in ("*args: Any", "**kwargs: Any", "-> Any"):
                    check(source.replace(change, change.replace("Any", "Missing")))
                    check(source, "")
                check(source.replace("breakpointhook", "other").replace("Any", "Value")
                      .replace("import Value", "import Any as Value"), "")
                check(source.replace("__breakpointhook__ = breakpointhook", "copy = __breakpointhook__"))
                check(source.replace(hook, "") + hook)
                # Both the nested annotation and the return require UnionType,
                # not just a successfully parsed signature.
                for declaration in ("def f(*items: list[str | None]) -> int: ...",
                                    "def f(**items: int) -> bytes | None: ..."):
                    alias = prefix + "from types import FrameType\n" + declaration + "\noriginal = f\n"
                    self.write(self.lib / "types.pyi", "class FrameType: ...\n")
                    check(alias)
                    self.write(self.lib / "types.pyi", "class FrameType: ...\nclass UnionType: ...\n")
                    check(alias, "")
                self.write(self.lib / "types.pyi", "")
                for bad in (source.replace("from typing import Any", ""),
                            source.replace("from typing import Any", "from typing import TypeVar as Any"),
                            source + "Any: int\n", source + "str: int\n", source + "late: Missing\n",
                            source + "__breakpointhook__ = breakpointhook\n"):
                    check(bad)
                self.write(self.lib / "typing.pyi", typing.replace("Any = object()", "Any = 0"))
                check(source)
                self.write(self.lib / "typing.pyi", typing)
                check(source, "")
                self.write("main.py", 'import sys\nsys.audit("event")\n')
                check(source)
                self.write("main.py", CLIENTS["main.py"])
                check(source, "")

    def test_private_callback_result(self):
        typing = self.special_library()
        path = self.lib / "sys.pyi"
        prefix = """import sys
from typing import Callable, Any, TypeVar
version_info: tuple[int, int]
platform: str
"""
        binding = '_Result = TypeVar("_Result")\n'
        use = 'def invoke(fn: Callable[..., _Result], args: Any, /) -> _Result: ...\n'
        source = prefix + binding + use
        for target in ("linux", "win32"):
            tracing = "def call_tracing(func: Callable[..., _T], args: Any, /) -> _T: ...\n"
            self.write(path, prefix + '_T = TypeVar("_T")\n' + tracing)
            self.check(platform=target)
            # typing._T exists but cannot supply a missing sys._T.
            self.write(path, prefix + tracing)
            self.check(None, platform=target)
            guarded = 'if sys.platform == "linux":\n    ' + use.replace("-> _Result", "-> _Missing")
            self.write(path, prefix + binding + guarded)
            self.check(None if target == "linux" else "", platform=target)
            self.write(path, source)
            self.check(platform=target)
            self.write(path, source.replace("_Result", "_Value").replace("TypeVar", "TV")
                       .replace("Any, TV", "Any, TypeVar as TV"))
            self.check(platform=target, reverse=True)
            different = prefix + binding + '_Other = TypeVar("_Other")\n' + use.replace("-> _Result", "-> _Other")
            if os.getenv("VERIFY_MYPY") == "1":
                self.write("main.py", 'import sys\ndef cb() -> str: return "ok"\nreveal_type(sys.invoke(cb, ()))\n')
                for stub, result, error in (
                    (source, "str", ""),
                    (different, "Never", "reduced/stdlib/sys.pyi:7:57: error: A function returning TypeVar should "
                     "receive at least one argument containing the same TypeVar  [type-var]\n"),
                ):
                    self.write(path, stub)
                    self.check(None, platform=target)
                    oracle = self.run_tool(MYPY, *FLAGS, "--platform", target, "--custom-typeshed-dir", "reduced",
                                           "--no-silence-site-packages", "--no-incremental",
                                           "--cache-dir=/dev/null", "main.py")
                    self.assertEqual(oracle, (int(bool(error)), error +
                                              f'main.py:3:13: note: Revealed type is "{result}"\n', ""))
                self.write("main.py", CLIENTS["main.py"])
            ordinary = "def direct(f: Callable[[int], str], n: int = ...) -> str: ...\n"
            for combined in (prefix + ordinary + binding + use, source + ordinary,
                             source.replace("Callable, Any, TypeVar", "Callable as Fn, Any as A, TypeVar as TV")
                             .replace("= TypeVar", "= TV").replace(": Callable", ": Fn").replace(": Any", ": A")):
                self.write(path, combined)
                for reverse in (False, True):
                    self.check(platform=target, reverse=reverse)
            for invalid in (
                prefix + use, prefix + use + binding, prefix + binding * 2 + use,
                source.replace('"_Result"', '"_Other"'), source.replace("_Result", "Public"),
                source.replace('"_Result"', '"_Result", bound=int'),
                source.replace("Any, TypeVar", "Any, Mapping as TypeVar"),
                source.replace("Callable, Any", "Mapping as Callable, Any"),
                source.replace("Any, TypeVar", "Mapping as Any, TypeVar"),
                source.replace("-> _Result", "-> int"),
                source.replace("..., _Result", "..., _Unknown"),
                different,
                source.replace("args:", "fn:"), source.replace("args: Any", "args: _Result"),
                source + "value: _Result\n", source + "def bad() -> _Result: ...\n",
                source + "def bad(x: list[_Result]) -> None: ...\n",
                source + "def bad(x: Callable[..., int]) -> int: ...\n",
                source + use, source + "_Result: str\n",
                prefix + "_Result: int\n" + binding + use,
                prefix + "from typing import Any as _Result\n" + binding + use,
                prefix + binding + "def _Result() -> str: ...\n" + use,
                source + "from typing import TypeVar as _Result\n",
                source + "def TypeVar() -> str: ...\n",
                source + "invoke: str\n",
                source.replace("Any, TypeVar", "Any, TypeVar as _Result").replace("= TypeVar", "= _Result"),
                source.replace(", TypeVar\n", '\nif sys.version_info >= (3, 12):\n    from typing import TypeVar\n'),
                source + ordinary.replace("-> str", "-> _Result"),
                source + ordinary.replace("Callable[[int]", "Callable[[_Result]"),
            ):
                with self.subTest(target=target, invalid=invalid):
                    self.write(path, invalid)
                    for reverse in (False, True):
                        self.check(None, platform=target, reverse=reverse)
            self.write(path, source)
            for old, new in (("TypeVar = 0", "TypeVar = object()"),
                             ("TypeVar = 0", "TypeVar = 0\nTypeVar = 0"),
                             ("Callable: _SpecialForm", "Callable = 0")):
                self.write(self.lib / "typing.pyi", typing.replace(old, new))
                for reverse in (False, True):
                    self.check(None, platform=target, reverse=reverse)
            self.write(self.lib / "typing.pyi", typing)
            for client in ("from sys import invoke\ninvoke(1, ())\n", "import sys\nsys.invoke(1, ())\n",
                           "from sys import _Result\nx: _Result\n"):
                self.write("main.py", client)
                for reverse in (False, True):
                    self.check(None, platform=target, reverse=reverse)
            self.write("main.py", CLIENTS["main.py"])
            for reverse in (False, True):
                self.check(platform=target, reverse=reverse)

    def test_repeated_tuple_callback(self):
        self.special_library()
        path = self.lib / "sys.pyi"
        system = """import sys
from typing import Any, Callable
platform: str
version_info: tuple[int, int]
def register(hook: Callable[[str, tuple[Any, ...]], Any]) -> None: ...
"""
        for target in ("linux", "win32"):
            for reverse in (False, True):
                for valid in (system, system.replace("Any, ...", "list[int], ..."),
                              system.replace("Any, ...", "int, bytes")):
                    self.write(path, valid)
                    self.check(platform=target, reverse=reverse)
                for invalid in (
                    system.replace("Any, ...", "Missing, ..."),
                    system.replace("Any, ...", "..., int"),
                    system.replace("Any, ...", "int, ..., str"),
                    system.replace("tuple[Any", "dict[Any"),
                    system.replace("Any, ...", "list[list[list[int]]], ..."),
                    system.replace("]], Any]", "]], Missing]"),
                    system + "late: Missing\n",
                ):
                    with self.subTest(target=target, reverse=reverse, invalid=invalid):
                        self.write(path, invalid)
                        self.check(None, platform=target, reverse=reverse)
                self.write(path, system)
                self.check(platform=target, reverse=reverse)

    def test_numeric_provider_defaults(self):
        self.special_library()
        self.write(self.lib / "types.pyi", "class FrameType: ...\nclass UnionType: ...\n")
        path = self.lib / "sys.pyi"
        source = """import sys
from typing import TypeAlias
from types import FrameType
version_info: tuple[int, int]
platform: str
_Choice: TypeAlias = bytes | int | None
_Nested: TypeAlias = str | _Choice
def _getframe(depth: int = 0, /) -> FrameType: ...
if sys.version_info >= (3, 12):
    def _getframemodulename(depth: int = 0) -> str | None: ...
def measure(level: _Nested = 17, fallback: _Choice = None) -> int: ...
def widen(a: float = 2, b: complex = 2.5, c: object = 9) -> None: ...
"""
        for target in ("linux", "win32"):
            for reverse in (False, True):
                def check(stub, expected=""):
                    self.write(path, stub)
                    self.check(expected, platform=target, reverse=reverse)

                check(source)
                check(source + "def pack(level: _Nested = 5, /, *args: int, **opts: float) -> None: ...\n")
                for params in ("*args: int = 0", "**kwargs: float = 2.5", "x: _Nested = 1.5, *args: int",
                               "x: list[int] = 1, **opts: int"):
                    check(source + f"def pack({params}) -> None: ...\n", None)
                for value in ("1e3", "0xFF", "0_1", "2..0", "1.0.1", "1j", "0b1", "1" * 641):
                    check(source.replace("a: float = 2", "a: float = " + value), None)
                for scalar in ("int", "float", "complex", "object"):
                    check(source + f"from typing import Any as {scalar}\n", None)
                check(source)
                check(source.replace("_getframe", "sample").replace("depth: int = 0", "offset: int = 42"))
                for replacement in ("str = 0", "bool = 1", "int = 1.5", "int = None", "list[_Choice] = 0",
                                    "Missing = 0", "int = 01", "int = 2 + 3", "int = -1", "int = 0, y: int"):
                    check(source.replace("depth: int = 0", "depth: " + replacement, 1), None)
                check(source.replace("bytes | int", "bytes | bool"), None)
                check(source.replace(" | None\n_Nested", "\n_Nested"), None)
                check(source + "late: Missing\n", None)
                check(source)

    def test_selected_provider_functions(self):
        path = self.lib / "sys.pyi"
        prefix = """import sys
from typing import Any, Mapping
version_info: tuple[int, int]
platform: str
labels: dict[str, int | None]
def allocate() -> int: ...
def read(obj: object, default: int = ...) -> int: ...
def inspect(object: Any, /) -> int: ...
def parse(data: Mapping[str, list[str]], /) -> str | None: ...
"""
        branches = """if sys.platform == "win32":
    def set_value(value: int, /) -> None: ...
else:
    def set_value(value: float, /) -> None: ...
"""
        for target, active in (("linux", "float"), ("win32", "int")):
            self.write(path, prefix + branches)
            self.check(platform=target)
            changed = prefix + branches.replace(f"value: {active}", "value: Missing")
            self.write(path, changed)
            self.check(None, platform=target)
            self.check(platform="win32" if target == "linux" else "linux")
            for suffix in (
                "def bad(arg: Unknown) -> int: ...", "def bad(arg: int) -> list[Missing]: ...",
                "def bad(arg: int, arg: int) -> int: ...", "def bad(x: int = ..., y: int) -> int: ...",
                "def bad(x: int = 0.5) -> int: ...", "def bad() -> int: return 1",
                "def bad() -> int: ...\n    hidden: Unknown", "def allocate() -> str: ...",
                "def int() -> str: ...", "def __getattr__(name: str) -> Any: ...",
                "def bad(x: int, /, /) -> int: ...", "def bad(x) -> int: ...",
                "def bad() -> int: ...  # type: ignore[misc]", "@unknown\ndef bad() -> int: ...",
                "def bad() -> str | Missing: ...", "def bad() -> Mapping[str]: ...",
                "def bad() -> list[list[list[list[list[int]]]]]: ...",
                "def bad(" + ", ".join(f"x{i}: int" for i in range(17)) + ") -> int: ...",
            ):
                with self.subTest(platform=target, suffix=suffix):
                    self.write(path, prefix + branches + suffix + "\n")
                    for reverse in (False, True):
                        self.check(None, platform=target, reverse=reverse)
            self.write(path, prefix + branches)
            self.check(platform=target, reverse=True)

    def test_target_provider_dependencies(self):
        self.write("left.pyi", CLIENTS["left.pyi"].replace(
            "sys.version_info >= (3, 12)", 'sys.platform == "linux"'))
        system = """import sys
from collections.abc import Sequence
from typing import Mapping, Any, Optional, Iterator, Iterable
version_info: tuple[int, int]
platform: str
streams: dict[str, Optional[Any]]
entries: Iterator[tuple[str, int]]
flags: Iterable[bool]
argv: list[str]
builtin_module_names: Sequence[str]
if sys.platform == "linux":
    paths: Mapping[str, list[str]]
else:
    from missing import Future
if sys.version_info >= (3, 13):
    unused: Missing
"""
        path = self.lib / "sys.pyi"
        self.write(path, system)
        self.check(platform="linux")
        self.check(None, platform="win32")
        self.check(None)
        for old, new in (
            ("import sys", "import sys as other"),
            ("from collections.abc import Sequence", ""),
            ("from collections.abc import Sequence", "from missing import Sequence"),
            ("from typing import Mapping", "from typing import Sequence as Mapping"),
            ("from typing import Mapping", "if sys.version_info >= (3, 13):\n    from typing import Mapping"),
            ("platform: str", 'if sys.platform == "linux":\n    platform: str'),
            ("platform: str", 'if sys.platform == "win32":\n    platform: str'),
            ("version_info:", "if sys.version_info >= (3, 12):\n    version_info:"),
            ("list[str]", "list[Missing]"),
            ("Sequence[str]", "Sequence[str, int]"),
            ("Mapping[str, list[str]]", "Mapping[str]"),
            ("paths:", "platform:"),
            ("(3, 13)", "(3, 12)"),
        ):
            with self.subTest(change=new):
                self.write(path, system.replace(old, new))
                self.check(None, platform="linux")
        filtered = system.replace("platform: str", "platform: str  # type: ignore[assignment]")
        self.write(path, filtered)
        self.check(platform="linux")
        for suffix in ("from missing import Unused  # type: ignore[misc]",
                       "extra: Unknown  # type: ignore[override]",
                       "extra: int  # type: ignore[assignment]",
                       "from missing import Unused", "str: int", "tuple: int", "sys: str",
                       "Sequence: str", "argv: int", "unused: Unknown", "unused: int = 1",
                       "def unused() -> Missing: ...", "platform = argv"):
            with self.subTest(extra=suffix):
                self.write(path, system + suffix + "\n")
                self.check(None, platform="linux")

        self.write(path, system)
        facade = "collections/abc.pyi"
        for change in ("Sequence", "Mapping as Sequence"):
            self.write(self.lib / facade, LIBRARY[facade].replace("Sequence as Sequence", change))
            self.check(None, platform="linux")
        self.write(self.lib / facade, LIBRARY[facade])
        self.check(reverse=True, platform="linux")

    def test_selected_root_cycle(self):
        # typing -> relay -> abc -> typing. The forwarding peer is part
        # of the proof even though neither client imports it directly.
        versions = self.cwd / self.lib / "VERSIONS"
        versions.write_text(versions.read_text() + "relay: 3.0-\n")
        relay = "from abc import ABCMeta as ABCMeta\n"
        self.write(self.lib / "relay.pyi", relay)
        source = LIBRARY["typing.pyi"].replace("from abc import ABCMeta", """import sys
if sys.version_info >= (3, 13):
    from future import ABCMeta
else:
    from relay import ABCMeta""")
        source = source.replace("Final = 0", """if sys.version_info >= (3, 12):
    Final = 0
else:
    Final = unknown()""")
        self.write(self.lib / "typing.pyi", source)
        abc = LIBRARY["abc.pyi"].replace("class ABC(metaclass=ABCMeta): ...", """import sys
if sys.version_info >= (3, 12):
    class ABC(metaclass=ABCMeta): ...
else:
    class ABC(Missing): ...""")
        self.write(self.lib / "abc.pyi", abc)
        self.check()
        for bad in (relay + "def unused() -> Missing: ...\n",
                    relay + "from absent import Unknown as Unknown\n",
                    relay + "from typing import Key as Key\n",
                    relay + "from typing import Any as ABCMeta\n",
                    "from abc import ABCMeta\n",
                    "from relay import ABCMeta as ABCMeta\n",
                    "from typing import Any as ABCMeta\n",
                    "class ABCMeta(type): ...\n"):
            with self.subTest(relay=bad):
                self.write(self.lib / "relay.pyi", bad)
                for reverse in (False, True):
                    self.check(None, reverse=reverse)
        self.write(self.lib / "relay.pyi", relay)
        for bad in (source.replace("3, 13", "3, 12"),
                    source.replace("3, 12", "3, 13"),
                    source.replace("import sys", "import sys as other"),
                    source + "sys = 0\n",
                    source + "if sys.version_info >= (3, 12):\n    unused: Missing\n"):
            self.write(self.lib / "typing.pyi", bad)
            self.check(None)
        self.write(self.lib / "typing.pyi", source)
        self.write("duplicate/relay.pyi", relay)
        self.check(None, extra=("--dependency-root", "duplicate"))
        self.check(reverse=True)

    def test_optional_facade(self):
        self.write("main.py", "from typing import Final\nx: Final[int] = 1\n")
        self.write("other.py", "")
        for path in ("collections/abc.pyi", "collections/__init__.pyi", "sys.pyi"):
            (self.cwd / self.lib / path).unlink()
        # mypy requires these bootstrap files even for unrelated clients.
        native = self.run_tool(ROOT.parent / "check", "--cli", "--dependency-root", self.lib, "main.py")
        self.assertEqual(native, (0, "", "SUPPORTED\n"))
        self.write(self.lib / "sys.py", "version_info = (3, 12)\n")
        self.check(None)
        (self.cwd / self.lib / "sys.py").unlink()
        self.write("other.py", "from collections.abc import Mapping\n")
        self.check(None)
        self.write("other.py", "import sys\nif sys.version_info >= (3, 12):\n    x: int = 1\n")
        self.check(None)

    def test_root_budget_and_inactive_rows(self):
        prefix = "import sys\nif sys.version_info >= (3, 13):\n"
        inactive = "    from future import Missing\n"
        path = self.lib / "typing.pyi"
        self.write(path, prefix + inactive * 300 + LIBRARY["typing.pyi"])
        self.check()
        self.write(path, prefix + inactive * 4096 + LIBRARY["typing.pyi"])
        self.check(None)

    def test_contract_directive_locations(self):
        signature = "    def get(self, key: Key, default: Value, /) -> Value: ...  # type: ignore[misc]"
        lines = ["    def get(self, key: Key,", "        default:", "        Value, /", "    ) -> Value: ..."]
        for row in range(len(lines)):
            changed = lines.copy()
            changed[row] += "  # type: ignore[override, misc]"
            self.write(self.lib / "typing.pyi", LIBRARY["typing.pyi"].replace(signature, "\n".join(changed)))
            with self.subTest(row=row):
                self.check("" if row == 1 else None)
        valid = ("misc", "misc,override", "override,assignment,misc,overload-cannot-match")
        invalid = ("override", "overload-cannot-match", "misc-extra", "misc,unknown",
                   "misc,override,assignment,misc,misc", "misc" + ",overload-cannot-match" * 3)
        for code in valid + invalid:
            self.write(self.lib / "typing.pyi", LIBRARY["typing.pyi"].replace("ignore[misc]", f"ignore[{code}]"))
            with self.subTest(code=code):
                self.check("" if code in valid else None)

    def test_directives_do_not_prove_guards_or_edges(self):
        system = "version_info: tuple[int, int]  # type: ignore[misc]\n"
        facade = "from typing import Mapping as Mapping  # type: ignore[override,misc]\n"
        self.write(self.lib / "sys.pyi", system)
        self.write(self.lib / "collections/__init__.pyi", facade)
        self.check()
        for bad in (system.replace("int", "str"), system.replace("[misc]", ""),
                    system.replace("[misc]", "[misc"), system.replace("[misc]", "[unknown]"),
                    system + "def unrelated() -> Missing: ...  # type: ignore[misc]\n"):
            self.write(self.lib / "sys.pyi", bad)
            self.check(None)
        self.write(self.lib / "sys.pyi", system)
        for bad in (facade.replace("typing", "missing"), facade + "class Extra: ...  # type: ignore[misc]\n"):
            self.write(self.lib / "collections/__init__.pyi", bad)
            self.check(None, reverse=True)
        self.write(self.lib / "collections/__init__.pyi", facade)
        self.check(reverse=True)

    def test_complete_contract_and_restore(self):
        for name, old, new in (
            ("abc.pyi", "-> Cls", "-> type"),
            ("abc.pyi", "from typing", "from elsewhere"),
            ("typing.pyi", "from abc", "from typing"),
            ("typing.pyi", "-> Value", "-> Key"),
            ("typing.pyi", "ignore[misc]", "ignore[assignment]"),
            ("typing.pyi", "Final = 0", "Final = object()"),
            ("typing.pyi", "covariant=True", "covariant=False"),
            ("builtins.pyi", "class bool(int)", "class bool(str)"),
            ("builtins.pyi", "-> bool: ...", "-> int: ..."),
            ("builtins.pyi", "item: V", "item: str"),
            ("builtins.pyi", "__ge__", "__lt__"),
            ("_typeshed.pyi", "__key: K", "__key: int"),
            ("sys.pyi", "tuple[int, int]", "str"),
            ("collections/__init__.pyi", "", "class Unproved: ...\n"),
            ("collections/abc.pyi", "(3, 13)", "(3, 12)"),
            ("collections/abc.pyi", "(3, 13)", "(3, minor)"),
            ("collections/abc.pyi", "Sequence as Sequence", "Mapping as Mapping"),
            ("collections/abc.pyi", "from typing", "from collections"),
        ):
            with self.subTest(name=name, change=new):
                self.assertIn(old, LIBRARY[name])
                self.write(self.lib / name, LIBRARY[name].replace(old, new))
                self.check(None)
                self.write(self.lib / name, LIBRARY[name])
        self.check()

    def test_large_contract(self):
        # Keep a required binding last so checking just a prefix cannot pass.
        base = LIBRARY["typing.pyi"].replace("Final = 0\n", "")
        for lines in (257, 1024, 4096, 4097):
            with self.subTest(lines=lines):
                variables = "".join(f'T{i} = TypeVar("T{i}")\n'
                                    for i in range(lines - len(base.splitlines()) - 2))
                prefix = base + variables
                self.write(self.lib / "typing.pyi", prefix + 'Last = TypeVar(\n    "Last")\nFinal = 0\n')
                self.check(None if lines > 4096 else "")
                if lines <= 4096:
                    self.write(self.lib / "typing.pyi", prefix + 'Final = 0\nLast = TypeVar("Wrong")\n')
                    self.check(None, reverse=True)

    def test_contract_bytes(self):
        base = LIBRARY["builtins.pyi"]
        size = 256 * 1024
        padded = base + "#é" + "x" * (size - len((base + "#é").encode()))
        self.write(self.lib / "builtins.pyi", padded)
        self.check()
        self.write(self.lib / "builtins.pyi", padded + "x")
        self.check(None)

    def test_component_refusal(self):
        for name, text in (
            ("right.pyi", CLIENTS["right.pyi"] + "def unused() -> Unknown: ...\n"),
            ("left.pyi", CLIENTS["left.pyi"].replace("3, 12", "3, limit")),
            ("left.pyi", CLIENTS["left.pyi"].replace("import Right", "import Missing")),
            ("main.py", "from typing import IO\n" + CLIENTS["main.py"]),
            ("other.py", "from collections.abc import Generator\n" + CLIENTS["other.py"]),
        ):
            with self.subTest(name=name, text=text):
                self.write(name, text)
                self.check(None)
                self.write(name, CLIENTS[name])

    def test_no_implicit_string_methods(self):
        self.write("main.py", CLIENTS["main.py"] + 's = "X" in "XYZ"\n')
        self.check(None)
        self.write("main.py", CLIENTS["main.py"] + 's = "X".lower()\n')
        self.check(None)

    def test_single_origin(self):
        for path, args in (
            ("typing.pyi", ()),
            ("src/abc.py", ("--source-root", "src")),
            ("second/sys.pyi", ("--dependency-root", "second")),
            ("second/collections/abc.pyi", ("--dependency-root", "second")),
            ("reduced/stdlib/typing/__init__.pyi", ()),
            ("reduced/stdlib/builtins.py", ()),
        ):
            with self.subTest(path=path):
                self.write(path, LIBRARY.get(Path(path).name, ""))
                self.check(None, extra=args)
                (self.cwd / path).unlink()
        for name in ("typing.pyi", "builtins.pyi"):
            self.write(Path("duplicate") / name, LIBRARY[name])
        self.check(None, extra=("--dependency-root", "duplicate"))
        (self.cwd / self.lib / "abc.pyi").rename(self.cwd / "second/abc.pyi")
        self.check(None, extra=("--dependency-root", "second"))


if __name__ == "__main__":
    unittest.main()
