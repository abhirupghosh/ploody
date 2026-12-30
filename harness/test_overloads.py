"""Overload contracts. VERIFY_MYPY=1 also checks against the pinned mypy."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from common import ENV, FLAGS, MYPY, ROOT


GROUP = """from typing import overload, Any
@overload
def f(x: int) -> int: ...
@overload
def f(x: str) -> str: ...
"""
IMPL = "def f(x: object) -> object: return x\n"
OVERLAP = "main.py:3:1: error: Overloaded function signatures 1 and 2 overlap with incompatible return types  [overload-overlap]\n"


def pair(left, right, first="int", second="str"):
    return f"""from typing import overload, Literal
@overload
def f(x: {left}) -> {first}: ...
@overload
def f(x: {right}) -> {second}: ...
""" + IMPL


class Overloads(unittest.TestCase):
    def compare(self, source, expected="", *, files=None, unsupported=False):
        with tempfile.TemporaryDirectory() as tmp:
            for name, content in (files or {}).items():
                Path(tmp, name).write_text(content)
            Path(tmp, "main.py").write_text(source)
            Path(tmp, "empty.ini").write_text("[mypy]\n")

            def run(*args):
                p = subprocess.run([*args, "main.py"], env=ENV, cwd=tmp, text=True,
                                   capture_output=True, timeout=20)
                return p.returncode, p.stdout, p.stderr

            status = int(": error:" in expected)
            actual = run(ROOT.parent / "check", "--cli")
            self.assertEqual(actual, (3, "", "UNSUPPORTED\n") if unsupported
                             else (status, expected, "SUPPORTED\n"))
            if os.getenv("VERIFY_MYPY") == "1":
                self.assertEqual(run(MYPY, *FLAGS), (status, expected, ""))

    def test_repeated_mapping_function_checks_later_body_without_rebinding(self):
        self.compare("""from typing import Counter, OrderedDict
def first(x: Counter[str]) -> int: return x["a"]
def first(x: OrderedDict[int, str]) -> int: return x[0]
def f(c: Counter[str], o: OrderedDict[int, str]) -> None:
    reveal_type(first(c))
    first(o)
""", """main.py:3:1: error: Name "first" already defined on line 2  [no-redef]
main.py:3:52: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:5:17: note: Revealed type is "int"
main.py:6:11: error: Argument 1 to "first" has incompatible type "OrderedDict[int, str]"; expected "Counter[str]"  [arg-type]
""")

    def test_repeated_definitions_keep_first_binding_and_check_each_body(self):
        self.compare("""def keep(value: int) -> int: return value
def keep(value: str) -> str: return keep(1)
def keep(value: float) -> float: return value
reveal_type(keep(1))
class Box:
    def keep(self) -> int: return 1
    def keep(self) -> str: return 2
box = Box()
reveal_type(box.keep())
""", """main.py:2:1: error: Name "keep" already defined on line 1  [no-redef]
main.py:2:37: error: Incompatible return value type (got "int", expected "str")  [return-value]
main.py:3:1: error: Name "keep" already defined on line 1  [no-redef]
main.py:4:13: note: Revealed type is "int"
main.py:7:5: error: Name "keep" already defined on line 6  [no-redef]
main.py:7:35: error: Incompatible return value type (got "int", expected "str")  [return-value]
main.py:9:13: note: Revealed type is "int"
""")

    def test_underscore_reuse_and_shadowing(self):
        self.compare("""def _(x: int) -> int: return x
def _(x: str) -> str: return x
reveal_type(_(1))
""", 'main.py:3:13: note: Revealed type is "int"\n')
        self.compare("def _(x: str) -> str: return x\ndef _(x: int) -> str: return x\n",
                     'main.py:2:30: error: Incompatible return value type (got "int", expected "str")  [return-value]\n')
        self.compare("""def reveal_type(x: str) -> None: pass
