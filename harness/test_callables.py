"""Positional and forwarded callbacks; VERIFY_MYPY=1 also runs the pinned CLI."""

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

    def test_nested_calls(self):
        self.check("""class A:
    def f(self) -> None:
        def g(x: int) -> None:
            a = x  # type: A
        g(2)
        g(A())
""", '''main.py:4:17: error: Incompatible types in assignment (expression has type "int", variable has type "A")  [assignment]
main.py:6:11: error: Argument 1 to "g" has incompatible type "A"; expected "int"  [arg-type]
''')
        self.check("""def outer(x: object) -> None:
    def inner(y): pass
    inner()
    inner(x)
""", 'main.py:3:5: error: Missing positional argument "y" in call to "inner"  [call-arg]\n')
        self.check("""def outer() -> None:
    def take(x: int, y: str) -> None: pass
    take("s", 1)
""", '''main.py:3:10: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:3:15: error: Argument 2 to "take" has incompatible type "int"; expected "str"  [arg-type]
''')

    def test_nested_calls_refuse_incomplete_diagnostics(self):
        for params, args, arity in [
            ("x: int", '"s", 2', 'Too many arguments for "take"'),
            ("x: int, y: str", '"s"', 'Missing positional argument "y" in call to "take"'),
        ]:
            source = f'def outer() -> None:\n    def take({params}) -> None: pass\n    take({args})\n'
            self.check(source, None, reference=(
                f'main.py:3:5: error: {arity}  [call-arg]\n'
                'main.py:3:10: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]\n'))
        for name, prefix in [("int", ""), ("A", "class A: pass\n")]:
            row = 2 + int(bool(prefix))
            self.check(prefix + f'def outer({name}: str) -> None:\n    def inner(x: {name}) -> None: pass\n',
                       None, reference=(
                           f'main.py:{row}:18: error: Variable "{name}" is not valid as a type  [valid-type]\n'
                           f'main.py:{row}:18: note: See https://mypy.readthedocs.io/en/stable/common_issues.html#variables-vs-type-aliases\n'))

    def test_nested_binding_boundaries(self):
        head = "def outer(x: int) -> None:\n"
        decl = "    def g(y: int) -> None: pass\n"
        for body in ["    g(1)\n" + decl, "    def g() -> int: return x\n",
                     "    def x() -> None: pass\n", decl + decl,
                     "    if x:\n        def g() -> None: pass\n",
                     "    def g() -> None: return g()\n"]:
            self.check(head + body, None)
        for tail in ["g(bad)", "g(*bad)", "g(f'{bad}')", "g(x=bad)", "a = g",
                     "from typing import Any as int", "g = 1", "int = 2", "g('s', 1)"]:
            self.check(head + decl + "    g('s')\n    " + tail + "\n", None)

    def test_callable_instances(self):
        source = """class A:
    def __call__(self, x: int = 1) -> int: return x
class Child(A): pass
a = Child()
"""
        self.check(source + "a()\nvalue: int = Child()(x=2)\n")
        self.check(source + 'a("bad")\nChild()(1, 2)\n', '''main.py:5:3: error: Argument 1 to "__call__" of "A" has incompatible type "str"; expected "int"  [arg-type]
main.py:6:1: error: Too many arguments for "__call__" of "A"  [call-arg]
''')
        self.check(source + 'a("bad")\nChild()(*unknown)\n', None)
        for decorator in ("classmethod", "staticmethod", "property"):
            self.check(source.replace("    def", f"    @{decorator}\n    def"), None)

    def test_instance_call_does_not_prove_callback_compatibility(self):
        source = """from typing import Callable
class A:
    def __call__(self, x: int) -> int: return x
a = A()
"""
        self.check(source + "factory: Callable[[], A] = A\n")
        for tail in ("f: Callable[[int], int] = a", "f: Callable[[int], int] = A()",
                     "def f(x: Callable[[int], int]) -> None: pass\nf(a)",
                     "def f() -> Callable[[int], int]: return a"):
            self.check(source + tail + "\n", None, reference="")

    def test_extended_slots_require_a_direct_provider(self):
        typing = "Callable = 0\nTypeVar = 0\nOptional = 0\n"
        provider = """from typing import TypeVar, Optional
T = TypeVar("T")
def Arg(type: T = ..., name: Optional[str] = ...) -> T: ...
def DefaultArg(type: T = ..., name: Optional[str] = ...) -> T: ...
def VarArg(type: T = ...) -> T: ...
def KwArg(type: T = ...) -> T: ...
"""
        source = """from typing import Callable as C
from mypy_extensions import Arg as A
def use(cb: C[[A(int, 'x')], int]) -> None:
    cb(x=1)
    cb('bad')
"""
        error = 'main:5: error: Argument 1 has incompatible type "str"; expected "int"\n'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "stubs").mkdir()
            (root / "tmp").mkdir()
            stub = root / "stubs/mypy_extensions.pyi"
            (root / "stubs/typing.pyi").write_text(typing)

            def run(text, expected=None):
                (root / "main.py").write_text(text)
                p = subprocess.run([ROOT.parent / "check", "--fixture", "main.py"],
                                   cwd=tmp, env=ENV, text=True, capture_output=True, timeout=5)
                streams = ((3, "", "UNSUPPORTED\n") if expected is None else
                           (int(bool(expected)), expected, "SUPPORTED\n"))
                self.assertEqual((p.returncode, p.stdout, p.stderr), streams, text)

            run(source)
            for invalid in (
                "# " + provider.splitlines()[2] + "\n",
                provider.replace("def Arg", "def Other"),
                provider.replace("-> T", "-> str"),
                provider.replace("T = TypeVar", "T = Other"),
                provider.replace("from typing", "from fake"),
                provider.replace("def Arg", "@decorator\ndef Arg"),
                provider + "Arg = 1\n", provider + "other = Arg = 1\n",
                provider + "T = str\n", provider + provider.splitlines()[2] + "\n",
                provider + "def bad\n", provider + "abc =\n",
                provider + "def bad(x: int, x: int) -> None: ...\n",
                provider + "def bad(x: int = ..., y: str) -> None: ...\n",
                provider + "class Bad:\n", provider + "class Bad: ...\n    def f(self) -> int: ...\n",
                provider + "class Bad:\n    def f(self, self: str) -> int: ...\n",
            ):
                stub.write_text(invalid)
                run(source)
            stub.write_text(provider)
            for shadow in ("mypy_extensions.py", "mypy_extensions.pyi", "typing.pyi"):
                path = root / "tmp" / shadow
                path.write_text(typing if shadow == "typing.pyi" else provider)
                run(source)
                path.unlink()
            for invalid in (
                source.replace("Arg as A", "Arg"),
                source.replace("Arg as A", "Arg as A, KwArg as A"),
                source.replace("Arg as A", "Arg as C").replace("A(int", "C(int"),
                source.replace("def use", "A = 1\ndef use"),
                source.replace("def use", "def A"),
                source.replace("def use", "def __all__"),
                source.replace("def use", "def __getattr__"),
                source.replace("as C", "as __all__").replace("C[[", "__all__[["),
                source.replace("cb", "A"),
                source.replace("'x'", "unknown"),
                source.replace("A(int, 'x')", "A(int, 'x'), int"),
                source + "    cb(1, x=2)\n", source + "    cb(x=missing)\n",
                source + "    cb(*args)\n", source + "    reveal_type(cb)\n",
                source + "    cb = 0\n", source + "A = 1\n",
            ):
                run(invalid)
            run(source, error)
            for digits, separated, accepted in (
                (4300, False, True), (4301, False, False),
                (4300, True, False), (4301, True, False),
            ):
                number = ("_" if separated else "").join("1" * digits)
                expected = error if accepted else None
                ordinary = "from typing import Callable\ndef use(cb: Callable[[int], int]) -> None:\n"
                run(ordinary + f"    cb({number})\n", "" if accepted else None)
                for kind in ("Arg", "DefaultArg", "VarArg", "KwArg"):
                    prefix = source.split("    cb(")[0].replace("Arg as A", f"{kind} as A")
                    if kind in ("VarArg", "KwArg"):
                        prefix = prefix.replace("A(int, 'x')", "A(int)")
                    keyword = "" if kind == "VarArg" else "x="
                    run(prefix + f"    cb({keyword}{number})\n", "" if accepted else None)
                stub.write_text(provider + f"def unused(x: int = {number}) -> int: ...\n")
                run(source, expected)
                stub.write_text(provider)
            for operand in ("-1", "+1", "x=-0", "x=+0"):
                run(source + f"    cb({operand})\n")
            run(source.replace("Arg as A", "DefaultArg as A").replace("cb(x=1)", "cb()"), error)
            rest = source.replace("A(int, 'x')", "A(int)")
            run(rest.replace("Arg as A", "VarArg as A").replace("cb(x=1)", "cb(1, -1)"))
            run(rest.replace("Arg as A", "KwArg as A") + "    cb(x=1, y=+1)\n")
            run(rest.replace("Arg as A", "VarArg as A").replace("cb(x=1)", "cb(1, 2)"), error)
            run(rest.replace("Arg as A", "KwArg as A").replace("cb('bad')", "cb(y=2, z=3)"), "")

    def test_nested_callable_conversions_refuse_atomically(self):
        source = """from typing import Callable
class A:
    def __call__(self, x: int) -> int: return x
class Child(A): pass
def factory() -> A: return A()
"""
        callback = "Callable[[int], int]"
        nested = f"Callable[[], {callback}]"
        for tail in (
            f"f: {nested} = A",
            f"g: {nested} = factory",
            f"f: {nested} = Child",
            f"make: Callable[[], A] = factory\nf: {nested} = make",
            f"def make() -> {nested}: return factory",
            f"def take(f: {nested}) -> None: pass\ntake(factory)",
            f"def take(f: {callback}) -> int: return f(1)\ng: Callable[[A], int] = take",
            f"def make() -> Callable[[], A]: return factory\ng: Callable[[], {nested}] = make",
        ):
            with self.subTest(tail=tail):
                self.check(source + tail + "\n", None, reference="")
        self.check(source + f"A()()\nf: {nested} = factory\n", None)
        self.check(source + "f: Callable[[], A] = factory\n")
        self.check(source + "def make() -> int: return 1\nf: Callable[[], str] = make\n",
                   'main.py:7:24: error: Incompatible types in assignment (expression has type "Callable[[], int]", variable has type "Callable[[], str]")  [assignment]\n')

    def test_repeated_nominal_bounds(self):
        source = """from typing import TypeVar
T = TypeVar('T')
class Left: pass
class Right: pass
class Mid(Right): pass
class One(Mid, Left): pass
class Two(Left, Right): pass
class Three(Left, Mid): pass
def pick(a: T, b: T) -> T: return a
"""
        self.check(source + """def take(x: Left) -> None: pass
take(pick(Two(), One()))
""")
        self.check(source.replace("return a", "pass") + """reveal_type(pick(One(), Two()))
reveal_type(pick(Two(), One()))
reveal_type(pick(One(), Three()))
reveal_type(pick(Three(), One()))
def take(x: Left) -> None: pass
take(pick(One(), Two()))
""", '''main.py:9:1: error: Missing return statement  [empty-body]
main.py:10:13: note: Revealed type is "main.Right"
main.py:11:13: note: Revealed type is "main.Left"
main.py:12:13: note: Revealed type is "main.Mid"
main.py:13:13: note: Revealed type is "main.Mid"
main.py:15:6: error: Argument 1 to "take" has incompatible type "Right"; expected "Left"  [arg-type]
''')
        self.check(source + """reveal_type(pick(One(), Two()))
reveal_type(pick(b=One(), a=Two()))
""", None, reference='''main.py:10:13: note: Revealed type is "main.Right"
main.py:11:13: note: Revealed type is "main.Left"
''')

    def test_contextual_lambdas(self):
        self.check("""from typing import Callable
x: str = "outer"
f: Callable[[int], int] = lambda x: x + 1
reveal_type(f)
reveal_type(x)
f("bad")
f(x=1)
f()
f(1, 2)
""", """main.py:4:13: note: Revealed type is "def (int) -> int"
main.py:5:13: note: Revealed type is "str"
main.py:6:3: error: Argument 1 has incompatible type "str"; expected "int"  [arg-type]
main.py:7:1: error: Unexpected keyword argument "x"  [call-arg]
main.py:8:1: error: Too few arguments  [call-arg]
main.py:9:1: error: Too many arguments  [call-arg]
""")
        self.check("""from typing import Callable
def add(n: int) -> Callable[[int], int]:
    return lambda x: x + n
reveal_type(add(1)(2))
def apply(f: Callable[[int, int], int]) -> int: return f(1, 2)
reveal_type(apply(lambda a, b: a + b))
make = lambda: 7
reveal_type(make)
reveal_type(make())
""", """main.py:4:13: note: Revealed type is "int"
main.py:6:13: note: Revealed type is "int"
main.py:8:13: note: Revealed type is "def () -> int"
main.py:9:13: note: Revealed type is "int"
""")
        self.check("""from typing import Callable
def factory() -> Callable[[int], str]:
    return lambda x: x
""", """main.py:3:12: error: Incompatible return value type (got "Callable[[int], int]", expected "Callable[[int], str]")  [return-value]
main.py:3:22: error: Incompatible return value type (got "int", expected "str")  [return-value]
""")

    def test_immediate_lambda(self):
        self.check("""x: str = "outer"
reveal_type((lambda x: x)(1))
reveal_type((lambda a, b: a + b)(1, 2))
reveal_type((lambda x: x)(x))
(lambda x, y: x + y)(1, "")
f: str = (lambda x: x + 1)(1)
""", """main.py:2:13: note: Revealed type is "Literal[1]?"
main.py:3:13: note: Revealed type is "int"
main.py:4:13: note: Revealed type is "str"
main.py:5:19: error: Unsupported operand types for + ("int" and "str")  [operator]
main.py:6:10: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
""")

    def test_lambda_provider(self):
        library = """from typing import Callable
def apply(f: Callable[[str], str]) -> str: return f("Hi")
"""
        self.check("""from library import apply
reveal_type(apply(lambda word: word + "!"))
""", 'main.py:2:13: note: Revealed type is "str"\n', library=library)
        self.check("""from library import apply
apply(lambda word: word)
""", """main.py:2:7: error: Argument 1 to "apply" has incompatible type "Callable[[str], str]"; expected "Callable[[str], int]"  [arg-type]
main.py:2:20: error: Incompatible return value type (got "str", expected "int")  [return-value]
""", library=library.replace("str]) -> str", "int]) -> int"))

    def test_lambda_atomic_refusal(self):
        prefix = """from typing import Callable
n: int = "bad"
"""
        error = 'main.py:2:10: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
        for line in ("f = lambda x: x", "f = lambda: None",
                     "f: Callable[..., int] = lambda *xs: 1",
                     "f: Callable[[int], int] = lambda y: (lambda: y)()",
                     "(lambda *, x: x)(x=1)"):
            with self.subTest(line=line):
                self.check(prefix + line + "\n", None, reference=error)
        self.check(prefix + "f: Callable[[int], int] = lambda x=0: x\n", None,
                   reference=error + "main.py:3:27: error: Cannot infer type of lambda  [misc]\n")
        self.check(prefix + "f: Callable[[int], int] = lambda a, b: a\n", None)
        self.check(prefix + "f: Callable[[int, int], int] = lambda a, a: a\n", None)
        self.check(prefix + "from library import apply\napply(lambda x: x)\n", None,
                   reference=error, library="""from typing import Callable, Any
def apply(f: Callable[[Any], Any]) -> Any: return f(0)
""")

    def test_starred_argument_error_order(self):
        self.check("""def zero() -> None: pass
zero(*(1,), x=2)
zero(x=2, *(1, 3), z=4)
zero(1, 2, x=3)
zero(x=1, *[2])
def one(x: int) -> None: pass
one(x=2, *("bad", 1), typo=3)
one(*(1, 2), x=3)
one(*(), typo=4)
def two(a: int, b: str) -> None: pass
two(*(1, 2, 3), b="x", a=3, oops=1)
""", """main.py:2:1: error: Too many arguments for "zero"  [call-arg]
main.py:2:1: error: Unexpected keyword argument "x" for "zero"  [call-arg]
main.py:3:1: error: Too many arguments for "zero"  [call-arg]
main.py:3:1: error: Unexpected keyword argument "x" for "zero"  [call-arg]
main.py:3:1: error: Unexpected keyword argument "z" for "zero"  [call-arg]
main.py:4:1: error: Too many arguments for "zero"  [call-arg]
main.py:4:1: error: Unexpected keyword argument "x" for "zero"  [call-arg]
main.py:5:1: error: Unexpected keyword argument "x" for "zero"  [call-arg]
main.py:7:1: error: Too many arguments for "one"  [call-arg]
main.py:7:1: error: Unexpected keyword argument "typo" for "one"  [call-arg]
main.py:7:1: error: "one" gets multiple values for keyword argument "x"  [misc]
main.py:7:11: error: Argument 1 to "one" has incompatible type "*tuple[str, int]"; expected "int"  [arg-type]
main.py:8:1: error: Too many arguments for "one"  [call-arg]
main.py:8:1: error: "one" gets multiple values for keyword argument "x"  [misc]
main.py:9:1: error: Unexpected keyword argument "typo" for "one"  [call-arg]
main.py:11:1: error: Too many arguments for "two"  [call-arg]
main.py:11:1: error: Unexpected keyword argument "oops" for "two"  [call-arg]
main.py:11:1: error: "two" gets multiple values for keyword argument "a"  [misc]
main.py:11:1: error: "two" gets multiple values for keyword argument "b"  [misc]
main.py:11:6: error: Argument 1 to "two" has incompatible type "*tuple[int, int, int]"; expected "str"  [arg-type]
""")

    def test_starred_arguments(self):
        self.check("""def emit(head: int, *tail: str) -> None: pass
emit(*(1, 'a'), *('b',))
emit(*(1, 2, 3))
emit(*(1, 'x'), 4)
emit(*())
items: list[str] = []
emit(*items)
""", """main.py:3:7: error: Argument 1 to "emit" has incompatible type "*tuple[int, int, int]"; expected "str"  [arg-type]
main.py:4:17: error: Argument 2 to "emit" has incompatible type "int"; expected "str"  [arg-type]
main.py:5:1: error: Too few arguments for "emit"  [call-arg]
main.py:7:7: error: Argument 1 to "emit" has incompatible type "*list[str]"; expected "int"  [arg-type]
""")
        self.check("""def pair(x: int, y: str) -> None: pass
pair(y='ok', *[2])
pair(*('x', 2))
pair(*())
pair(y='ok', *(2,))
""", """main.py:2:1: error: "pair" gets multiple values for keyword argument "y"  [misc]
main.py:2:15: error: Argument 1 to "pair" has incompatible type "*list[int]"; expected "str"  [arg-type]
main.py:3:7: error: Argument 1 to "pair" has incompatible type "*tuple[str, int]"; expected "int"  [arg-type]
main.py:3:7: error: Argument 1 to "pair" has incompatible type "*tuple[str, int]"; expected "str"  [arg-type]
main.py:4:1: error: Missing positional argument "y" in call to "pair"  [call-arg]
""")
        self.check("""from typing import Any
def log(x: int, *, mode: str) -> None: pass
def post(data: Any) -> None:
    log(mode='info', *data)
log(mode='info', *[1])
""")
        prefix = "def take(x: int) -> None: pass\ntake('oops')\n"
        for tail in ("take(*3)", "take(**{'x': 1})", "take(*(1,), **{})",
                     "def forward(*xs: int) -> None: take(*xs)"):
            with self.subTest(tail=tail):
                self.check(prefix + tail + "\n", None)

    def test_conditional_signatures(self):
        self.check("""from typing import Any
enabled: Any = None
if enabled:
    def save(key: int) -> None: pass
else:
    def save(label: str = 'a') -> None: pass
save("wrong")
class File:
    if enabled:
        def write(self, size: int) -> None: pass
    else:
        def write(self, size): pass
""",
            'main.py:6:5: error: All conditional function variants must have identical signatures  [misc]\n'
            'main.py:6:5: note: Original:\n'
            'main.py:6:5: note:     def save(key: int) -> None\n'
            'main.py:6:5: note: Redefinition:\n'
            'main.py:6:5: note:     def save(label: str = ...) -> None\n'
            'main.py:7:6: error: Argument 1 to "save" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:12:9: error: All conditional function variants must have identical signatures  [misc]\n'
            'main.py:12:9: note: Original:\n'
            'main.py:12:9: note:     def write(self: File, size: int) -> None\n'
            'main.py:12:9: note: Redefinition:\n'
            'main.py:12:9: note:     def write(self: File, size: Any) -> Any\n'
        )

    def test_conditional_receivers(self):
        self.check("""from typing import Any
enabled: Any = None
class Box:
    if enabled:
        def put(self, count: int) -> None: pass
        put(enabled, 'bad')
    put(enabled, 'oops')
Box().put('no')
""",
            'main.py:6:22: error: Argument 2 to "put" of "Box" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:7:18: error: Argument 2 to "put" of "Box" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:8:11: error: Argument 1 to "put" of "Box" has incompatible type "str"; expected "int"  [arg-type]\n'
        )

    def test_conditional_duplicates(self):
        self.check("""from typing import Any
flag: Any = None
if flag:
    def choose(): pass
def choose(): pass
class Counter:
    if flag:
        def count(self): pass
    def count(self): pass
""",
            'main.py:5:1: error: Name "choose" already defined on line 4  [no-redef]\n'
            'main.py:9:5: error: Name "count" already defined on line 8  [no-redef]\n'
        )

    def test_conditional_bodies(self):
        self.check("""from typing import Any
flag: Any = None
if flag:
    def adjust(value: int) -> None:
        "bad" + value
else:
    def adjust(value: int) -> None:
        value + "bad"
        if int():
            value = "bad"
""",
            'main.py:5:17: error: Unsupported operand types for + ("str" and "int")  [operator]\n'
            'main.py:8:17: error: Unsupported operand types for + ("int" and "str")  [operator]\n'
            'main.py:10:21: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
        )

    def test_conditional_scope(self):
        prefix = "from typing import Any\nflag: Any = None\n"
        branch = "if flag:\n    def take(x: int) -> None: pass\n"
        self.check(prefix + branch + "    take(1)\nelse:\n    def take(x: int) -> None: pass\ntake(2)\n")
        self.check(prefix + "take(3)\n" + branch, None,
                   reference='main.py:3:1: error: Name "take" is used before definition  [used-before-def]\n')
        self.check(prefix + "class C:\n    if flag:\n        def go(self): pass\nC().go(1)\n", None,
                   reference='main.py:6:1: error: Too many arguments for "go"  [call-arg]\n')
        for suffix in [
            "if flag:\n    def take(*items: int) -> None: pass\n",
            "if flag:\n    def take(x: int, /) -> None: pass\n",
            "if flag:\n    def take(*, n: int) -> None: pass\n",
            "if flag:\n    def take(x: int) -> None: pass\n    other = 1\n",
            "flag2 = bool()\nif flag2:\n    def take() -> None: pass\n",
            "class Box:\n    flag: bool = True\n    if flag:\n        def take(self) -> None: pass\n",
        ]:
            with self.subTest(suffix=suffix):
                self.check(prefix + "bad: str = 1\n" + suffix, None, reference=(
                    'main.py:3:12: error: Incompatible types in assignment '
                    '(expression has type "int", variable has type "str")  [assignment]\n'
                ))

    def test_constrained_text_subtypes(self):
        self.check("""from typing import TypeVar
V = TypeVar("V", int, str)
class Word(str): pass
class Label(str):
    pass
def choose(a: V, b: V) -> V: return a
def echo(x: V) -> V: return x
def narrow(x: Word) -> None: pass
reveal_type(choose(Word(), Label()))
reveal_type(choose("x", Word()))
reveal_type(echo(x=Word()))
reveal_type(echo(True))
narrow(echo(Word()))
reveal_type(choose(Word(), 1))
reveal_type(echo(Word()))
""", """main.py:9:13: note: Revealed type is "str"
main.py:10:13: note: Revealed type is "str"
main.py:11:13: note: Revealed type is "str"
main.py:12:13: note: Revealed type is "int"
main.py:13:8: error: Argument 1 to "narrow" has incompatible type "str"; expected "Word"  [arg-type]
main.py:14:13: error: Value of type variable "V" of "choose" cannot be "object"  [type-var]
main.py:14:13: note: Revealed type is "object"
main.py:15:13: note: Revealed type is "str"
""")
        self.check("""from typing import TypeVar
V = TypeVar("V", str, bytes)
class Blob(bytes): pass
def echo(x: V) -> V: pass
def consume(x: bytes) -> None: pass
consume(echo(Blob()))
consume(echo("x"))
""", """main.py:4:1: error: Missing return statement  [empty-body]
main.py:7:9: error: Argument 1 to "consume" has incompatible type "str"; expected "bytes"  [arg-type]
""")

    def test_constrained_text_refusal_is_atomic(self):
        prefix = """from typing import TypeVar
V = TypeVar("V", str, bytes)
class Word(str): pass
class Raw(bytes): pass
def choose(a: V, b: V) -> V: return a
reveal_type(choose(Word(), Word()))
"""
        note = 'main.py:6:13: note: Revealed type is "str"\n'
        self.check(prefix + "reveal_type(choose(Word(), Raw()))\n", None,
                   reference=note + """main.py:7:13: error: Value of type variable "V" of "choose" cannot be "Sequence[object]"  [type-var]
main.py:7:13: note: Revealed type is "typing.Sequence[object]"
""")
        for tail in ('Word("value")', 'class Child(Word): pass', 'class Rich(str):\n    field: int'):
            with self.subTest(tail=tail):
                self.check(prefix + tail + "\n", None, reference=note)

    def test_replacing_decorators(self):
        fixed = """from typing import Callable, Any
def d(x) -> Callable[[str], int]: return x
@d
def g(a:int)->int:return a
"""
        self.check(fixed + """g("a")
g(1)
g()
g("a", 1)
label: str = g("a")
""", """main.py:6:3: error: Argument 1 to "g" has incompatible type "int"; expected "str"  [arg-type]
main.py:7:1: error: Too few arguments for "g"  [call-arg]
main.py:8:1: error: Too many arguments for "g"  [call-arg]
main.py:9:14: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
""")
        dynamic = fixed.replace("Callable[[str], int]", "Any")
        self.check(dynamic + 'g(1+"bad")\n',
                   'main.py:5:5: error: Unsupported operand types for + ("int" and "str")  [operator]\n')
        self.check(dynamic.replace("def d(", "def before() -> None:\n    g()\ndef d(") + 'g("a", more=1)\n')
        self.check("def erase(fn): pass\n@erase\ndef g(x: int) -> int: return x\ng()\n")
        for source in (fixed, dynamic):
            for variant in (
                "g(1)\n" + source,
                source.replace("@d", "d = 42\n@d"),
                source.replace("@d", "@d\n@d"),
                source.replace("d(x)", "d(*, x)"),
                source + "g = 42\n",
                source + "h: Callable[[int], int] = g\n",
                source + "g(x=1, x=2)\n",
            ):
                with self.subTest(variant=variant):
                    self.check(variant, None)

    def test_identity_decorators(self):
        prefix = """from typing import TypeVar
T = TypeVar("T")
def keep(x: T) -> T:
    return x
"""
        self.check(prefix.replace("return x", "return 1") + """@keep
def size(word: str = "hi") -> int: return word
class Service:
    @keep
    def send(self, payload: str) -> None: pass
Service().send(1)
size(word=3)
""", """main.py:4:12: error: Incompatible return value type (got "int", expected "T")  [return-value]
main.py:6:43: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:10:16: error: Argument 1 to "send" of "Service" has incompatible type "int"; expected "str"  [arg-type]
main.py:11:11: error: Argument "word" to "size" has incompatible type "int"; expected "str"  [arg-type]
""")
        tail = "bad: int = 'oops'\n@keep\ndef work(n: int) -> None: pass\n"
        for variant in (
            prefix.replace('"T"', '"T", bound=int'),
            prefix.replace('"T"', '"T", str, int'),
            prefix.replace('"T"', '"T", covariant=True'),
            prefix.replace("x: T", "*, x: T"),
            prefix.replace("x: T", "x: T, y: int"),
            prefix.replace("-> T", "-> object"),
            prefix + "keep = 1\n",
        ):
            with self.subTest(variant=variant):
                self.check(variant + tail, None)
        self.check(prefix + """class Service:
    keep: int = 1
    @keep
    def send(self) -> None: pass
""", None)
        self.check(prefix + tail + "work(1)\nint(1)\n", None)

    def test_class_defaults(self):
        self.check("""from __future__ import annotations
class Marker: pass
class Child(Marker): pass
class Options:
    def __init__(
        self,
        text: str | type[Marker] = Marker,
        count: int | type[Marker] = Child,
        *extra: object,
    ):
        pass
def select(*, kind: type[Marker] | str = Child) -> None:
    reveal_type(kind)
def convert(kind: type[float] = int) -> None: pass
select()
select(kind=Marker)
select(kind="text")
""", 'main.py:13:17: note: Revealed type is "type[main.Marker] | str"\n')

        self.check("""class A: pass
class B(A): pass
class C: pass
def f(x: str | type[A] = B) -> None:
    reveal_type(x)
f()
f('s')
f(C)
f(A())
def bad(x: str | type[A] = C) -> None: pass
def wrong(x: type[B] = A) -> None: pass
""", """main.py:5:17: note: Revealed type is "str | type[main.A]"
main.py:8:3: error: Argument 1 to "f" has incompatible type "type[C]"; expected "str | type[A]"  [arg-type]
main.py:9:3: error: Argument 1 to "f" has incompatible type "A"; expected "str | type[A]"  [arg-type]
main.py:10:28: error: Incompatible default for parameter "x" (default has type "type[C]", parameter has type "str | type[A]")  [assignment]
main.py:11:24: error: Incompatible default for parameter "x" (default has type "type[A]", parameter has type "type[B]")  [assignment]
""")

    def test_class_callbacks(self):
        prefix = """from typing import Callable, Type
class Base: pass
class Build(Base):
    def __init__(self, n: int, label: str = '') -> None: pass
class Child(Build): pass
ctor: Type[Child]
ok: Callable[[bool], Base] = Child
also: Callable[[str], Base] = ctor
"""
        self.check(prefix)
        self.check(prefix + """wrong: Callable[[str], Base] = Child
short: Callable[[], Base] = Child
result: Callable[..., Child] = Base
other: Type[Base]
bad: Callable[..., Child] = other
reverse: Type[Base] = ok
""", """main.py:9:32: error: Incompatible types in assignment (expression has type "type[Child]", variable has type "Callable[[str], Base]")  [assignment]
main.py:10:29: error: Incompatible types in assignment (expression has type "type[Child]", variable has type "Callable[[], Base]")  [assignment]
main.py:11:32: error: Incompatible types in assignment (expression has type "type[Base]", variable has type "Callable[..., Child]")  [assignment]
main.py:13:29: error: Incompatible types in assignment (expression has type "type[Base]", variable has type "Callable[..., Child]")  [assignment]
main.py:14:23: error: Incompatible types in assignment (expression has type "Callable[[bool], Base]", variable has type "type[Base]")  [assignment]
""")
        self.check(prefix + """factory: Callable[..., Base]
factory = Child
reveal_type(factory)
exact: Type[Child] = factory
""", 'main.py:11:13: note: Revealed type is "def (n: int, label: str =) -> main.Child"\n')
        for tail in (
            "later: Callable[[], Base] = Future\nclass Future(Base): pass",
            "class K:\n    def __init__(self, *, key: int) -> None: pass\nf: Callable[[], K] = K",
        ):
            with self.subTest(tail=tail):
                self.check(prefix + "bad: int = 'x'\n" + tail + "\n", None)

    def test_reassigned_constructor_calls(self):
        for params in ("...", "[bool]"):
            for cls in ("B", "Child"):
                with self.subTest(params=params, cls=cls):
                    self.check(f"""from typing import Callable
class A: pass
class B(A):
    def __init__(self, x: int) -> None: pass
class Child(B): pass
make: Callable[{params}, A]
make = {cls}
make()
make(1, 2)
make(z=1)
make("bad")
ok: {cls} = make(x=1)
other: Callable[{params}, A]
other = make
other("bad")
alias = make
alias()
alias(1, 2)
alias(z=1)
alias("bad")
""", f'''main.py:8:1: error: Missing positional argument "x" in call to "{cls}"  [call-arg]
main.py:9:1: error: Too many arguments for "{cls}"  [call-arg]
main.py:10:1: error: Unexpected keyword argument "z" for "{cls}"  [call-arg]
main.py:11:6: error: Argument 1 to "{cls}" has incompatible type "str"; expected "int"  [arg-type]
main.py:15:7: error: Argument 1 to "{cls}" has incompatible type "str"; expected "int"  [arg-type]
main.py:17:1: error: Too few arguments  [call-arg]
main.py:18:1: error: Too many arguments  [call-arg]
main.py:19:1: error: Unexpected keyword argument "z"  [call-arg]
main.py:20:7: error: Argument 1 has incompatible type "str"; expected "int"  [arg-type]
''')

    def test_captured_constructor_uses_declared_callback(self):
        for cls in ("B", "Child"):
            for params in ("...", "[bool]"):
                errors = "" if params == "..." else '''main.py:9:10: error: Argument 1 has incompatible type "int"; expected "bool"  [arg-type]
main.py:10:10: error: Argument 1 has incompatible type "str"; expected "bool"  [arg-type]
main.py:11:5: error: Too few arguments  [call-arg]
main.py:12:5: error: Unexpected keyword argument "x"  [call-arg]
'''
                with self.subTest(cls=cls, params=params):
                    self.check(f"""from typing import Callable
class A: pass
class B(A):
    def __init__(self, x: int) -> None: pass
class Child(B): pass
make: Callable[{params}, A]
make = {cls}
def run() -> None:
    make(1)
    make("bad")
    make()
    make(x=1)
    b: B = make(True)
    alias = make
    c: B = alias(True)
ok: {cls} = make(x=1)
""", errors + '''main.py:13:12: error: Incompatible types in assignment (expression has type "A", variable has type "B")  [assignment]
main.py:15:12: error: Incompatible types in assignment (expression has type "A", variable has type "B")  [assignment]
''')

    def test_class_defaults_fail_atomically(self):
        prefix = """from __future__ import annotations
class A: pass
class B: pass
def bad(x: type[A] = B) -> None: pass
"""
        for tail in (
            "def f(x: type[A] = Later) -> None: pass\nclass Later(A): pass",
            "def f(x: type[A] = A()) -> None: pass",
            "def f(x: type[A] = A.attr) -> None: pass",
            "def f(x: str | type[Missing] = A) -> None: pass",
            "type = 1\ndef f(x: str | type[A] = A) -> None: pass",
            "class K:\n    B: int = 1\n    def f(self, x: type[A] = B) -> None: pass",
            "class K:\n    def f(self, x: type[K] = K) -> None: pass",
        ):
            with self.subTest(tail=tail):
                self.check(prefix + tail + "\n", None)

    def test_timeit_callbacks(self):
        for module in ("typing", "collections.abc"):
            with self.subTest(module=module):
                self.check(f"""from {module} import Callable as Fn
import timeit
def measure(work: Fn, count: int) -> float:
    return timeit.timeit(work, number=count)
def job() -> None: pass
reveal_type(timeit.timeit(job))
""", 'main.py:6:13: note: Revealed type is "float"\n')
        self.check("""from typing import Callable as Fn
from timeit import timeit as measure
def f(func: Fn[[], str], count: int) -> float:
    return measure(number=count, stmt=func)
def task(i: int = 1) -> None: pass
def tick() -> float: return 1.0
x: float = measure(task, "pass", tick, 10)
y: float = measure()
""")
        self.check("""import timeit as t
def task(i: int) -> None: pass
t.timeit(task, number="n")
t.timeit(stmt=1)
""", 'main.py:3:10: error: Argument 1 to "timeit" has incompatible type '
            '"Callable[[int], None]"; expected "str | Callable[[], object]"  [arg-type]\n'
            'main.py:3:23: error: Argument "number" to "timeit" has incompatible type '
            '"str"; expected "int"  [arg-type]\n'
            'main.py:4:15: error: Argument "stmt" to "timeit" has incompatible type '
            '"int"; expected "str | Callable[[], object]"  [arg-type]\n')

        self.check("""import timeit
def f() -> str: return "x"
timeit.timeit(timer=f)
""", 'main.py:3:21: error: Argument "timer" to "timeit" has incompatible type '
            '"Callable[[], str]"; expected "Callable[[], float]"  [arg-type]\n')

    def test_timeit_atomic_refusal(self):
        self.check("""import timeit as timer
def work(timer: int) -> float:
    return timer.timeit()
""", None)
        for call in ('repeat("x")', 'timeit(lambda: 1)', 'timeit("x", globals=None)',
                     'timeit("x", stmt="y")', 'timeit(extra=1)', 'timeit(*args)'):
            with self.subTest(call=call):
                self.check(f'import timeit\nx: int = "bad"\ntimeit.{call}\n', None)

    def test_forwarding(self):
        source = """from typing import Callable as Fn, ParamSpec as Params, TypeVar
P = Params("P")
T = TypeVar("T")
def keep(f: Fn[P, T]) -> Fn[P, T]: return f
def label(x: int, /, y: int = 0, *, flag: str) -> str: return flag
def number(*, x: str) -> int: return 1
"""
        self.check(source + """g = keep(label)
s: str = g(1, flag="yes")
n: int = keep(f=number)(x="yes")
s = g(1, y=2, flag="no")
""")
        self.check(source + """g = keep(label)
reveal_type(g)
g(1, flag=1)
g(x=1, flag="")
g(1)
g(1, 2, "")
keep(label)("a", flag="")
g(1, 2, y=3, flag="")
""", """main.py:8:13: note: Revealed type is "def (int, y: int =, *, flag: str) -> str"
main.py:9:11: error: Argument "flag" has incompatible type "int"; expected "str"  [arg-type]
main.py:10:1: error: Unexpected keyword argument "x"  [call-arg]
main.py:11:1: error: Missing named argument "flag"  [call-arg]
main.py:12:1: error: Too many positional arguments  [misc]
main.py:13:13: error: Argument 1 has incompatible type "str"; expected "int"  [arg-type]
main.py:14:1: error: Function gets multiple values for keyword argument "y"  [misc]
""")
        self.check(source + 'def broken() -> int: return "wrong"\nkeep(broken)()\n',
                   'main.py:7:29: error: Incompatible return value type (got "str", expected "int")  [return-value]\n')
        for call in ("keep(consume)(1)", "g(1)"):
            self.check(source + f"""def consume(x: int) -> None: pass
g = keep(consume)
a = {call}
b: str = {call}
""", 'main.py:10:10: error: Incompatible types in assignment (expression has type "None", variable has type "str")  [assignment]\n')
        for tail in ('keep(1)', 'keep(keep)', 'keep(label, number)', 'keep(wrong=label)',
                     '@keep\ndef decorated() -> int: return "bad"',
                     'def var(*xs: int) -> int: return 0\nkeep(var)'):
            with self.subTest(tail=tail):
                self.check(source + 'bad: str = 1\n' + tail + '\n', None)

    def test_forwarding_binds_each_call(self):
        self.check("""from typing import Callable, ParamSpec, TypeVar
Shape = ParamSpec("Shape")
R = TypeVar("R")
def relay(fn: Callable[Shape, R], *a: Shape.args, **kw: Shape.kwargs) -> R:
    return fn(*a, **kw)
def parse(count: int, /, *, text: str = "") -> str: return text
def size(item: str) -> int: return 2
reveal_type(relay(parse, 2))
reveal_type(relay(size, "abc"))
relay(parse, "oops", text=2)
relay(size)
""", """main.py:8:13: note: Revealed type is "str"
main.py:9:13: note: Revealed type is "int"
main.py:10:14: error: Argument 2 to "relay" has incompatible type "str"; expected "int"  [arg-type]
main.py:10:27: error: Argument "text" to "relay" has incompatible type "int"; expected "str"  [arg-type]
main.py:11:1: error: Missing positional argument "item" in call to "relay"  [call-arg]
""")

    def test_invalid_parameter_pairs(self):
        self.check("""from typing import Callable, ParamSpec
Shape = ParamSpec("Shape")
def partial(fn: Callable[Shape, int], *pos: Shape.args) -> int: ...
def extra(fn: Callable[Shape, str], *a: Shape.args, x: int, **k: Shape.kwargs) -> None: ...
def broken(fn: Callable[Shape, int], *args: str, **kw: int) -> int:
    fn(*args, **kw)
    return 2
""", """main.py:3: error: ParamSpec must have "*args" typed as "Shape.args" and "**kwargs" typed as "Shape.kwargs"  [valid-type]
main.py:3:1: error: Missing return statement  [empty-body]
main.py:4: error: Arguments not allowed after ParamSpec.args  [valid-type]
main.py:6:9: error: Argument 1 has incompatible type "*tuple[str, ...]"; expected "Shape.args"  [arg-type]
main.py:6:17: error: Argument 2 has incompatible type "**dict[str, int]"; expected "Shape.kwargs"  [arg-type]
""")

    def test_forwarding_refuses_unproved_pairs_atomically(self):
        source = """from typing import Callable, ParamSpec
P = ParamSpec("P")
Q = ParamSpec("Q")
bad: str = 1
def relay(fn: Callable[P, int], *a: P.args, **kw: P.kwargs) -> int:
    return fn(*a, **kw)
"""
        prior = ('main.py:4:12: error: Incompatible types in assignment '
                 '(expression has type "int", variable has type "str")  [assignment]\n')
        self.check(source, prior)
        self.check(source + "relay(lambda item: 1, 3)\n", None, reference=prior)
        self.check(source + "inc: Callable[[int], int] = lambda n: n + 1\n"
                   "relay(inc, 3)\n", None, reference=prior)
        for old, new, errors in (
            ("P.kwargs", "Q.kwargs",
             'main.py:5: error: ParamSpec must have "*args" typed as "P.args" and "**kwargs" typed as "P.kwargs"  [valid-type]\n'
             'main.py:5:51: error: ParamSpec "Q" is unbound  [valid-type]\n'),
            ("P.kwargs", "P.args",
             'main.py:5:51: error: Use "P.kwargs" for variadic "**" parameter  [valid-type]\n'),
            ("*a, **kw", "*a", "main.py:6:12: error: Too few arguments  [call-arg]\n"),
        ):
            with self.subTest(new=new):
                self.check(source.replace(old, new), None, reference=prior + errors)
        for replacement in ("fn(*kw, **a)", "fn(1, *a, **kw)", "fn(*a, x=1, **kw)",
                            "fn(*a, **other)", "fn(*a, **kw) + 1"):
            self.check(source.replace("fn(*a, **kw)", replacement), None)

    def test_unproved_forwarding(self):
        source = """from typing import Callable, ParamSpec, TypeVar
P = ParamSpec("P")
Q = ParamSpec("Q")
U = TypeVar("U")
T = TypeVar("T")
def keep(f: Callable[P, T]) -> Callable[P, T]: return f
def label(x: int) -> str: return "ok"
keep(label)
"""
        self.check(source.replace('TypeVar("T")', 'TypeVar("T", bound=int)'), None,
                   reference='main.py:8:1: error: Value of type variable "T" of "keep" cannot be "str"  [type-var]\n')
        for pair in ("Q, T", "P, U"):
            with self.subTest(result=pair):
                self.check(source.replace("-> Callable[P, T]", f"-> Callable[{pair}]"), None,
                           reference='main.py:6:55: error: Incompatible return value type '
                                     f'(got "Callable[P, T]", expected "Callable[{pair}]")  [return-value]\n')
        self.check(source.replace("return f", "return label"), None)
        self.check(source.replace("return f", "return missing"), None)
        self.check(source.replace("keep(label)", "g: int = keep(label)"), None)
        self.check(source.replace("keep(label)", "g = keep(label)\nh: int = g"), None)
        self.check(source.replace("keep(label)", "g = keep(label)\nh = keep(g)\ns: str = h(1)"))

    def test_nullable_slots(self):
        self.check("""from typing import Callable, Optional
class Animal: pass
class Dog(Animal): pass
def feed(f: Callable[[Dog], Optional[Animal]]) -> None: pass
def visit(f: Callable[[Optional[int]], int]) -> None: pass
def good(x: Animal) -> Dog: return Dog()
def empty(x: Dog) -> None: pass
def wrong(x: Dog) -> str: return ""
def strict(x: int) -> int: return x
feed(good)
feed(empty)
feed(wrong)
visit(strict)
def use(cb: Callable[[Optional[int]], Optional[str]]) -> None:
    reveal_type(cb)
    reveal_type(cb(None))
    cb("x")
""", """main.py:12:6: error: Argument 1 to "feed" has incompatible type "Callable[[Dog], str]"; expected "Callable[[Dog], Animal | None]"  [arg-type]
main.py:13:7: error: Argument 1 to "visit" has incompatible type "Callable[[int], int]"; expected "Callable[[int | None], int]"  [arg-type]
main.py:15:17: note: Revealed type is "def (int | None) -> str | None"
main.py:16:17: note: Revealed type is "str | None"
main.py:17:8: error: Argument 1 has incompatible type "str"; expected "int | None"  [arg-type]
""")
        self.check("""from typing import Callable, Optional
def transform(x: Optional[int]) -> Optional[str]: return None
def accept(cb: Callable[[int], str | None]) -> None: pass
def reject(cb: Callable[[int], str]) -> None: pass
accept(transform)
reject(transform)
""", 'main.py:6:8: error: Argument 1 to "reject" has incompatible type '
            '"Callable[[int | None], str | None]"; expected "Callable[[int], str]"  [arg-type]\n')
        self.check("""from typing import Callable, Optional, Any
class Item: pass
read: Callable[[], Optional[Item]]
unknown: Callable[[], Any]
empty: Callable[[], None]
read = unknown
reveal_type(read)
read = empty
reveal_type(read)
""", """main.py:7:13: note: Revealed type is "def () -> Any"
main.py:9:13: note: Revealed type is "def ()"
""")
        for slot in ("Missing | None", "int | str | None", "list[int] | None"):
            self.check(f"from typing import Callable\nreveal_type(1)\nf: Callable[[], {slot}]\n", None)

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
        self.check(prefix + 'f: Callable[[int], int] = lambda n: n',
                   'main.py:2:13: note: Revealed type is "Literal[1]?"\n')
        for source in (
            'f: Callable[[int], int] = lambda n: abs(n)',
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
