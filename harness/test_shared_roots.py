"""A reduced, self-contained Python 3.12 library, not a full typeshed run."""
from importlib.metadata import version
import os
from pathlib import Path
import subprocess
import tempfile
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
        status = int(bool(expected))
        self.assertEqual(native, (status, expected, "SUPPORTED\n"))
        if os.getenv("VERIFY_MYPY") == "1":
            self.assertEqual(version("mypy"), "1.20.2")
            oracle = self.run_tool(MYPY, *FLAGS, *target, "--custom-typeshed-dir", "reduced",
                                   "--no-silence-site-packages", "--no-incremental",
                                   "--cache-dir=/dev/null", *clients)
            self.assertEqual(oracle, (status, expected, ""))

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