def reveal_type(x: int) -> None: pass  # type: ignore[no-redef]
reveal_type(3)
""", 'main.py:3:13: error: Argument 1 to "reveal_type" has incompatible type "int"; expected "str"  [arg-type]\n')

    def test_redefinition_diagnostics_are_atomic(self):
        self.compare(GROUP + IMPL + IMPL,
                     "main.py:6:1: error: The implementation for an overloaded function must come last  [misc]\n",
                     unsupported=True)
        self.compare("def repeated() -> None: pass\ndef repeated() -> None: pass\nint(1)\n",
                     'main.py:2:1: error: Name "repeated" already defined on line 1  [no-redef]\n',
                     unsupported=True)

    def test_implicit_star_checks_provider_before_caller(self):
        stub = """from typing import overload
class Base: ...
class Child(Base): ...
@overload
def pick(x: bytes) -> bytes: ...
@overload
def pick(x: Child) -> int: ...
@overload
def pick(x: Base) -> str: ...
"""
        main = "from api import *\n"
        error = OVERLAP.replace("main.py:3", "api.pyi:7").replace("1 and 2", "2 and 3")
        self.compare(main + "reveal_type(pick(Child()))\n",
                     error + 'main.py:2:13: note: Revealed type is "int"\n', files={"api.pyi": stub})
        self.compare(main, files={"api.pyi": stub.replace("-> str", "-> object")})
        self.compare(main + "int(1)\n", error, files={"api.pyi": stub}, unsupported=True)

    def test_stub_domain_direction_and_refusal(self):
        def variants(a, b):
            return {"api.pyi": GROUP.replace("x: int", a).replace("x: str", b)}

        main = "from api import *\n"
        shadow = ("api.pyi:5:1: error: Overloaded function signature 2 will never be matched: "
                  "signature 1's parameter type(s) are the same or broader  [overload-cannot-match]\n")
        flip = (OVERLAP.replace("main.py", "api.pyi") +
                "api.pyi:3:1: note: Flipping the order of overloads will fix this error\n")
        for a, b, expected in (
            ("x: Any", "x: int", shadow), ("x: int", "x: Any", ""),
            ("*items: int", "*others: int", shadow), ("*items: str", "*others: int", ""),
            ("**fields: int", "*, tag: int", shadow), ("*, tag: int", "**fields: int", ""),
            ("tag: int, *, key: int", "**fields: int", flip),
            ("tag: int, *, key: str", "**fields: int", ""),
            ("**fields: int", "tag: int, *, key: int", ""),
        ):
            with self.subTest(a=a, b=b):
                self.compare(main, expected, files=variants(a, b))
        self.compare(main + "f(1)\n", shadow, unsupported=True,
                     files=variants("*items: int", "*others: int"))
        self.compare(main, OVERLAP.replace("main.py", "api.pyi"), unsupported=True,
                     files=variants("*items: int", "*others: object"))

    def test_only_the_first_signature_is_imported(self):
        self.compare("from api import pick\nreveal_type(pick(1))\n",
                     'api.py:2:1: error: Name "pick" already defined on line 1  [no-redef]\n'
                     'main.py:2:13: note: Revealed type is "int"\n',
                     files={"api.py": "def pick(x: int) -> int: return x\ndef pick(x: str) -> str: return x\n"})

    def test_imported_overloads_cannot_expose_implementation_as_callback(self):
        caller = """from typing import Callable as Fn
from api import f as pick
def use(cb: Fn[[float], object]) -> object: return cb(1.2)
reveal_type(pick(1))
use(pick)
"""
        for path, text in (("api.py", GROUP + IMPL), ("api.pyi", GROUP)):
            with self.subTest(path=path):
                self.compare(caller, """main.py:4:13: note: Revealed type is "int"
main.py:5:5: error: Argument 1 to "use" has incompatible type overloaded function; expected "Callable[[float], object]"  [arg-type]
""", files={path: text}, unsupported=True)

    def test_source(self):
        self.compare(GROUP + """def f(x: int | str) -> int | str:
    return x
def use(a: Any, u: int | str) -> None:
    reveal_type(f(a))
    reveal_type(f(u))
reveal_type(f(x="a"))
reveal_type(f(True))
""", """main.py:9:17: note: Revealed type is "Any"
main.py:10:17: note: Revealed type is "int | str"
main.py:11:13: note: Revealed type is "str"
main.py:12:13: note: Revealed type is "int"
""")

    def test_implementation_is_not_a_fallback(self):
        self.compare(GROUP + IMPL + "f(1.2)\n", """main.py:7:1: error: No overload variant of "f" matches argument type "float"  [call-overload]
