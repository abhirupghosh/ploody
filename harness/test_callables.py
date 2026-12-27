"""Positional callbacks; VERIFY_MYPY=1 also runs the pinned CLI."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT


class Callables(unittest.TestCase):
    def check(self, source, expected="", *, reference=None, library=None):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "main.py").write_text(source)
            Path(tmp, "empty.ini").write_text("[mypy]\n")
            if library:
                Path(tmp, "library.py").write_text(library)

            def run(*args):
                p = subprocess.run([*args, "main.py"], cwd=tmp, env=ENV,
                                   text=True, capture_output=True, timeout=15)
                return p.returncode, p.stdout, p.stderr

            actual = run(ROOT.parent / "check", "--cli")
            if expected is None:
                self.assertEqual(actual, (3, "", "UNSUPPORTED\n"))
            else:
                reference = expected
                self.assertEqual(actual, (int(": error:" in expected), expected, "SUPPORTED\n"))
            if reference is not None and os.getenv("VERIFY_MYPY") == "1":
                self.assertEqual(run(MYPY, *FLAGS), (int(": error:" in reference), reference, ""))

    def test_variance_and_defaults(self):
        self.check("""import typing
class A: pass
class B(A): pass
def convert(x: A, n: int = 1) -> B: return B()
def take(f: typing.Callable[[B], A]) -> A: return f(B())
def factory() -> typing.Callable[[B], A]: return convert
a: A = take(convert)
b: A = factory()(B())
""")
        self.check("""from typing import Callable
class A: pass
class B(A): pass
def narrow(x: B) -> B: return x
def wide(x: A) -> A: return x
def pair(x: A, y: int) -> B: return B()
def take(f: Callable[[A], B]) -> B: return f(A())
take(narrow)
take(wide)
take(pair)
""", ''.join(
            f'main.py:{row}:6: error: Argument 1 to "take" has incompatible type '
            f'"Callable[{got}]"; expected "Callable[[A], B]"  [arg-type]\n'
            for row, got in enumerate(("[B], B", "[A], A", "[A, int], B"), 8)
        ))

    def test_aliases_and_nested_generics(self):
        self.check("""import typing as t
from typing import Callable as Fn
def convert(data: dict[str, int]) -> int: return 1
def use(fn: Fn[[dict[str, int]], int], data: dict[str, int]) -> int:
    return fn(data)
cb: t.Callable[[dict[str, int]], int] = convert
reveal_type(use(cb, {"a": 1}))
""", 'main.py:7:13: note: Revealed type is "int"\n')

    def test_invocation(self):
        self.check("""from typing import Callable
def run(cb: Callable[[int], str]) -> int:
    reveal_type(cb)
    cb()
    cb(1, 2)
    cb(value=1)
    cb("bad")
    return cb(1)
""", '''main.py:3:17: note: Revealed type is "def (int) -> str"
main.py:4:5: error: Too few arguments  [call-arg]
main.py:5:5: error: Too many arguments  [call-arg]
main.py:6:5: error: Unexpected keyword argument "value"  [call-arg]
main.py:7:8: error: Argument 1 has incompatible type "str"; expected "int"  [arg-type]
main.py:8:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
''')

    def test_nested_and_ellipsis(self):
        self.check("""from typing import Callable
def text(n: int) -> str: return "ok"
def higher(f: Callable[[Callable[[int], str]], str]) -> str: return f(text)
def apply(cb: Callable[[int], str]) -> str: return cb(1)
def flexible(cb: Callable[..., str]) -> str: return cb(1, x=True)
def empty() -> None: pass
cb = empty  # type: Callable[[], None]
cb()
reveal_type(higher(apply))
reveal_type(flexible(text))
""", '''main.py:9:13: note: Revealed type is "str"
main.py:10:13: note: Revealed type is "str"
''')

    def test_assignment_and_return(self):
        self.check("""from typing import Callable
def f(x: str) -> int: return 1
g: Callable[[int], int] = f
def make() -> Callable[[str], str]: return f
def use(cb: Callable[[], None]) -> int: return cb()
""", '''main.py:3:27: error: Incompatible types in assignment (expression has type "Callable[[str], int]", variable has type "Callable[[int], int]")  [assignment]
main.py:4:44: error: Incompatible return value type (got "Callable[[str], int]", expected "Callable[[str], str]")  [return-value]
main.py:5:48: error: Function does not return a value (it only ever returns None)  [func-returns-value]
main.py:5:48: error: Incompatible return value type (got "None", expected "int")  [return-value]
''')

    def test_exported_identity(self):
        self.check("""from library import Item, visit
def accept(x: Item) -> int: return 1
reveal_type(visit(accept))
""", 'main.py:3:13: note: Revealed type is "int"\n', library="""from typing import Callable
class Item: pass
def visit(cb: Callable[[Item], int]) -> int: return cb(Item())
""")

    def test_generic_and_typed_dict_callback(self):
        library = """from typing import Callable as Fn, TypeVar, TypedDict
T = TypeVar("T")
class Row(TypedDict):
    n: int
def identity(x: T) -> T: return x
def visit(cb: Fn[[Row], int], row: Row) -> int: return cb(identity(row))
"""
        caller = """from library import Row as Item, visit, identity as echo
def accept(x: object) -> bool: return True
def read(x: Item) -> int: return x["n"]
row = Item(n=1)
reveal_type(visit(accept, row))
reveal_type(visit(read, echo(row)))
"""
        self.check(caller, 'main.py:5:13: note: Revealed type is "int"\n'
                           'main.py:6:13: note: Revealed type is "int"\n', library=library)
        self.check(caller + "visit(echo, row)\n", None, library=library)

    def test_shadowing_interface(self):
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp, "stubs", "typing.pyi")
            stub.parent.mkdir()
            for header, annotation in (("from typing import Callable as Fn", "Fn"),
                                       ("import typing as t", "t.Callable")):
                Path(tmp, "main.py").write_text(
                    f"{header}\nreveal_type(1)\ndef f(cb: {annotation}[[], int]) -> int: return cb()\n"
                )
                for shadow in (False, True):
                    if shadow:
                        stub.write_text("Callable: int\n")
                    else:
                        stub.unlink(missing_ok=True)
                    p = subprocess.run([ROOT.parent / "check", "--fixture", "main.py"],
                                       cwd=tmp, env=ENV, text=True, capture_output=True, timeout=15)
                    self.assertEqual((p.returncode, p.stdout, p.stderr),
                                     (3, "", "UNSUPPORTED\n") if shadow else
                                     (0, 'main:2: note: Revealed type is "Literal[1]?"\n', "SUPPORTED\n"))

    def test_atomic_unsupported(self):
        prefix = 'from typing import Callable\nreveal_type(1)\n'
        for source in (
            'f: Callable[[int], int] = lambda n: n',
            'def f(*, x: int) -> int: return x\ng: Callable[..., int] = f',
            'def f(cb: Callable[[int | str], int]) -> int: return cb(1)',
        ):
            with self.subTest(source=source):
                self.check(prefix + source, None,
                           reference='main.py:2:13: note: Revealed type is "Literal[1]?"\n')
        for source in (
            'f: Callable[[int], str]',
            'import typing\ntyping = 1\nf: typing.Callable[[int], str]',
            'from typing import Callable\nCallable = 1\nf: Callable[[int], str]',
            'from typing import Callable\nf: Callable[[Missing], int]',
            'from typing import Callable\nf: Callable[int, str]',
        ):
            with self.subTest(source=source):
                self.check('reveal_type(1)\n' + source, None)


if __name__ == "__main__":
    unittest.main()