main.py:7:1: note: Possible overload variants:
main.py:7:1: note:     def f(x: int) -> int
main.py:7:1: note:     def f(x: str) -> str
""")

    def test_source_overload_fallthrough(self):
        single = GROUP.split("@overload\ndef f(x: str)")[0]
        error = "main.py:2:2: error: Single overload definition, multiple required  [misc]\n"
        self.compare(single, error + "main.py:3:1: error: Missing return statement  [empty-body]\n")
        self.compare(single.replace("-> int", "-> Any"), error)
        self.compare(GROUP + "def f(x: object) -> Any:\n    pass\n")
        narrow = GROUP + "def f(x: int) -> Any:\n    pass\n"
        mismatch = "main.py:6:1: error: Overloaded function implementation does not accept all possible parameters of signature 2  [misc]\n"
        self.compare(narrow, mismatch)
        self.compare(narrow + "int(1)\n", mismatch, unsupported=True)

    def test_contract_and_body(self):
        self.compare(GROUP + 'def f(x: int) -> int: return "bad"\n',
                     """main.py:6:1: error: Overloaded function implementation does not accept all possible parameters of signature 2  [misc]
main.py:6:1: error: Overloaded function implementation cannot produce return type of signature 2  [misc]
main.py:6:30: error: Incompatible return value type (got "str", expected "int")  [return-value]
""")
        self.compare(GROUP + "def f(x: object) -> int | str: ...\n",
                     "main.py:6:1: error: Missing return statement  [empty-body]\n")
        self.compare(GROUP, "main.py:2:2: error: An overloaded function outside a stub file must have an implementation  [no-overload-impl]\n")
        self.compare(GROUP.split("@overload\ndef f(x: str)")[0] + IMPL,
                     "main.py:2:2: error: Single overload definition, multiple required  [misc]\n")

    def test_order(self):
        overlap = GROUP.replace("x: str", "x: object") + IMPL
        self.compare(overlap.replace("int: ...", "int: ...  # type: ignore[misc]"))
        self.compare(overlap.replace("str: ...", "str: ...  # type: ignore[misc]"), OVERLAP)
        self.compare(GROUP.replace("str", "bool") + IMPL,
                     "main.py:5:1: error: Overloaded function signature 2 will never be matched: signature 1's parameter type(s) are the same or broader  [overload-cannot-match]\n")
        self.compare(GROUP.replace("x: str", "x: object") + IMPL,
                     "main.py:3:1: error: Overloaded function signatures 1 and 2 overlap with incompatible return types  [overload-overlap]\n")
        self.compare(GROUP.replace("str", "object") + IMPL + "reveal_type(f(1))\n",
                     'main.py:7:13: note: Revealed type is "int"\n')

    def test_strict_optional(self):
        self.compare("""from typing import overload, Optional
@overload
def lookup(x: None) -> int: ...
@overload
def lookup(x: object) -> str: ...
def lookup(x): ...
@overload
def pick(x: None) -> int: ...
@overload
def pick(x: int) -> str: ...
def pick(x): ...
def use(x: Optional[int]) -> None:
    reveal_type(lookup(None))
    reveal_type(lookup(1))
    reveal_type(pick(x))
""", """main.py:13:17: note: Revealed type is "int"
main.py:14:17: note: Revealed type is "str"
main.py:15:17: note: Revealed type is "str | int"
""")

    def test_overlap_sets(self):
        for args in [
            ("None", "int | None"), ("int | None", "object"),
            ("int | None", "str | None"), ("int", "object", "None", "str"),
            ("int", "object", "int | None", "float | None"),
            ("Literal[True]", "Literal[1]"), ("Literal[2]", "bool"),
            ("int", "object", "list[int]", "list[float]"),
        ]:
            with self.subTest(args=args):
                self.compare(pair(*args), OVERLAP)
        for args in [
            ("None", "object"), ("bool", "float"), ("int", "float | None"),
            ("int", "object", "None", "object"), ("int", "object", "int", "int | None"),
            ("Literal[False]", "Literal[1]"), ("int", "object", "list[int]", "list[object]"),
            ("int", "object", "dict[int, int]", "dict[object, object]"),
        ]:
            with self.subTest(args=args):
                self.compare(pair(*args))
        self.compare(pair("int | None", "str | None", "object", "str"),
                     OVERLAP + "main.py:3:1: note: Flipping the order of overloads will fix this error\n")
        self.compare(pair("float", "int"),
                     "main.py:5:1: error: Overloaded function signature 2 will never be matched: signature 1's parameter type(s) are the same or broader  [overload-cannot-match]\n")

    def test_overlap_ownership_and_atomic_failure(self):
        self.compare("""from typing import overload
class C:
    @overload
    def get(self, x: int | None) -> int: ...
    @overload
    def get(self, x: str | None) -> str: ...
    def get(self, x: object) -> object: return x
""", OVERLAP.replace(":3:1:", ":4:5:"))
        source = pair("int | None", "str | None")
        self.compare("from api import f\n", OVERLAP.replace("main.py", "api.py"),
                     files={"api.py": source})
        self.compare(source + "int(1)\n", OVERLAP, unsupported=True)

    def test_union_product_joins_in_call_order(self):
        self.compare("""from typing import overload
@overload
def route(a: int, b: int) -> int: ...
@overload
def route(a: int, b: str) -> bytes: ...
@overload
def route(a: str, b: int) -> str: ...
@overload
def route(a: str, b: str) -> int: ...
def route(a, b): pass
x: int | str
y: int | str
reveal_type(route(x, y))
reveal_type(route(b=y, a=x))
""", """main.py:13:13: note: Revealed type is "int | bytes | str"
main.py:14:13: note: Revealed type is "int | str | bytes"
""")

    def test_union_product_and_erased_fallback(self):
        group = """from typing import overload
@overload
def choose(a: int, b: int) -> int: ...
@overload
def choose(a: object, b: str) -> str: ...
def choose(a, b): pass
x: int | str
y: int | str
"""
        self.compare(group + "reveal_type(choose(x, y))\n", """main.py:9:13: note: Revealed type is "int"
main.py:9:20: error: Argument 1 to "choose" has incompatible type "int | str"; expected "int"  [arg-type]
main.py:9:23: error: Argument 2 to "choose" has incompatible type "int | str"; expected "int"  [arg-type]
""")
        complete = group.replace("a: int", "a: object")
        self.compare(complete + "reveal_type(choose(x, y))\nreveal_type(choose(b=y, a=x))\n",
                     'main.py:9:13: note: Revealed type is "int | str"\n'
                     'main.py:10:13: note: Revealed type is "int | str"\n')
        self.compare(group.replace("a: int", "a: bytes") + "choose(x, y)\n",
                     'main.py:9:11: error: Argument 2 to "choose" has incompatible type "int | str"; expected "str"  [arg-type]\n')

    def test_unproven_union_products_refuse_atomically(self):
        group = """from typing import overload
@overload
def combine(a: int, b: object) -> int: ...
@overload
def combine(a: str, b: object) -> str: ...
def combine(a, b): pass
x: int | str
y: int | str
reveal_type(x)
"""
        note = 'main.py:9:13: note: Revealed type is "int | str"\n'
        self.compare(group.replace("-> str", "-> list[str]") + "combine(x, y)\n",
                     note, unsupported=True)
        many = group.replace("b: object", "b: object, c: object, d: object, e: object").replace(
            "combine(a, b)", "combine(a, b, c, d, e)")
        self.compare(many + "combine(x, y, x, y, x)\n", note, unsupported=True)
        wide = many.replace(", e: object", "").replace(", e)", ")")
        wide += "z: int | str | bytes | None\n"
        self.compare(wide + "reveal_type(combine(x, y, z, z))\n",
                     note + 'main.py:11:13: note: Revealed type is "int | str"\n')
        self.compare(wide + "combine(x, z, z, z)\n", note, unsupported=True)

    def test_union_and_dynamic_ambiguity(self):
        self.compare(GROUP.replace("int", "bool").replace("str", "int") + IMPL +
                     "def use(a: Any, b: bool | int) -> None:\n    reveal_type(f(a))\n    reveal_type(f(b))\n",
                     'main.py:8:17: note: Revealed type is "Any"\n'
                     'main.py:9:17: note: Revealed type is "int"\n')
        self.compare(GROUP.replace("-> str", "-> int") + IMPL +
                     "a: Any\nreveal_type(f(a))\n",
                     'main.py:8:13: note: Revealed type is "int"\n')

    def test_dynamic_binding_tracks_actual_arguments(self):
        self.compare("""from typing import overload, Literal, Any
@overload
def f(x: Literal[1], y: int | str) -> int: ...
@overload
def f(x: int, y: str | int) -> object: ...
def f(x): pass
a: Any
reveal_type(f(1, a))
reveal_type(f(y=a, x=1))
reveal_type(f(a, 1))
reveal_type(f(a, a))
reveal_type(f(2, a))
""", """main.py:8:13: note: Revealed type is "int"
main.py:9:13: note: Revealed type is "int"
main.py:10:13: note: Revealed type is "Any"
main.py:11:13: note: Revealed type is "Any"
main.py:12:13: note: Revealed type is "object"
""")

    def test_dynamic_union_return_preserves_first_order(self):
        self.compare(GROUP.replace("-> int", "-> str | int").replace("-> str:", "-> int | str:")
                     + IMPL + "a: Any\nreveal_type(f(a))\n",
                     'main.py:8:13: note: Revealed type is "str | int"\n')

    def test_literal_union_and_implementation_boundary(self):
        variants = """from typing import overload, Literal, Any
@overload
def pick(x: Literal[1]) -> str: ...
@overload
def pick(x: Literal[2]) -> int: ...
"""
        impl = "def pick(x: object) -> object: return x\n"
        calls = """a: Any
reveal_type(pick(a))
b: Literal[1, 2]
reveal_type(pick(b))
reveal_type(pick(3))
"""
        self.compare(variants + impl + calls, """main.py:8:13: note: Revealed type is "Any"
main.py:10:13: note: Revealed type is "str | int"
main.py:11:13: error: No overload variant of "pick" matches argument type "int"  [call-overload]
main.py:11:13: note: Possible overload variants:
main.py:11:13: note:     def pick(x: Literal[1]) -> str
main.py:11:13: note:     def pick(x: Literal[2]) -> int
main.py:11:13: note: Revealed type is "Any"
""")
        broad = "@overload\ndef pick(x: int) -> object: ...\n"
        self.compare(variants + broad + impl + calls, """main.py:10:13: note: Revealed type is "Any"
main.py:12:13: note: Revealed type is "object"
main.py:13:13: note: Revealed type is "object"
""")

    def test_none_and_object_overload(self):
        group = GROUP.replace("x: int", "x: None").replace("x: str", "x: object")
        self.compare(group + IMPL + "a: Any\nreveal_type(f(a))\nreveal_type(f(None))\n",
                     'main.py:8:13: note: Revealed type is "Any"\n'
                     'main.py:9:13: note: Revealed type is "int"\n')
        self.compare(group.replace("object", "int | None") + IMPL,
                     "main.py:3:1: error: Overloaded function signatures 1 and 2 overlap with incompatible return types  [overload-overlap]\n")

    def test_dependencies(self):
        self.compare("import api\n",
                     'api.py:6:39: error: Incompatible return value type (got "float", expected "int | str")  [return-value]\n',
                     files={"api.py": GROUP + "def f(x: object) -> int | str: return 0.5\n"})
        for path, text in (("api.py", GROUP + IMPL), ("api.pyi", GROUP)):
            with self.subTest(path=path):
                self.compare('from api import f as pick\ns: str = pick("ok")\nn: int = pick(3)\n',
                             files={path: text})
        self.compare("from api import f\nreveal_type(f(1))\n",
                     'api.pyi:6:1: error: An implementation for an overloaded function is not allowed in a stub file  [misc]\n'
                     'main.py:2:13: note: Revealed type is "int"\n',
                     files={"api.pyi": GROUP + "def f(x: object) -> object: ...\n"})
        self.compare("import api\nreveal_type(api.read(1))\n",
                     'main.py:2:13: note: Revealed type is "api.Item"\n',
                     files={"api.pyi": """from typing import overload as variant
class Item: ...
@variant
def read(key: int, /) -> Item: ...
@variant
def read(key: str, /) -> str: ...
"""})

    def test_constructor_overloads_bind_before_rendering(self):
        stub = """from typing import overload
class Box:
    @overload
    def __init__(self, value: int, /): ...
    @overload
    def __init__(self, *, label: str) -> None: ...
"""
        self.compare("""from api import Box
reveal_type(Box(1))
reveal_type(Box(label="x"))
Box(value=1)
""", """main.py:2:13: note: Revealed type is "api.Box"
main.py:3:13: note: Revealed type is "api.Box"
main.py:4:1: error: No overload variant of "Box" matches argument type "int"  [call-overload]
main.py:4:1: note: Possible overload variants:
main.py:4:1: note:     def Box(int, /) -> Box
main.py:4:1: note:     def Box(*, label: str) -> Box
""", files={"api.pyi": stub})

    def test_implicit_method_results_and_duplicate_notes(self):
        self.compare("""from typing import overload
class C:
    @overload
    def get(self, __key: int): ...
    @overload
    def get(self, key: int, /): ...
    @overload
    def get(self, key: str): ...
    def get(self, key): ...
C().get(key=1)
""", """main.py:6:5: error: Overloaded function signature 2 will never be matched: signature 1's parameter type(s) are the same or broader  [overload-cannot-match]
main.py:10:1: error: No overload variant of "get" of "C" matches argument type "int"  [call-overload]
main.py:10:1: note: Possible overload variants:
main.py:10:1: note:     def get(self, int, /) -> Any
main.py:10:1: note:     def get(self, key: str) -> Any
""")

    def test_positional_count_screen_and_untyped_tail(self):
        self.compare("""from typing import overload
@overload
def pick(x: int) -> int: ...
@overload
def pick(*, x: int) -> str: ...
def pick(*args, **kwargs): ...
reveal_type(pick(x=1))
""", 'main.py:7:13: note: Revealed type is "int"\n')

    def test_method(self):
        self.compare("""import typing as t
class C:
    @t.overload
    def get(self, x: int) -> int:
        ...
    @t.overload
    def get(self, x: str) -> str: pass
    def get(self, x: object) -> object: return x
a = C()
reveal_type(a.get(x="a"))
""", 'main.py:10:13: note: Revealed type is "str"\n')

    def test_literals_and_defaults(self):
        self.compare("""from typing import overload, Literal
@overload
def read(*, key: Literal["flag"] = ...) -> bool: ...
@overload
def read(*, key: Literal["count"]) -> int: ...
def read(*, key: str = "flag") -> int: return 1
reveal_type(read())
reveal_type(read(key="count"))
""", 'main.py:7:13: note: Revealed type is "bool"\nmain.py:8:13: note: Revealed type is "int"\n')

    def test_atomic_failure(self):
        self.compare(GROUP.replace("-> int: ...", "-> int: return 1") + IMPL, unsupported=True)
        prefix = 'bad: str = 1\n'
        error = 'main.py:1:12: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n'
        self.compare(prefix + GROUP + "def f(x: object) -> object: return int(1)\n",
                     error, unsupported=True)
        self.compare(prefix + "import api\n", error, unsupported=True,
                     files={"api.pyi": GROUP.replace(") ->", ", *args: int) ->")})
        self.compare(prefix + GROUP.replace("x: int", "x: list[int]") + IMPL,
                     error, unsupported=True)
        self.compare(prefix + GROUP + IMPL + "def use(a: int | str) -> None:\n    f(a, a)\n",
                     error + """main.py:9:5: error: No overload variant of "f" matches argument types "int | str", "int | str"  [call-overload]
main.py:9:5: note: Possible overload variants:
main.py:9:5: note:     def f(x: int) -> int
main.py:9:5: note:     def f(x: str) -> str
""",
                     unsupported=True)


if __name__ == "__main__":
    unittest.main()
