"""Offline container checks; VERIFY_MYPY=1 replays them against mypy 1.20.2."""

import os
import subprocess
import tempfile
import unittest
from itertools import product
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT

LITERALS = {"bool": "True", "int": "1", "float": "2.5", "str": "'x'", "None": "None"}
TYPES = (*LITERALS, "object")
API = (
    "def pack(items: list[int], *, labels: dict[str, int]) -> dict[str, int]:\n"
    "    return labels\n"
)


def compatible(actual, expected):
    return (actual == expected or expected == "object"
            or actual == "bool" and expected == "int"
            or actual in ("bool", "int") and expected == "float")


class Containers(unittest.TestCase):
    def check(self, source, expected="", dependency=None, *, flags=(), rejected_oracle=None):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "main.py").write_text(source)
            if dependency:
                Path(tmp, "api.py").write_text(dependency)

            def run(*args):
                proc = subprocess.run(
                    [*args, *flags, "main.py"], cwd=tmp, env=ENV,
                    capture_output=True, text=True, timeout=15,
                )
                return proc.returncode, proc.stdout, proc.stderr

            result = run(ROOT.parent / "check", "--cli")
            oracle = rejected_oracle if expected is None else expected
            if expected is None:
                self.assertEqual(result, (3, "", "UNSUPPORTED\n"))
            else:
                self.assertEqual(result, (int(": error:" in expected), expected, "SUPPORTED\n"))
            if oracle is not None and os.getenv("VERIFY_MYPY") == "1":
                Path(tmp, "empty.ini").write_text("[mypy]\n")
                self.assertEqual(run(MYPY, *FLAGS), (int(": error:" in oracle), oracle, ""))

    def test_list_comprehension_scope(self):
        prefix = "values: list[int] = [1]\n"
        self.check(prefix + "copy = [values for values in values]\n"
                   "reveal_type(copy)\nreveal_type(values)\n", (
                       'main.py:3:13: note: Revealed type is "list[int]"\n'
                       'main.py:4:13: note: Revealed type is "list[int]"\n'))
        self.check(prefix + "reveal_type([str(n) for n in values])\n",
                   'main.py:2:13: note: Revealed type is "list[str]"\n')
        self.check(prefix + "copy = [n for n in values]\nreveal_type(n)\n", (
            'main.py:3:13: error: Name "n" is not defined  [name-defined]\n'
            'main.py:3:13: note: Revealed type is "Any"\n'))
        self.check(prefix + "def copy() -> list[object]:\n    return [i for i in values]\n")
        bad = "ys: list[str] = [x for x in values]\n"
        self.check(prefix + bad,
                   'main.py:2:18: error: List comprehension has incompatible type List[int]; expected List[str]  [misc]\n')
        self.check("xs: list[str] = [1]\nx: list[int] = [i for i in xs]", (
            'main.py:1:18: error: List item 0 has incompatible type "int"; expected "str"  [list-item]\n'
            'main.py:2:17: error: List comprehension has incompatible type List[str]; expected List[int]  [misc]\n'))
        for expr in ("[x for x in values if x]", "[x for x in values for y in values]",
                     "[x async for x in values]", "[x for x, y in values]",
                     "[(y := x) for x in values]", "[x for x in 1]"):
            with self.subTest(expr=expr):
                self.check(prefix + bad + f"other = {expr}\n", None)

    def test_nested_sequence_assignment(self):
        src = "class Left: pass\nclass Right: pass\nx: Left\ny: Right\n"
        self.check(src + "((x), (y, x)) = x, (y, x)\n")
        self.check(src + "[x, (y, x)] = x, (x, y)\nx, x = y, y\n", (
            'main.py:5:19: error: Incompatible types in assignment (expression has type "Left", variable has type "Right")  [assignment]\n'
            'main.py:5:22: error: Incompatible types in assignment (expression has type "Right", variable has type "Left")  [assignment]\n'
            'main.py:6:8: error: Incompatible types in assignment (expression has type "Right", variable has type "Left")  [assignment]\n'
        ))
        self.check("x: int\ny: int\nx, y = x,\n", None, rejected_oracle=(
            'main.py:3:8: error: Need more than 1 value to unpack (2 expected)  [misc]\n'
        ))
        self.check("class A: pass\nclass B(A): pass\na: A\nb: B\na, b = b, b\nreveal_type(a)\n",
                   None, rejected_oracle='main.py:6:13: note: Revealed type is "main.B"\n')

    def test_fixed_tuple_spread(self):
        src = "pair = (2, 'z')\nmore = (True, *pair, *pair)\nreveal_type(more)\nmore = (False, *pair, 7, 'b')\n"
        note = 'main.py:3:13: note: Revealed type is "tuple[bool, int, str, int, str]"\n'
        self.check(src, note)
        self.check(src + "more = (*pair, 1)\n", None, rejected_oracle=note + (
            'main.py:5:8: error: Incompatible types in assignment (expression has type "tuple[int, str, int]", '
            'variable has type "tuple[bool, int, str, int, str]")  [assignment]\n'
        ))
        self.check("xs: tuple[int, ...]\nys = (*xs, 1)\n", None, rejected_oracle="")

    def test_fixed_tuple_arithmetic(self):
        self.check("""a = (False, 'x') + (4,)
b = 3 * ('x', False)
c = (4, 'x') * -2
d: tuple[str, int] = ('q',) + (42,)
reveal_type(a)
reveal_type(b)
reveal_type(c)
reveal_type(d)
reveal_type((a + b)[-3])
reveal_type((b * 0)[:])
""", """main.py:5:13: note: Revealed type is "tuple[bool, str, int]"
main.py:6:13: note: Revealed type is "tuple[str, bool, str, bool, str, bool]"
main.py:7:13: note: Revealed type is "tuple[()]"
main.py:8:13: note: Revealed type is "tuple[str, int]"
main.py:9:13: note: Revealed type is "bool"
main.py:10:13: note: Revealed type is "tuple[()]"
""")

    def test_fixed_tuple_selection(self):
        self.check("""a = ('a', 2)
b = (False, "b")
c = a + b * 2
bad: str = c[2]
reveal_type(c[-3::-2])
reveal_type(c[1:6:2])
reveal_type(c[9:13])
reveal_type(c[-3:1:-2])
reveal_type(c[::0])
reveal_type(c[-7])
i = 1
reveal_type(c[i])
""", """main.py:4:12: error: Incompatible types in assignment (expression has type "bool", variable has type "str")  [assignment]
main.py:5:13: note: Revealed type is "tuple[str, int]"
main.py:6:13: note: Revealed type is "tuple[int, str, str]"
main.py:7:13: note: Revealed type is "tuple[()]"
main.py:8:13: note: Revealed type is "tuple[str]"
main.py:9:13: note: Revealed type is "Any"
main.py:9:15: error: Ambiguous slice of a variadic tuple  [misc]
main.py:10:13: error: Tuple index out of range  [misc]
main.py:10:13: note: Revealed type is "Any"
main.py:12:13: note: Revealed type is "str | int"
""")

    def test_fixed_tuple_refusal(self):
        prefix = "bad: int = 's'\npair = ('left', 8)\nn = 2\n"
        for tail in ("pair * n", "n * pair", "pair[n:]", "pair[:n]", "pair[::n]",
                     "pair * 1000000000", "pair + n", "pair['key']", "pair * 1.5"):
            with self.subTest(tail=tail):
                self.check(prefix + "result = " + tail + "\n", None)

    def test_named_tuple_factory(self):
        src = """from typing import (NamedTuple, Tuple, Optional, Union, Any)
Parcel = NamedTuple('Parcel', [('number', int), ('town', str),])
p = Parcel(town='Bern', number=3)
n, city = p
"""
        self.check(src)
        self.check(src + "dest: int = p.town\nParcel('bad', city)\n", None)
        self.check(src + "dest: int = p.town\nParcel('bad', 'Bern')\n", (
            'main.py:5:13: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
            'main.py:6:8: error: Argument 1 to "Parcel" has incompatible type "str"; expected "int"  [arg-type]\n'
        ))

    def test_named_tuple_field_and_class_namespaces(self):
        prefix = "from typing import NamedTuple\n"
        for name in ("int", "str", "bool", "mro"):
            header = prefix + f"class R(NamedTuple):\n    {name}: int\n"
            with self.subTest(field=name):
                self.check(header + f"R(1)\nr: R\nr.{name}\nR('x')\n",
                           'main.py:7:3: error: Argument 1 to "R" has incompatible type "str"; expected "int"  [arg-type]\n')
                self.check(header + f"    other: {name}\n", None)
        factory = prefix + "R = NamedTuple('R', [('mro', int)])\n"
        self.check(factory + "R(1)\nr: R\nr.mro\nR('x')\n",
                   'main.py:6:3: error: Argument 1 to "R" has incompatible type "str"; expected "int"  [arg-type]\n')
        for declaration in (prefix + "class R(NamedTuple):\n    mro: int\n", factory):
            self.check(declaration + "R('x')\nreveal_type(R.mro)\n", None)

    def test_named_tuple_public_names_are_not_generated_members(self):
        header = "from typing import NamedTuple\nclass R(NamedTuple):\n    x: int\n    y: str\nr: R\n"
        names = ("fields", "source", "replace", "make", "asdict", "field_defaults", "field_types")
        self.check(header + "".join(f"r.{name}\n" for name in names), "".join(
            f'main.py:{row}:1: error: "R" has no attribute "{name}"  [attr-defined]\n'
            for row, name in enumerate(names, 6)))

    def test_named_tuple_fields_and_binding(self):
        header = """from typing import NamedTuple
class Parcel(NamedTuple):
    number: int
    town: str
p = Parcel(town='Bern', number=3)
"""
        self.check(header + """p.zone
dest: int = p.town
n, city = p
z: str = n
a, b, c = p
Parcel('bad', town=1)
Parcel(4)
Parcel(3, 'ok', 1)
Parcel(number=1, country='CH')
""", """main.py:6:1: error: "Parcel" has no attribute "zone"  [attr-defined]
main.py:7:13: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:9:10: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:10:11: error: Need more than 2 values to unpack (3 expected)  [misc]
main.py:11:8: error: Argument 1 to "Parcel" has incompatible type "str"; expected "int"  [arg-type]
main.py:11:20: error: Argument "town" to "Parcel" has incompatible type "int"; expected "str"  [arg-type]
main.py:12:1: error: Missing positional argument "town" in call to "Parcel"  [call-arg]
main.py:13:1: error: Too many arguments for "Parcel"  [call-arg]
main.py:14:1: error: Unexpected keyword argument "country" for "Parcel"  [call-arg]
""")
        self.check(header + "p.town = 'Basel'\n", None, rejected_oracle=
                   'main.py:6:1: error: Property "town" defined in "Parcel" is read-only  [misc]\n')
        self.check(header + "p.zone\np._fields\np[0]\nreveal_type(p._replace(town='Basel'))\n"
                   "reveal_type(p[-1])\np._fields[2]\n", (
            'main.py:6:1: error: "Parcel" has no attribute "zone"  [attr-defined]\n'
            'main.py:9:13: note: Revealed type is "tuple[int, str, fallback=main.Parcel]"\n'
            'main.py:10:13: note: Revealed type is "str"\n'
            'main.py:11:1: error: Tuple index out of range  [misc]\n'
        ))
        for tail in ("p._asdict()", "p.count", "p.index", "Parcel(*p)", "p[0:1]", "Parcel.mro",
                     "v: Parcel = v", "a, b, c = p\nc = p", "p = 7", "Parcel = int"):
            with self.subTest(tail=tail):
                self.check(header + "p.zone\n" + tail + "\n", None)

    def test_closed_type_aliases(self):
        self.check("""from typing import Union as Combine, Optional as Nullable
Number = Combine[int, float]
Also = Number
MaybeNumber = Nullable[Also]
sample: MaybeNumber
reveal_type(sample)
bad: Number = "x"
wrong: Also[bool, int] = "x"
MaybeNumber[bytes]
Flag = Combine[bool]
Flag[int, str]
""", """main.py:6:13: note: Revealed type is "int | float | None"
main.py:7:15: error: Incompatible types in assignment (expression has type "str", variable has type "int | float")  [assignment]
main.py:8:8: error: Bad number of arguments for type alias, expected 0, given 2  [type-arg]
main.py:8:26: error: Incompatible types in assignment (expression has type "str", variable has type "int | float")  [assignment]
main.py:9:1: error: Bad number of arguments for type alias, expected 0, given 1  [type-arg]
main.py:9:1: error: Type application is only supported for generic classes  [misc]
main.py:11:1: error: Bad number of arguments for type alias, expected 0, given 2  [type-arg]
""")
        self.check("""from typing import Union
Missing = type(None)
Label = Union[str, Missing]
first: Label = None
second: Label = "ok"
""")
        self.check("""from typing import Union
Missing = type(None)
text: Union[bytes, Missing]
reveal_type(text)
bad: Missing = 3
Missing[str]
""", """main.py:4:13: note: Revealed type is "bytes | None"
main.py:5:16: error: Incompatible types in assignment (expression has type "int", variable has type "None")  [assignment]
main.py:6:1: error: Bad number of arguments for type alias, expected 0, given 1  [type-arg]
main.py:6:1: error: Type application is only supported for generic classes  [misc]
""")

    def test_alias_counterexamples(self):
        prefix = "from typing import Union, Optional\n"
        self.check(prefix + "A = Union[A]\n", None, rejected_oracle=(
            'main.py:2:1: error: Cannot resolve name "A" (possible cyclic definition)  [misc]\n'))
        self.check(prefix + 'A = Union["B", str]\nB = Union["A", int]\n', None, rejected_oracle=(
            "main.py:3:5: error: Invalid recursive alias: a union item of itself  [misc]\n"))
        self.check(prefix + "A = Optional[int]\nA = []\n", None, rejected_oracle=(
            'main.py:3:1: error: Cannot assign multiple types to name "A" without an explicit "type[...]" annotation  [misc]\n'))
        for tail in ("A = Optional[Unknown]", "A = Union[A]", "A = Optional[int]\nA[Unknown]",
                     "x = 1\nA = type(x)\ny: A", "class Optional: pass\nA = Optional[str]"):
            self.check(prefix + "early: str = 1\n" + tail + "\n", None)

    def test_bare_tuple_parameter(self):
        self.check("""from collections.abc import Callable
def apply(fn: Callable, args: tuple, limit: float | None = None) -> float:
    reveal_type(args)
    reveal_type(args[0])
    reveal_type(len(args))
    for part in args:
        reveal_type(part)
    return 1.0
""", """main.py:3:17: note: Revealed type is "tuple[Any, ...]"
main.py:4:17: note: Revealed type is "Any"
main.py:5:17: note: Revealed type is "int"
main.py:7:21: note: Revealed type is "Any"
""")
        self.check("""def take(x: tuple) -> None: pass
take(())
take((1,))
take((1, "s"))
take(1)
items: list[int] = [1]
take(items)
""", """main.py:5:6: error: Argument 1 to "take" has incompatible type "int"; expected "tuple[Any, ...]"  [arg-type]
main.py:7:6: error: Argument 1 to "take" has incompatible type "list[int]"; expected "tuple[Any, ...]"  [arg-type]
""")

    def test_bare_tuple_atomic_refusal(self):
        prefix = "def take(x: tuple) -> None: pass\ntake(1)\n"
        for suffix in (
            "def bad(x: tuple[Any, ...]) -> None: pass\n",
            "def bad(x: Any) -> None: pass\n",
            "def bad(*xs: tuple) -> None: pass\n",
            "tuple = 1\n",
            "def bad(x: tuple) -> None:\n    reveal_type(x[:])\n",
        ):
            with self.subTest(suffix=suffix):
                self.check(prefix + suffix, None)

    def test_frozen_membership(self):
        self.check('''from typing import FrozenSet
letters = frozenset("abc") - frozenset("x")
def check(s: str, codes: FrozenSet[int]) -> bool:
    if s in letters:
        return 1 not in codes
    return "a" in letters
reveal_type("a" in letters)
reveal_type(3 not in frozenset(range(4)))
bad: str = "a" in letters
''', '''main.py:7:13: note: Revealed type is "bool"
main.py:8:13: note: Revealed type is "bool"
main.py:9:12: error: Incompatible types in assignment (expression has type "bool", variable has type "str")  [assignment]
''')

    def test_frozen_membership_refusal(self):
        prefix = 'reveal_type("a" in frozenset("abc"))\n'
        self.check(prefix + '''def check(x: object, letters: frozenset[str]) -> None:
    if x in letters:
        reveal_type(x)
''', None, rejected_oracle='''main.py:1:13: note: Revealed type is "bool"
main.py:4:21: note: Revealed type is "str"
''')
        for tail in ('1 not in frozenset("abc")', 'unknown() in frozenset("abc")',
                     '"x" in frozenset(unknown())'):
            with self.subTest(tail=tail):
                self.check(prefix + "ok = " + tail + "\n", None)

    def test_set_predicates(self):
        self.check('''letters = frozenset("abc")
def check(s: str, nums: set[int], m: dict[int, str]) -> bool:
    try:
        ok = letters.issuperset(s)
    except TypeError:
        raise TypeError("bad") from None
    reveal_type(ok)
    reveal_type(nums.issubset(s))
    reveal_type(letters.isdisjoint(nums))
    nums.isdisjoint([s],)
    nums.issuperset(m)
    letters.issubset(i for i in range(3))
    return ok
''', '''main.py:7:17: note: Revealed type is "bool"
main.py:8:17: note: Revealed type is "bool"
main.py:9:17: note: Revealed type is "bool"
''')
        self.check('''def test(a: set[str], b: frozenset[int]) -> str:
    a.issubset(1)
    b.issuperset(None)
    return a.isdisjoint(b)
''', '''main.py:2:16: error: Argument 1 to "issubset" of "set" has incompatible type "int"; expected "Iterable[object]"  [arg-type]
main.py:3:18: error: Argument 1 to "issuperset" of "frozenset" has incompatible type "None"; expected "Iterable[object]"  [arg-type]
main.py:4:12: error: Incompatible return value type (got "bool", expected "str")  [return-value]
''')
        for args in ("", "s='a'", "'a', 'b'", "*['a']", "i for i in range(3) if i"):
            with self.subTest(args=args):
                self.check("a = frozenset('abc')\na.issubset(1)\n"
                           f"a.isdisjoint({args})\n", None)

    def test_non_callable_bindings(self):
        signature = "def process(ids: list[int], label: str, pair: tuple[int, str], index: dict[str, int]) -> None:\n"
        self.check(signature + """
    ids(42)
    label(prefix="x")
    pair()
    index("abc")
    count = 3
    count(ids())
""", """main.py:3:5: error: "list[int]" not callable  [operator]
main.py:4:5: error: "str" not callable  [operator]
main.py:5:5: error: "tuple[int, str]" not callable  [operator]
main.py:6:5: error: "dict[str, int]" not callable  [operator]
main.py:8:5: error: "int" not callable  [operator]
main.py:8:11: error: "list[int]" not callable  [operator]
""")
        self.check(signature + """
    ids.append(42)
    title: str = label.upper()
    first: int = pair[0]
    count: int = index["abc"]
    total: int = count + first
""")
        self.check("""from typing import Callable
def use(callback: Callable[[int], str]) -> str:
    return callback(1)
""")
        self.check(signature + """
    ids()
    label(*pair)
""", None, rejected_oracle="""main.py:3:5: error: "list[int]" not callable  [operator]
main.py:4:5: error: "str" not callable  [operator]
""")

    def test_frozen_set_iterables_and_algebra(self):
        self.check(r'''from typing import Generator
codes = frozenset(chr(n) for n in range(32)) | frozenset(chr(127))
escaped = frozenset("abc") | codes - frozenset("\t")
keys = frozenset(
    "abc" "def"
)
reveal_type(codes)
reveal_type(escaped)
reveal_type(keys)
def f(s: str, t: tuple[int, ...], d: dict[str, int], b: bytes, m: set[str], g: Generator[int, None, None]) -> None:
    i = "outer"
    letters: frozenset[str] = frozenset((chr(i) for i in t))
    points = frozenset(i for i in b)
    reveal_type(i)
    reveal_type(points)
    reveal_type(frozenset(s) | letters & m ^ frozenset(d))
    reveal_type(m - points)
    reveal_type(frozenset(t))
    reveal_type(frozenset(("a", "b")))
    reveal_type(frozenset(range(0, 100, 2)))
    reveal_type(frozenset(i for i in s))
    reveal_type(frozenset(g))
    reveal_type(frozenset(chr(n) for n in [65, 66]))
    reveal_type(frozenset(chr(n) for n in (65, 66)))
    reveal_type(letters | letters - points)
''', '''main.py:7:13: note: Revealed type is "frozenset[str]"
main.py:8:13: note: Revealed type is "frozenset[str]"
main.py:9:13: note: Revealed type is "frozenset[str]"
main.py:14:17: note: Revealed type is "str"
main.py:15:17: note: Revealed type is "frozenset[int]"
main.py:16:17: note: Revealed type is "frozenset[str]"
main.py:17:17: note: Revealed type is "set[str]"
main.py:18:17: note: Revealed type is "frozenset[int]"
main.py:19:17: note: Revealed type is "frozenset[str]"
main.py:20:17: note: Revealed type is "frozenset[int]"
main.py:21:17: note: Revealed type is "frozenset[str]"
main.py:22:17: note: Revealed type is "frozenset[int]"
main.py:23:17: note: Revealed type is "frozenset[str]"
main.py:24:17: note: Revealed type is "frozenset[str]"
main.py:25:17: note: Revealed type is "frozenset[str]"
''')

    def test_frozen_set_input_diagnostics(self):
        self.check(r'''a: frozenset[int] = frozenset("hi")
b: frozenset[int] = frozenset(i for i in "hi")
c: frozenset[str] = frozenset(i for i in range(4))
d = frozenset(chr(i) for i in "hi")
e = frozenset("hi") | "h"
f = frozenset("hi") - "h"
g: frozenset[int] = frozenset(chr(i) for i in range(2))
h = frozenset(chr(i) for i in range("x"))
j: frozenset[str] = frozenset(i for i in 3)
k = frozenset(2)
''', '''main.py:1:31: error: Argument 1 to "frozenset" has incompatible type "str"; expected "Iterable[int]"  [arg-type]
main.py:1:31: note: Following member(s) of "str" have conflicts:
main.py:1:31: note:     Expected:
main.py:1:31: note:         def __iter__(self) -> Iterator[int]
main.py:1:31: note:     Got:
main.py:1:31: note:         def __iter__(self) -> Iterator[str]
main.py:2:31: error: Generator has incompatible item type "str"; expected "int"  [misc]
main.py:3:31: error: Generator has incompatible item type "int"; expected "str"  [misc]
main.py:4:19: error: Argument 1 to "chr" has incompatible type "str"; expected "SupportsIndex"  [arg-type]
main.py:5:23: error: Unsupported operand types for | ("frozenset[str]" and "str")  [operator]
main.py:6:23: error: Unsupported operand types for - ("frozenset[str]" and "str")  [operator]
main.py:7:31: error: Generator has incompatible item type "str"; expected "int"  [misc]
main.py:8:31: error: No overload variant of "range" matches argument type "str"  [call-overload]
main.py:8:31: note: Possible overload variants:
main.py:8:31: note:     def range(SupportsIndex, /) -> range
main.py:8:31: note:     def range(SupportsIndex, SupportsIndex, SupportsIndex = ..., /) -> range
main.py:9:42: error: "int" has no attribute "__iter__"; maybe "__int__"? (not iterable)  [attr-defined]
main.py:10:5: error: No overload variant of "frozenset" matches argument type "int"  [call-overload]
main.py:10:5: note: Possible overload variants:
main.py:10:5: note:     def [_T_co] frozenset() -> frozenset[_T_co]
main.py:10:5: note:     def [_T_co] frozenset(Iterable[_T_co], /) -> frozenset[_T_co]
''')

    def test_frozen_set_atomic_refusal(self):
        prefix = "bad: int = 's'\nreveal_type(frozenset('x'))\n"
        for tail in (
            "x = frozenset(i for i in 'abc' if i)",
            "x = frozenset(i for i in 'abc' for j in 'def')",
            "x = frozenset(chr(i) for i in range(4),)",
            "x = frozenset('abc') | frozenset([1])",
            "x = frozenset('abc') ^ frozenset([1])",
            "x: frozenset[int] = frozenset('a') | frozenset('b')",
            "def f(x: frozenset[int]) -> None: pass\nf(frozenset('a') ^ frozenset('b'))",
            "x = frozenset('abc') - ['a']",
            "x = frozenset('abc') | int(1)",
            "def f(chr: int) -> None:\n    x = frozenset(chr(i) for i in range(4))",
            "def f(range: int) -> None:\n    x = frozenset(chr(i) for i in range(4))",
            "def f(frozenset: int) -> None:\n    x = frozenset('abc')",
        ):
            with self.subTest(tail=tail):
                self.check(prefix + tail + "\n", None)

    def test_append_inference_and_zero_iterations(self):
        self.check('''def collect(xs: list[int]) -> list[int]:
    out = []
    for x in xs:
        out.append(x)
    reveal_type(out)
    out.append("bad")
    return out
def record(xs: list[str]) -> None:
    out: list[tuple[str, bool]] = []
    for x in xs:
        out.append((x, False))
    for key, flag in out:
        reveal_type(key)
        reveal_type(flag)
    out.append((1, False))
collect([])
record([])
''', '''main.py:5:17: note: Revealed type is "list[int]"
main.py:6:16: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
main.py:13:21: note: Revealed type is "str"
main.py:14:21: note: Revealed type is "bool"
main.py:15:16: error: Argument 1 to "append" of "list" has incompatible type "tuple[int, bool]"; expected "tuple[str, bool]"  [arg-type]
''')
        self.check('''def build() -> list[int]:
    source: list[int] = []
    result: list[int] = []
    for x in source:
        result.append(x,)
        result.append("bad")
    return result
''', '''main.py:6:23: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
''')
        self.check('''def update(xs: list[int]) -> None:
    for x in xs:
        y = x
        xs.append(y)
x: list[int] = [1]
x.append('s')
''', '''main.py:6:10: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
''')

    def test_append_dynamic_and_generator_scope(self):
        self.check('''from typing import Any
def f(xs: list[int], a: Any) -> None:
    out = []
    for x in xs:
        out.append(x)
        out.append("bad")
    reveal_type(out)
    obj = []
    obj.append(a)
    reveal_type(obj)
    words: list[str] = []
    t = "outer"
    words.extend(t for t in xs)
    reveal_type(t)
    reveal_type(words)
''', '''main.py:6:20: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
main.py:7:17: note: Revealed type is "list[int]"
main.py:10:17: note: Revealed type is "list[Any]"
main.py:13:18: error: Generator has incompatible item type "int"; expected "str"  [misc]
main.py:14:17: note: Revealed type is "str"
main.py:15:17: note: Revealed type is "list[str]"
''')

    def test_append_matrix(self):
        lines, errors = [], []
        for i, expected in enumerate(TYPES):
            lines.append(f"xs{i}: list[{expected}] = []")
            for actual, literal in LITERALS.items():
                lines.append(f"xs{i}.append({literal})")
                if not compatible(actual, expected):
                    errors.append(f'main.py:{len(lines)}:12: error: Argument 1 to "append" of "list" '
                                  f'has incompatible type "{actual}"; expected "{expected}"  [arg-type]\n')
        self.check("\n".join(lines) + "\n", "".join(errors))

    def test_append_writer_producer(self):
        # Tomli-W a8f8017, _writer.py:71-79 in a typed harness, not a project result.
        source = '''from collections.abc import Mapping
from typing import Any
class Context: pass
def is_aot(obj: Any) -> bool:
    return True
def is_suitable_inline_table(obj: Mapping[str, Any], ctx: Context) -> bool:
    return True
def f(table: Mapping[str, Any], ctx: Context) -> None:
    literals = []
    tables: list[tuple[str, Any, bool]] = []  # => [(key, value, inside_aot)]
    for k, v in table.items():
        if isinstance(v, Mapping):
            tables.append((k, v, False))
        elif is_aot(v) and not all(is_suitable_inline_table(t, ctx) for t in v):
            tables.extend((k, t, True) for t in v)
        else:
            literals.append((k, v))
    reveal_type(literals)
    reveal_type(tables)
'''
        notes = '''main.py:18:17: note: Revealed type is "list[tuple[str, Any]]"
main.py:19:17: note: Revealed type is "list[tuple[str, Any, bool]]"
'''
        self.check(source, notes)
        self.check(source.replace("k, v, False", "1, v, False"),
                   'main.py:13:27: error: Argument 1 to "append" of "list" has incompatible type "tuple[int, Mapping[Any, Any], bool]"; expected "tuple[str, Any, bool]"  [arg-type]\n' + notes)
        self.check(source.replace("(t, ctx)", "(t, 1)"),
                   'main.py:14:64: error: Argument 2 to "is_suitable_inline_table" has incompatible type "int"; expected "Context"  [arg-type]\n' + notes)
        self.check(source.replace("t, True", "t, 1"),
                   'main.py:15:27: error: Generator has incompatible item type "tuple[str, Any, int]"; expected "tuple[str, Any, bool]"  [misc]\n' + notes)
        self.check(source.replace("literals = []", "literals: list[tuple[int, Any]] = []"),
                   'main.py:17:29: error: Argument 1 to "append" of "list" has incompatible type "tuple[str, Any]"; expected "tuple[int, Any]"  [arg-type]\n' + notes.replace("str, Any]", "int, Any]"))
        self.check(source.replace("k, v, False", "1, v, False").replace("for t in v)", "for t in v if t)"), None)

    def test_elif_all_and_tuple_extend_restore_target(self):
        source = '''def collect(xs: list[int], flag: bool, item: str) -> str:
    out: list[tuple[int, bool]] = []
    for n in xs:
        if n < 0:
            pass
        elif flag and not all(item for item in xs):
            out.extend((item, False) for item in xs)
    return item
'''
        self.check(source)
        self.check(source.replace("flag: bool", "all: int, flag: bool"), None)
        self.check(source.replace("item, False", "item, 1"),
                   'main.py:7:24: error: Generator has incompatible item type "tuple[int, int]"; expected "tuple[int, bool]"  [misc]\n')

    def test_class_literal_initializers(self):
        self.check('''class Packet:
    size: int = -2
    valid: bool = True
    label: str = None
    limit: int = "x"
p = Packet()
reveal_type(p.label)
''', '''main.py:4:18: error: Incompatible types in assignment (expression has type "None", variable has type "str")  [assignment]
main.py:5:18: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:7:13: note: Revealed type is "str"
''')
        self.check('''class Settings:
    retries: int | None = None
    tag: str = "ok"
    enabled: bool = 1  # type: ignore[assignment]
settings = Settings()
reveal_type(settings.retries)
''', 'main.py:6:13: note: Revealed type is "int | None"\n')

    def test_class_initializer_refusal_is_atomic(self):
        for rhs in ("size", "1 + 2", "int(1)", "[]", "True extra", ""):
            with self.subTest(rhs=rhs):
                self.check(f"class Packet:\n    size: int = 'bad'\n    limit: int = {rhs}\n", None)

    def test_parallel_partial_containers(self):
        self.check("""def fill() -> None:
    left, right, table = [], [], {}
    right.append("ok")
    table[1] = True
    left.append(2)
    reveal_type(left)
    reveal_type(right)
    reveal_type(table)
    right.append(0)
""", """main.py:6:17: note: Revealed type is "list[int]"
main.py:7:17: note: Revealed type is "list[str]"
main.py:8:17: note: Revealed type is "dict[int, bool]"
main.py:9:18: error: Argument 1 to "append" of "list" has incompatible type "int"; expected "str"  [arg-type]
""")
        self.check("a, longer = [], {}\n", """main.py:1:1: error: Need type annotation for "a" (hint: "a: list[<type>] = ...")  [var-annotated]
main.py:1:4: error: Need type annotation for "longer" (hint: "longer: dict[<type>, <type>] = ...")  [var-annotated]
""")
        self.check("a, b = [], []  # type: ignore[var-annotated]\nc = a\nc = b\n")
        self.check("xs, ys = [], []\nys.append('a')\nxs.append(1)\nxs()\nys()\n",
                   """main.py:4:1: error: "list[int]" not callable  [operator]
main.py:5:1: error: "list[str]" not callable  [operator]
""")

    def test_parallel_partial_refusals(self):
        self.check("a: list[int] = []\na, b = [], []\nb.append('ok')\n",
                   None, rejected_oracle="")
        self.check("d, e = [], [1]\n", None, rejected_oracle=(
            'main.py:1:1: error: Need type annotation for "d" (hint: "d: list[<type>] = ...")  [var-annotated]\n'
        ))
        self.check("c, c = [], []\n", None, rejected_oracle=(
            'main.py:1:1: error: Need type annotation for "c" (hint: "c: list[<type>] = ...")  [var-annotated]\n'
        ))
        self.check("f, g = [], [], []\n", None, rejected_oracle=(
            "main.py:1:8: error: Too many values to unpack (2 expected, 3 provided)  [misc]\n"
        ))
        self.check("""x = []
x.append(2)
def f() -> None:
    x.append('oops')
    y, x = [], []
    x.append('ok')
    y.append(0)
""", None, rejected_oracle="""main.py:4:5: error: Name "x" is used before definition  [used-before-def]
main.py:4:14: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
""")

    def test_partial_field_slots(self):
        for initial, write in (("[]", ".append(1)"), ("{}", "[1] = 'ok'"), ("[]", " = [1]")):
            for layout in ("()", "('other',)", "('items',)", "('__dict__',)", None):
                with self.subTest(initial=initial, write=write, layout=layout):
                    src = "class Box:\n"
                    if layout:
                        src += f"    __slots__ = {layout}\n"
                    src += f"""    def __init__(self) -> None:
        self.items = {initial}
        self.items{write}
"""
                    expected = ""
                    if layout in ("()", "('other',)"):
                        rows = (4, 5) if write.startswith(" =") else (4,)
                        for row in rows:
                            expected += (f'main.py:{row}:9: error: Trying to assign name "items" '
                                         'that is not in "__slots__" of type "main.Box"  [misc]\n')
                    self.check(src, expected)

    def test_partial_field_scopes(self):
        self.check('''class Bucket:
    shared = []
    def __init__(this) -> None:
        this.labels = {}
        this.names = []
        this.items = []
        if bool():
            this.names = [1]
            this.labels[2] = 'ok'
    def add(this) -> None:
        this.items.append(1)
        this.shared.append('a')
reveal_type(Bucket().names)
reveal_type(Bucket().items)
reveal_type(Bucket().labels)
reveal_type(Bucket().shared)
''', '''main.py:2:5: error: Need type annotation for "shared" (hint: "shared: list[<type>] = ...")  [var-annotated]
main.py:6:9: error: Need type annotation for "items" (hint: "items: list[<type>] = ...")  [var-annotated]
main.py:13:13: note: Revealed type is "list[int]"
main.py:14:13: note: Revealed type is "list[Any]"
main.py:15:13: note: Revealed type is "dict[int, str]"
main.py:16:13: note: Revealed type is "list[Any]"
''')

    def test_partial_field_atomic_refusals(self):
        prefix = """class Box:
    def __init__(self) -> None:
        self.data = []
"""
        hint = 'main.py:3:9: error: Need type annotation for "data" (hint: "data: list[<type>] = ...")  [var-annotated]\n'
        self.check(prefix + """        alias = self
        alias.data = [True]
        alias.data.append(True)
reveal_type(Box().data)
""", None, rejected_oracle=hint + 'main.py:7:13: note: Revealed type is "list[Any]"\n')
        self.check(prefix + """        reveal_type(self.data)
        self.data.append(1)
reveal_type(Box().data)
""", None, rejected_oracle=hint + """main.py:4:21: note: Revealed type is "list[Any]"
main.py:6:13: note: Revealed type is "list[int]"
""")
        self.check("""class Store:
    xs = []
    def f(self) -> None:
        self.xs.append('a')
    xs.append(1)
reveal_type(Store().xs)
""", None, rejected_oracle="""main.py:4:24: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
main.py:6:13: note: Revealed type is "list[int]"
""")

    def test_dict_pairs_and_keywords(self):
        self.check("""reveal_type(dict([('shop', 5)], sale=False))
reveal_type(dict(hi=1, there='a'))
""", '''main.py:1:13: note: Revealed type is "dict[str, int]"
main.py:2:13: note: Revealed type is "dict[str, object]"
''')
        self.check("""from typing import Dict
pairs = [('tea', 9), ('coffee', 4)]
stock = dict(pairs, soda=0, juice=True)
mixed = dict(pairs, note='low')
reveal_type(stock)
reveal_type(mixed)
prices = dict(pairs, lemon='none')  # type: Dict[str, int]
flags: dict[str, bool] = dict([('ok', 1), (4, False)], log='yes')
names: dict[int, str] = dict(one=2, two='x')
empty = dict([], first='ready')
reveal_type(empty)
""", '''main.py:5:13: note: Revealed type is "dict[str, int]"
main.py:6:13: note: Revealed type is "dict[str, object]"
main.py:7:28: error: Argument "lemon" to "dict" has incompatible type "str"; expected "int"  [arg-type]
main.py:8:32: error: List item 0 has incompatible type "tuple[str, int]"; expected "tuple[str, bool]"  [list-item]
main.py:8:43: error: List item 1 has incompatible type "tuple[int, bool]"; expected "tuple[str, bool]"  [list-item]
main.py:8:60: error: Argument "log" to "dict" has incompatible type "str"; expected "bool"  [arg-type]
main.py:9:34: error: Dict entry 0 has incompatible type "str": "int"; expected "int": "str"  [dict-item]
main.py:9:41: error: Dict entry 1 has incompatible type "str": "str"; expected "int": "str"  [dict-item]
main.py:11:13: note: Revealed type is "dict[str, str]"
''')
        self.check("rows = [('a', True)]\nflags: dict[str, int] = dict(rows, more=3)\n")
        for source in (
            "rows = [(8, 'id')]\nids = dict(rows, extra='id')",
            "dict = 2\nlabels = dict(label='a')",
            "labels = dict([('a', 1)], **{'b': 2})",
            "labels = dict([('a', 1), ('b', None)])",
            "labels = dict([('a', 1)], tag=1, tag=2)",
            "labels = dict([('a', 1)], tag=1)\nclass Late: ...\nunknown = {x for x in labels}",
        ):
            with self.subTest(source=source):
                self.check("bad: str = 2\n" + source + "\n", None)

    def test_partial_dict_scope_isolation(self):
        self.check('''data = {}
def f() -> None:
    data = {}
    data['k'] = 7
    reveal_type(data)
class Bag:
    def f(self) -> None:
        data = {}
        data.update({True: 2.5})
        reveal_type(data)
data[1] = "a"
reveal_type(data)
def take(data: dict[str, int]) -> None:
    data['a'] = 'wrong'
def read() -> None:
    reveal_type(data[0])
''', '''main.py:5:17: note: Revealed type is "dict[str, int]"
main.py:10:21: note: Revealed type is "dict[bool, float]"
main.py:12:13: note: Revealed type is "dict[int, str]"
main.py:14:17: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:16:17: note: Revealed type is "str"
''')
        self.check('''data = {}
def f() -> None:
    data = {}
class Bag:
    def f(self) -> None:
        data = {}
        reveal_type(data)
data[1] = "a"
''', '''main.py:3:5: error: Need type annotation for "data" (hint: "data: dict[<type>, <type>] = ...")  [var-annotated]
main.py:6:9: error: Need type annotation for "data" (hint: "data: dict[<type>, <type>] = ...")  [var-annotated]
main.py:7:21: note: Revealed type is "dict[Any, Any]"
''')
        self.check('''class Store:
    def update(self, item: int) -> None: pass
def apply(data: Store) -> None:
    data.update("bad")
data = {}
data.update({"key": 1})
data()
''', '''main.py:4:17: error: Argument 1 to "update" of "Store" has incompatible type "str"; expected "int"  [arg-type]
main.py:7:1: error: "dict[str, int]" not callable  [operator]
''')

    def test_partial_dict_diagnostics(self):
        self.check('''table = {}
table['a'] = 1
table[0] = 'bad'
table[1] = 'bad'  # type: ignore[index]
table[2] = 'bad'  # type: ignore[assignment]
table[3] = 'bad'  # type: ignore[index, assignment]
reveal_type(table[4])
table.update({5: 'bad'})
table.update({'k': 2})
reveal_type(table)
''', '''main.py:3:7: error: Invalid index type "int" for "dict[str, int]"; expected type "str"  [index]
main.py:3:12: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:4:12: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:4:12: note: Error code "assignment" not covered by "type: ignore" comment
main.py:5:7: error: Invalid index type "int" for "dict[str, int]"; expected type "str"  [index]
main.py:5:7: note: Error code "index" not covered by "type: ignore" comment
main.py:7:13: note: Revealed type is "int"
main.py:7:19: error: Invalid index type "int" for "dict[str, int]"; expected type "str"  [index]
main.py:8:15: error: Dict entry 0 has incompatible type "int": "str"; expected "str": "int"  [dict-item]
main.py:10:13: note: Revealed type is "dict[str, int]"
''')
        self.check('''def f(k: int, v: str) -> None:
    d = {}
    d[k] = v
    d[True] = 'ok'
    reveal_type(d[k])
    d['k'] = 2
    d['k'] = 2  # type: ignore[assignment, index]
''', '''main.py:5:17: note: Revealed type is "str"
main.py:6:7: error: Invalid index type "str" for "dict[int, str]"; expected type "int"  [index]
main.py:6:14: error: Incompatible types in assignment (expression has type "int", target has type "str")  [assignment]
''')

    def test_partial_dict_early_reads(self):
        self.check('''a = {}
alias = a
reveal_type(a['missing'])
a[1] = 'ok'
reveal_type(alias)
reveal_type(a)
b = {}  # type: ignore[var-annotated]
reveal_type(b)
c = {}  # type: ignore[index]
reveal_type(c)
''', '''main.py:1:1: error: Need type annotation for "a" (hint: "a: dict[<type>, <type>] = ...")  [var-annotated]
main.py:3:13: note: Revealed type is "Any"
main.py:5:13: note: Revealed type is "dict[Any, Any]"
main.py:6:13: note: Revealed type is "dict[int, str]"
main.py:8:13: note: Revealed type is "dict[Any, Any]"
main.py:9:1: error: Need type annotation for "c" (hint: "c: dict[<type>, <type>] = ...")  [var-annotated]
main.py:9:1: note: Error code "var-annotated" not covered by "type: ignore" comment
main.py:10:13: note: Revealed type is "dict[Any, Any]"
''')
        self.check('''a = {}
a[1] = {}
b = {}
b[{}] = 'no'
c = {}
c[None] = 1
c['s'] = None
c[2] = 'ok'
reveal_type(c)
d = {}
d.update({})
reveal_type(d)
''', '''main.py:1:1: error: Need type annotation for "a" (hint: "a: dict[<type>, <type>] = ...")  [var-annotated]
main.py:3:1: error: Need type annotation for "b" (hint: "b: dict[<type>, <type>] = ...")  [var-annotated]
main.py:5:1: error: Need type annotation for "c" (hint: "c: dict[<type>, <type>] = ...")  [var-annotated]
main.py:9:13: note: Revealed type is "dict[int, str]"
main.py:10:1: error: Need type annotation for "d" (hint: "d: dict[<type>, <type>] = ...")  [var-annotated]
main.py:12:13: note: Revealed type is "dict[Any, Any]"
''')
        self.check('''def f() -> None:
    d = {}  # type: ignore[var-annotated]
    reveal_type(d)
    d['key'] = 2
    d[42] = 1
    reveal_type(d)
''', '''main.py:3:17: note: Revealed type is "dict[Any, Any]"
main.py:5:7: error: Invalid index type "int" for "dict[str, int]"; expected type "str"  [index]
main.py:6:17: note: Revealed type is "dict[str, int]"
''')

    def test_partial_dict_updates(self):
        self.check('''def copy(source: dict[str, int]) -> dict[str, int]:
    data = {}
    data.update(source)
    data['key'] = 4
    return data
''')
        self.check('''from typing import Any
def f(k: Any, v: Any) -> None:
    a = {}
    a[k] = 1
    b = {}
    b[1] = v
    reveal_type(a)
    reveal_type(b)
    reveal_type(b[42])
''', '''main.py:7:17: note: Revealed type is "dict[Any, int]"
main.py:8:17: note: Revealed type is "dict[int, Any]"
main.py:9:17: note: Revealed type is "Any"
''')

    def test_partial_dict_atomic_refusals(self):
        self.check('''x = {}
x['k'] = 1
x[2] = 'bad'
reveal_type(x)
x.update({'a': 1}, {'b': 2})
''', None, rejected_oracle='''main.py:3:3: error: Invalid index type "int" for "dict[str, int]"; expected type "str"  [index]
main.py:3:8: error: Incompatible types in assignment (expression has type "str", target has type "int")  [assignment]
main.py:4:13: note: Revealed type is "dict[str, int]"
main.py:5:1: error: No overload variant of "update" of "MutableMapping" matches argument types "dict[str, int]", "dict[str, int]"  [call-overload]
main.py:5:1: note: Possible overload variants:
main.py:5:1: note:     def update(self, SupportsKeysAndGetItem[str, int], /) -> None
main.py:5:1: note:     def update(self, SupportsKeysAndGetItem[str, int], /, **kwargs: int) -> None
main.py:5:1: note:     def update(self, Iterable[tuple[str, int]], /) -> None
main.py:5:1: note:     def update(self, Iterable[tuple[str, int]], /, **kwargs: int) -> None
main.py:5:1: note:     def update(self, **kwargs: int) -> None
''')
        self.check('''x = {}
reveal_type(x)
x['a'] = 1
x.clear()
''', None, rejected_oracle='''main.py:1:1: error: Need type annotation for "x" (hint: "x: dict[<type>, <type>] = ...")  [var-annotated]
main.py:2:13: note: Revealed type is "dict[Any, Any]"
''')
        self.check('''x = {}
def f() -> None:
    x[1] = 'a'
reveal_type(x)
''', None, rejected_oracle='''main.py:4:13: note: Revealed type is "dict[int, str]"
''')
        self.check('''x = {}
x[1] = 'a'
def f() -> None:
    x['a'] = 1
    x = {}
    x[2] = 3
''', None, rejected_oracle='''main.py:4:5: error: Name "x" is used before definition  [used-before-def]
main.py:4:7: error: Invalid index type "str" for "dict[int, str]"; expected type "int"  [index]
main.py:4:14: error: Incompatible types in assignment (expression has type "int", target has type "str")  [assignment]
''')

    def test_partial_list_scope_isolation(self):
        self.check('''items = []
def consume() -> None:
    items = []
    items.extend(['ok'])
    reveal_type(items)
class Box:
    def put(self) -> None:
        items = []
        items += [True]
        reveal_type(items)
items.append(1)
reveal_type(items)
items.append('bad')
''', '''main.py:5:17: note: Revealed type is "list[str]"
main.py:10:21: note: Revealed type is "list[bool]"
main.py:12:13: note: Revealed type is "list[int]"
main.py:13:14: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
''')
        self.check('''x = []
x.append(2)
def f(x: list[str]) -> None:
    x.append(1)
    reveal_type(x)
reveal_type(x)
''', '''main.py:4:14: error: Argument 1 to "append" of "list" has incompatible type "int"; expected "str"  [arg-type]
main.py:5:17: note: Revealed type is "list[str]"
main.py:6:13: note: Revealed type is "list[int]"
''')
        self.check('''values = []
values.append('ok')
def read() -> None:
    reveal_type(values)
    values.append(42)
''', '''main.py:4:17: note: Revealed type is "list[str]"
main.py:5:19: error: Argument 1 to "append" of "list" has incompatible type "int"; expected "str"  [arg-type]
''')
        self.check('''class Buffer:
    def append(self, item: str) -> None: pass
def f(out: Buffer) -> None:
    out.append(1)
out = []
out.append(2)
reveal_type(out)
''', '''main.py:4:16: error: Argument 1 to "append" of "Buffer" has incompatible type "int"; expected "str"  [arg-type]
main.py:7:13: note: Revealed type is "list[int]"
''')

    def test_partial_list_early_reads_and_ignores(self):
        self.check('''early = []
reveal_type(early)
alias = early
early.append(42)
reveal_type(early)
reveal_type(alias)
ignored = []  # type: ignore[var-annotated]
reveal_type(ignored)
wrong = []  # type: ignore[assignment]
reveal_type(wrong)
''', '''main.py:1:1: error: Need type annotation for "early" (hint: "early: list[<type>] = ...")  [var-annotated]
main.py:2:13: note: Revealed type is "list[Any]"
main.py:5:13: note: Revealed type is "list[int]"
main.py:6:13: note: Revealed type is "list[Any]"
main.py:8:13: note: Revealed type is "list[Any]"
main.py:9:1: error: Need type annotation for "wrong" (hint: "wrong: list[<type>] = ...")  [var-annotated]
main.py:9:1: note: Error code "var-annotated" not covered by "type: ignore" comment
main.py:10:13: note: Revealed type is "list[Any]"
''')
        self.check('''def collect() -> list[int]:
    result = []
    return result
''', '''main.py:2:5: error: Need type annotation for "result" (hint: "result: list[<type>] = ...")  [var-annotated]
''')

    def test_partial_list_extensions(self):
        self.check('''def build(xs: list[int]) -> None:
    a = []
    a.extend(xs)
    a.extend(['wrong'])
    a.append('bad')  # type: ignore[arg-type]
    a.append('bad')  # type: ignore[var-annotated]
    b = []
    b.extend(['ok'])
    a.extend(b)
    reveal_type(a)
    reveal_type(b)
''', '''main.py:4:15: error: List item 0 has incompatible type "str"; expected "int"  [list-item]
main.py:6:14: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
main.py:6:14: note: Error code "arg-type" not covered by "type: ignore" comment
main.py:9:14: error: Argument 1 to "extend" of "list" has incompatible type "list[str]"; expected "Iterable[int]"  [arg-type]
main.py:10:17: note: Revealed type is "list[int]"
main.py:11:17: note: Revealed type is "list[str]"
''')
        self.check('''x = []
x.extend([True, 1])
reveal_type(x)
x += ['bad']
''', '''main.py:3:13: note: Revealed type is "list[int]"
main.py:4:7: error: List item 0 has incompatible type "str"; expected "int"  [list-item]
''')
        self.check('''ready = []
ready.extend([1, 2])
ready.append(3)
unused = []  # type: ignore[var-annotated]
def local() -> None:
    ready = []
    ready.append('hello')
    ready.extend(['world'])
''')

    def test_partial_list_uninformative_mutations(self):
        self.check('''def f(xs: list[int]) -> None:
    out = []
    out.extend(t for t in xs)
    reveal_type(out)
    out.append('x')
    reveal_type(out)
    spare = []
    spare.append(None)
    spare.extend([])
    reveal_type(spare)
class Worker:
    def run(self) -> None:
        out = []
        reveal_type(out)
out = []
''', '''main.py:2:5: error: Need type annotation for "out" (hint: "out: list[<type>] = ...")  [var-annotated]
main.py:4:17: note: Revealed type is "list[Any]"
main.py:6:17: note: Revealed type is "list[str]"
main.py:7:5: error: Need type annotation for "spare" (hint: "spare: list[<type>] = ...")  [var-annotated]
main.py:10:17: note: Revealed type is "list[Any]"
main.py:13:9: error: Need type annotation for "out" (hint: "out: list[<type>] = ...")  [var-annotated]
main.py:14:21: note: Revealed type is "list[Any]"
main.py:15:1: error: Need type annotation for "out" (hint: "out: list[<type>] = ...")  [var-annotated]
''')
        self.check('''x = []
x.append([])
x.append(1)
reveal_type(x)
y = []
y += [None]
reveal_type(y)
z = []
z.extend([])
reveal_type(z)
''', '''main.py:1:1: error: Need type annotation for "x" (hint: "x: list[<type>] = ...")  [var-annotated]
main.py:4:13: note: Revealed type is "list[int]"
main.py:7:13: note: Revealed type is "list[None]"
main.py:8:1: error: Need type annotation for "z" (hint: "z: list[<type>] = ...")  [var-annotated]
main.py:10:13: note: Revealed type is "list[Any]"
''')
        self.check('''def build(xs: list[int]) -> None:
    out = []
    out.extend(out for out in xs)
    out.append('ok')
    reveal_type(out)
''', '''main.py:2:5: error: Need type annotation for "out" (hint: "out: list[<type>] = ...")  [var-annotated]
main.py:5:17: note: Revealed type is "list[str]"
''')

    def test_partial_list_atomic_refusals(self):
        self.check('''x = []
x.append(2)
def f() -> None:
    x.append('oops')
    x = []
    x.append('ok')
''', None, rejected_oracle='''main.py:4:5: error: Name "x" is used before definition  [used-before-def]
main.py:4:14: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
''')
        self.check('''x = []
def f() -> None:
    x.append(1)
reveal_type(x)
''', None, rejected_oracle='''main.py:4:13: note: Revealed type is "list[int]"
''')
        self.check('''def early() -> None:
    value = []
    reveal_type(value)
    value.extend([1])
    value.append('x')
    value.clear()
''', None, rejected_oracle='''main.py:2:5: error: Need type annotation for "value" (hint: "value: list[<type>] = ...")  [var-annotated]
main.py:3:17: note: Revealed type is "list[Any]"
main.py:5:18: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
''')
        self.check('''lst = []
lst.append(1)
lst.append("wrong")
reveal_type(lst)
lst.extend([1], [2])
''', None, rejected_oracle='''main.py:3:12: error: Argument 1 to "append" of "list" has incompatible type "str"; expected "int"  [arg-type]
main.py:4:13: note: Revealed type is "list[int]"
main.py:5:1: error: Too many arguments for "extend" of "list"  [call-arg]
''')

    def test_append_atomic_fallback(self):
        for tail in (
            "xs.append()", "xs.append(1, 2)", "xs.append(value=1)",
            "xs.append(*xs)", "xs.append(unknown())", "y = xs.append(1)",
            "xs.extend(t for t in xs if t)", "ys = []\n    ys.append(*xs)",
            "ys = []\n    ys = []", "xs.append(1)\n    xs.clear()",
            "for x in xs:\n        y = x\n        xs.append(y, y)",
        ):
            with self.subTest(tail=tail):
                self.check("def f(xs: list[int]) -> None:\n    xs.append('bad')\n"
                           f"    reveal_type(xs)\n    {tail}\n", None)

    def test_join_lists(self):
        self.check('''def render(sep: str, words: list[str], nums: list[int]) -> str:
    "".join(nums)
    sep.join(nums)
    reveal_type(" ".join(words))
    sep.join(["ok", 1])
    return sep.join(words,)
''', '''main.py:2:13: error: Argument 1 to "join" of "str" has incompatible type "list[int]"; expected "Iterable[str]"  [arg-type]
main.py:3:14: error: Argument 1 to "join" of "str" has incompatible type "list[int]"; expected "Iterable[str]"  [arg-type]
main.py:4:17: note: Revealed type is "str"
main.py:5:21: error: List item 1 has incompatible type "int"; expected "str"  [list-item]
''')

    def test_join_generator_diagnostics(self):
        self.check('''from typing import Generator
def parts(n: int) -> Generator[int, None, None]:
    yield 'bad'
def consume(sep: str) -> int:
    return sep.join(parts('bad'))
''', '''main.py:3:5: error: Incompatible types in "yield" (actual type "str", expected type "int")  [misc]
main.py:5:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:5:21: error: Argument 1 to "join" of "str" has incompatible type "Generator[int, None, None]"; expected "Iterable[str]"  [arg-type]
main.py:5:27: error: Argument 1 to "parts" has incompatible type "str"; expected "int"  [arg-type]
''')

    def test_guarded_flag_writes(self):
        source = """from typing import Generator
def chunks(names: list[str], prefix: str, used: bool) -> Generator[str, None, None]:
    if names:
        used = True
    for item in names:
        if used:
            used = False
            reveal_type(used)
            yield prefix if prefix else item
        else:
            reveal_type(used)
            used = True
        reveal_type(used)
    reveal_type(used)
"""
        first = 'main.py:8:25: note: Revealed type is "bool"\n'
        rest = ('main.py:11:25: note: Revealed type is "Literal[False]"\n'
                'main.py:13:21: note: Revealed type is "bool"\n'
                'main.py:14:17: note: Revealed type is "bool"\n')
        self.check(source, first + rest)
        self.check(source.replace("else item", "else 1"), first +
                   'main.py:9:13: error: Incompatible types in "yield" (actual type "str | int", expected type "str")  [misc]\n' + rest)
        for line in ("new_flag = False", "prefix = 'replacement'", "used = item"):
            with self.subTest(line=line):
                self.check("bad: int = 'wrong'\n" + source.replace("used = True", line, 1), None)

    def test_join_writer(self):
        source = '''from collections.abc import Generator, Mapping
from typing import Any

class Context:
    def __init__(self, allow_multiline: bool, indent: int) -> None:
        pass

def dumps(
    obj: Mapping[str, Any], /, *, multiline_strings: bool = False, indent: int = 4
) -> str:
    ctx = Context(multiline_strings, indent)
    return "".join(gen_table_chunks(obj, ctx, name=""))

def gen_table_chunks(
    table: Mapping[str, Any], ctx: Context, *, name: str, inside_aot: bool = False
) -> Generator[str, None, None]:
    yield name
'''
        self.check(source)
        self.check(source.replace("Generator[str", "Generator[int"),
                   'main.py:12:20: error: Argument 1 to "join" of "str" has incompatible type "Generator[int, None, None]"; expected "Iterable[str]"  [arg-type]\n'
                   'main.py:17:5: error: Incompatible types in "yield" (actual type "str", expected type "int")  [misc]\n')

    def test_generator_pair_scope(self):
        self.check('''from typing import Mapping
def render(rows: Mapping[str, int], value: bytes, pairs: list[tuple[str, int]]) -> str:
    text = ", ".join(f"{rows} = {value}" for rows, value in rows.items())
    reveal_type(rows)
    reveal_type(value)
    text = "".join(value for (key, value) in pairs)
    return text
''', '''main.py:4:17: note: Revealed type is "typing.Mapping[str, int]"
main.py:5:17: note: Revealed type is "bytes"
main.py:6:20: error: Generator has incompatible item type "int"; expected "str"  [misc]
''')

    def test_generator_pair_consumers(self):
        self.check('''from typing import Generator
def take(xs: Generator[int, None, None]) -> None: pass
def run(rows: dict[str, int], names: list[str]) -> bool:
    take((n for k, n in rows.items()))
    names.extend(k for [k, n] in rows.items())
    return all(k for k, n in rows.items())
''')
        self.check('''from typing import Mapping
def render(rows: Mapping) -> str:
    return ", ".join(
        f"{k} = {v}"
        for k, v in rows.items()
    )
''')

    def test_generator_pair_receiver(self):
        self.check('''def rows(n: int) -> dict[str, int]:
    return {"x": n}
def render() -> str:
    return "".join(k for k, v in rows("x").items())
''', 'main.py:4:39: error: Argument 1 to "rows" has incompatible type "str"; expected "int"  [arg-type]\n')

    def test_generator_pair_atomic_refusal(self):
        for clause in ("k, k in xs.items()", "k, *v in xs.items()", "k, (v, w) in xs.items()",
                       "k, v, w in xs.items()", "k, v in xs.items(1)", "k, v in xs",
                       "k, v in xs.values()", "k, v in xs.items() if k",
                       "k, v in xs.items() for w in xs", "k, v in triples"):
            with self.subTest(clause=clause):
                self.check("def run(xs: dict[str, int], triples: list[tuple[str, int, int]]) -> str:\n"
                           "    bad: str = 1\n"
                           f"    return ''.join(k for {clause})\n", None)

    def test_generator_expression_scope(self):
        self.check('''def f(sep: str, xs: list[str], nums: list[int], x: int) -> str:
    sep.join(x for x in xs)
    reveal_type(x)
    sep.join(xs for xs in xs)
    reveal_type(xs)
    sep.join("".join(x for x in xs) + str(x) for x in nums)
    reveal_type(sep.join(x for x in nums))
    reveal_type(x)
    return sep.join(str(x) for x in nums)
''', '''main.py:3:17: note: Revealed type is "int"
main.py:5:17: note: Revealed type is "list[str]"
main.py:7:17: note: Revealed type is "str"
main.py:7:26: error: Generator has incompatible item type "int"; expected "str"  [misc]
main.py:8:17: note: Revealed type is "int"
''')

    def test_conditional_generator_scope(self):
        source = '''def show(x: int) -> str: return str(x)
def render(xs: list[object], x: str) -> str:
    labels = "".join(show(x) if isinstance(x, int) else "-" for x in xs)
    return labels + x
'''
        self.check(source)
        reversed_guard = source.replace("if isinstance", "if not isinstance")
        self.check(reversed_guard,
                   'main.py:3:27: error: Argument 1 to "show" has incompatible type "object"; expected "int"  [arg-type]\n')
        self.check(reversed_guard.replace("in xs)", "in xs if x)"), None)

    def test_generator_expression_diagnostics(self):
        self.check('''def render(nums: list[int], words: list[str]) -> int:
    "".join(n for n in nums)
    "".join((w.encode() for w in words),)
    "".join(missing for w in words)
    "".join(w for w in absent)
    "".join(n for n in 42)
    reveal_type(w)
    return "".join(n for n in nums)
''', '''main.py:2:13: error: Generator has incompatible item type "int"; expected "str"  [misc]
main.py:3:14: error: Generator has incompatible item type "bytes"; expected "str"  [misc]
main.py:4:13: error: Name "missing" is not defined  [name-defined]
main.py:5:24: error: Name "absent" is not defined  [name-defined]
main.py:6:24: error: "int" has no attribute "__iter__"; maybe "__int__"? (not iterable)  [attr-defined]
main.py:7:17: error: Name "w" is not defined  [name-defined]
main.py:7:17: note: Revealed type is "Any"
main.py:8:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:8:20: error: Generator has incompatible item type "int"; expected "str"  [misc]
''')

    def test_all_generator_predicate(self):
        source = '''def is_suitable_inline_table(t: str, ctx: int) -> bool:
    return True
def check(v: list[str], ctx: int) -> bool:
    return all(is_suitable_inline_table(t, ctx) for t in v)
'''
        self.check(source)
        self.check(source.replace("list[str], ctx: int", "list[int], ctx: str"),
                   '''main.py:4:41: error: Argument 1 to "is_suitable_inline_table" has incompatible type "int"; expected "str"  [arg-type]
main.py:4:44: error: Argument 2 to "is_suitable_inline_table" has incompatible type "str"; expected "int"  [arg-type]
''')

    def test_all_generator_scope(self):
        self.check('''def f(xs: list[str], x: int) -> bool:
    reveal_type(all((xs for xs in xs),))
    reveal_type(xs)
    all(all(x for x in xs) for x in xs)
    reveal_type(x)
    all(n for n in xs)
    reveal_type(n)
    return all(x for x in xs)
''', '''main.py:2:17: note: Revealed type is "bool"
main.py:3:17: note: Revealed type is "list[str]"
main.py:5:17: note: Revealed type is "int"
main.py:7:17: error: Name "n" is not defined  [name-defined]
main.py:7:17: note: Revealed type is "Any"
''')

    def test_all_generator_shadowing(self):
        self.check("class all:\n    pass\nreveal_type(all())\n",
                   'main.py:3:13: note: Revealed type is "main.all"\n')
        self.check('''from typing import Generator
def all(values: Generator[int, None, None]) -> str:
    return "custom"
def f(xs: list[str]) -> str:
    return all(x for x in xs)
''', '''main.py:5:16: error: Generator has incompatible item type "str"; expected "int"  [misc]
''')

    def test_all_generator_fallback(self):
        for call in ("all()", "all(xs)", "all(x for x in xs,)",
                     "all((x for x in xs), xs)", "all(x for x in xs if x)",
                     "all(x for x in xs for y in xs)", "all(x for x, y in xs)",
                     "all(all(x for x in xs) for all in xs)"):
            with self.subTest(call=call):
                self.check(f"error: int = 'bad'\ndef f(xs: list[str]) -> bool:\n    return {call}\n", None)
        self.check("def f(all: int, xs: list[str]) -> bool:\n    return all(x for x in xs)\n", None)
        self.check("all: int = 1\nxs: list[int] = [1]\nall(x for x in xs)\n", None)

    def test_generator_expression_parameter(self):
        self.check('''from typing import Generator
def take(values: Generator[int, None, None]) -> int:
    return 0
def f(words: list[str], nums: list[int]) -> int:
    take(n for n in nums)
    take(values=(w for w in words))
    return take(len(w) for w in words)
''', '''main.py:6:18: error: Generator has incompatible item type "str"; expected "int"  [misc]
''')

    def test_generator_expression_multiline(self):
        source = r'''def format_literal(item: int, ctx: str, *, nest_level: int) -> str:
    return ctx
def render(obj: list[int], ctx: str, item_indent: str, nest_level: int) -> str:
    return ",\n".join(
        item_indent + format_literal(item, ctx, nest_level=nest_level + 1)
        for item in obj
    )
'''
        self.check(source)
        self.check(source.replace('list[int]', 'list[str]'),
                   'main.py:5:38: error: Argument 1 to "format_literal" has incompatible type "str"; expected "int"  [arg-type]\n')

    def test_join_fallback(self):
        for call in ('"".join()', '"".join(xs, xs)', '"".join(iterable=xs)',
                     'bad.join(xs)', '"".join(bad)', '"".join(x for x in xs if x)',
                     '"".join(x for x in xs for y in xs)', '"".join(x for x, y in xs)',
                     '"".join(int(x) for x in xs)', '"".join((x for x in xs), xs)'):
            with self.subTest(call=call):
                self.check(f'xs: list[int] = [1]\nbad: int = "x"\n{call}\n', None)

    def test_generator_producer_and_consumer(self):
        self.check(
            "from collections.abc import Generator\n"
            "def parts(limit: int) -> Generator[str, None, None]:\n"
            "    yield 1\n    yield\n    yield 'a'\n    return 1\n"
            "def consume() -> None:\n"
            "    reveal_type(parts(1))\n"
            "    for item in parts('bad'):\n"
            "        bad: int = item\n",
            'main.py:3:5: error: Incompatible types in "yield" (actual type "int", expected type "str")  [misc]\n'
            'main.py:4:5: error: Yield value expected  [misc]\n'
            'main.py:6:5: error: No return value expected  [return-value]\n'
            'main.py:8:17: note: Revealed type is "typing.Generator[str, None, None]"\n'
            'main.py:9:23: error: Argument 1 to "parts" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:10:20: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n',
        )

    def test_generator_flow(self):
        self.check(
            "from typing import Generator\n"
            "def empty() -> Generator[None, None, None]: yield\n"
            "def numbers(xs: list[int]) -> Generator[int, None, None]:\n"
            "    for x in xs:\n        yield x\n    return\n"
            "def convert(xs: Generator[float, None, None]) -> Generator[str, None, None]:\n"
            "    for x in xs:\n        yield str(x)\n"
            "def use(xs: list[int]) -> None:\n"
            "    values = convert(numbers(xs))\n"
            "    for text in values:\n        buf: bytes = text.encode()\n"
        )

    def test_recursive_writer_yields(self):
        # Reduced Tomli-W writer: keep the yields at 83 and 97, not table building.
        source = r'''from typing import Generator, Mapping, Any
class Context:
    pass
def gen_table_chunks(
    table: Mapping[str, Any], ctx: Context, *, name: str, inside_aot: bool = False,
) -> Generator[str, None, None]:
    if name != "":
        yield f"[[{name}]]\n" if inside_aot else f"[{name}]\n"
    for display_name, v in table.items():
        in_aot = inside_aot
        if in_aot:
            yield "\n"
        yield from gen_table_chunks(v, ctx, name=display_name, inside_aot=in_aot)
'''
        self.check(source)
        self.check(
            source.replace(r'f"[{name}]\n"', "42").replace("name=display_name", "name=1"),
            'main.py:8:9: error: Incompatible types in "yield" (actual type "str | int", expected type "str")  [misc]\n'
            'main.py:13:50: error: Argument "name" to "gen_table_chunks" has incompatible type "int"; expected "str"  [arg-type]\n',
        )

    def test_delegated_items_and_calls(self):
        self.check(
            "from typing import Generator\n"
            "def nums(n: int) -> Generator[int, None, None]:\n"
            "    yield n\n"
            "def parts(xs: list[int], flag: bool) -> Generator[str, None, None]:\n"
            "    if flag:\n        yield from nums('bad')\n"
            "    else:\n        yield from xs\n"
            "    yield from 1\n"
            "    yield from nums()\n",
            'main.py:6:9: error: Incompatible types in "yield from" (actual type "int", expected type "str")  [misc]\n'
            'main.py:6:25: error: Argument 1 to "nums" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:8:9: error: Incompatible types in "yield from" (actual type "int", expected type "str")  [misc]\n'
            'main.py:9:5: error: "yield from" can\'t be applied to "int"  [misc]\n'
            'main.py:10:5: error: Incompatible types in "yield from" (actual type "int", expected type "str")  [misc]\n'
            'main.py:10:16: error: Missing positional argument "n" in call to "nums"  [call-arg]\n',
        )

    def test_imported_delegation(self):
        self.check(
            "from typing import Generator\nfrom api import nums\n"
            "def relay(n: int) -> Generator[float, None, None]:\n"
            "    if n > 0:\n        yield from nums(n)\n"
            "    else:\n        yield from relay(1)\n",
            dependency="from typing import Generator\n"
                       "def nums(n: int) -> Generator[int, None, None]: yield n\n",
        )

    def test_guarded_delegation_after_narrowing(self):
        source = """from typing import Generator
def relay(xs: list[int], x: int | str) -> Generator[str, None, None]:
    for n in xs:
        if isinstance(x, int):
            yield "number"
        elif n > 0 and all(t for t in xs):
            yield from x
        else:
            yield x
"""
        self.check(source)
        self.check(source.replace("yield from x", "yield from xs"),
                   'main.py:7:13: error: Incompatible types in "yield from" (actual type "int", expected type "str")  [misc]\n')

    def test_generator_flag_scope(self):
        header = ("from typing import Generator\n"
                  "def f(flag: bool) -> Generator[str, None, None]:\n"
                  "    if flag:\n        yield 'one'\n")
        self.check(header + "    else:\n        yield 'two'\n    yield 'a' if flag else 'b'\n")
        for arm in ("", "    else:\n"):
            with self.subTest(arm=arm):
                self.check("bad: int = 'x'\n" + header + arm + "        yield 'a' if flag else 1\n", None)

    def test_guarded_generator(self):
        self.check(
            "from __future__ import annotations\n"
            "TYPE_CHECKING = False\nif TYPE_CHECKING:\n"
            "    from collections.abc import Generator\n"
            "def parts() -> Generator[str, None, None]:\n"
            "    yield 1  # type: ignore[misc]\n"
            "    yield missing\n",
            'main.py:7:11: error: Name "missing" is not defined  [name-defined]\n',
        )

    def test_imported_generator(self):
        for item, value in (("str", "'abc'"), ("int", "1")):
            with self.subTest(item=item):
                self.check(
                    "from typing import IO\nfrom api import parts\n"
                    "def emit(out: IO[bytes]) -> None:\n"
                    "    for chunk in parts(limit=1):\n"
                    "        out.write(chunk.encode())\n",
                    "" if item == "str" else
                    'main.py:5:19: error: "int" has no attribute "encode"  [attr-defined]\n',
                    "from typing import Generator\n"
                    f"def parts(*, limit: int) -> Generator[{item}, None, None]:\n"
                    f"    yield {value}\n",
                )

    def test_generator_completion(self):
        header = "from typing import Generator\ndef done() -> Generator[int, None, str]:\n    yield 1\n"
        self.check(header + "    return 'done'\nreveal_type(done())\n",
                   'main.py:5:13: note: Revealed type is "typing.Generator[int, None, str]"\n')
        self.check(header, "main.py:2:1: error: Missing return statement  [return]\n")
        self.check(header + "    return\n", "main.py:4:5: error: Return value expected  [return-value]\n")
        self.check(header + "    return 1\n",
                   'main.py:4:12: error: Incompatible return value type (got "int", expected "str")  [return-value]\n')
        self.check(header + "    return 'done'\n"
                   "def take(a: Generator[float, None, object]) -> None: pass\n"
                   "def reject(a: Generator[int, None, None]) -> None: pass\n"
                   "take(done())\nreject(done())\n",
                   'main.py:8:8: error: Argument 1 to "reject" has incompatible type "Generator[int, None, str]"; '
                   'expected "Generator[int, None, None]"  [arg-type]\n')
        self.check("from typing import Generator\n"
                   "def take(a: Generator[int, None, str]) -> None: pass\n"
                   "xs: list[int] = [1]\ntake(x for x in xs)\n", None)

    def test_implicit_generator_contracts(self):
        self.check("def f(flag: bool) -> object:\n    if flag:\n        return 1\n"
                   "    yield 2\n    return 3\nreveal_type(f(True))\n",
                   "main.py:3:9: error: No return value expected  [return-value]\n"
                   "main.py:5:5: error: No return value expected  [return-value]\n"
                   'main.py:6:13: note: Revealed type is "object"\n')
        header = "from typing import Any\ndef f(x: Any) -> object:\n    yield from x\n"
        self.check(header + "    return\n")
        self.check(header + "    return x\n",
                   'main.py:4:5: error: Returning Any from function declared to return "None"  [no-any-return]\n',
                   flags=("--warn-return-any",))
        self.check(header.replace("object", "Any") + "    yield\n    return 2\n")
        self.check(header + "    yield from 1\n",
                   'main.py:4:5: error: "yield from" can\'t be applied to "int"  [misc]\n')
        for result in ("int", "str", "None", "Callable[[], None]"):
            self.check("from typing import Any, Callable\ndef delegate(n: int) -> Any:\n    yield n\n"
                       f"def emit() -> {result}:\n"
                       '    yield from delegate("bad")\n    yield unknown\n    x: int = "bad"\n    return "done"\n',
                       'main.py:4: error: The return type of a generator function should be "Generator" or one of its supertypes  [misc]\n'
                       'main.py:5:25: error: Argument 1 to "delegate" has incompatible type "str"; expected "int"  [arg-type]\n'
                       'main.py:6:11: error: Name "unknown" is not defined  [name-defined]\n'
                       'main.py:7:14: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n')

    def test_generator_fallback(self):
        header = "def f() -> Generator[int, None, None]:\n"
        for source in (
            header + "    yield 1\n",
            "from typing import Generator\n" + header + "    pass\n",
            "yield 1\n", "def f() -> int:\n    yield 1\n    x = yield 2\n",
            "def f() -> list[int]:\n    yield 1\n", "def f():\n    yield 1\n",
            *("from typing import Generator\n" + header.replace("int, None, None", args)
              + "    yield 1\n" for args in ("int, str, None", "int, None, list[str]", "list[int], None, None")),
            *("from typing import Generator\n" + header + "    yield 'bad'\n    " + tail + "\n"
              for tail in ("yield from f().send(None)", "x = yield from f()",
                           "if 1 > 0:\n        yield from int(1)", "x = yield 2", "yield 1, 2",
                           "it = f()\n    it.send(None)", "yield [1]")),
        ):
            with self.subTest(source=source):
                self.check("error: int = 'bad'\n" + source, None)

    def test_iteration_types(self):
        lines = ["from typing import IO, Mapping, Any"]
        errors = []
        for i, (source, item) in enumerate((
            ("list[bool]", "bool"), ("dict[int, str]", "int"),
            ("Mapping[str, Any]", "str"), ("str", "str"), ("bytes", "int"),
            ("IO[str]", "str"), ("IO[bytes]", "bytes"),
        )):
            lines.extend((f"def f{i}(xs: {source}) -> None:", "    for x in xs:",
                          "        y = x", "        reveal_type(y)"))
            errors.append(f'main.py:{len(lines)}:21: note: Revealed type is "{item}"\n')
        self.check("\n".join(lines), "".join(errors))

    def test_iteration_call_and_body(self):
        for item in ("str", "int"):
            with self.subTest(item=item):
                self.check(
                    "from typing import IO\nfrom api import parts\n"
                    "def emit(out: IO[bytes]) -> None:\n"
                    "    for chunk in parts(limit=1):\n"
                    "        out.write(chunk.encode())\n"
                    "        reveal_type(chunk)\n"
                    "        bad: bool = chunk\n",
                    ('' if item == "str" else
                     'main.py:5:19: error: "int" has no attribute "encode"  [attr-defined]\n')
                    + f'main.py:6:21: note: Revealed type is "{item}"\n'
                    + f'main.py:7:21: error: Incompatible types in assignment (expression has type "{item}", variable has type "bool")  [assignment]\n',
                    f"def parts(*, limit: int) -> list[{item}]:\n    return []\n",
                )

    def test_iteration_source_and_target_errors(self):
        self.check(
            "def items(n: int) -> list[str]:\n    return []\n"
            "def run(x: int) -> None:\n"
            "    for x in items('s'):\n        reveal_type(x)\n"
            "    for y in x:\n        reveal_type(y)\n        bad: str = x\n",
            'main.py:4:5: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
            'main.py:4:20: error: Argument 1 to "items" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:5:21: note: Revealed type is "int"\n'
            'main.py:6:14: error: "int" has no attribute "__iter__"; maybe "__int__"? (not iterable)  [attr-defined]\n'
            'main.py:7:21: note: Revealed type is "Any"\n'
            'main.py:8:20: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n',
        )

    def test_unpack_mapping_yield(self):
        self.check(
            'from collections.abc import Mapping, Generator\n'
            'from typing import Any\n'
            'def chunks(table: Mapping[str, Any]) -> Generator[str, None, None]:\n'
            '    for k, v in table.items():\n'
            '        reveal_type(k)\n'
            '        reveal_type(v)\n'
            '        yield k\n'
            '        bad: int = k\n',
            'main.py:5:21: note: Revealed type is "str"\n'
            'main.py:6:21: note: Revealed type is "Any"\n'
            'main.py:8:20: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n',
        )

    def test_unpack_typed_body(self):
        self.check(
            'def consume(key: str, value: int) -> None: pass\n'
            'def run(xs: dict[int, str]) -> None:\n'
            '    for (key, value) in xs.items():\n'
            '        reveal_type(key)\n'
            '        reveal_type(value)\n'
            '        consume(key, value)\n',
            'main.py:4:21: note: Revealed type is "int"\n'
            'main.py:5:21: note: Revealed type is "str"\n'
            'main.py:6:17: error: Argument 1 to "consume" has incompatible type "int"; expected "str"  [arg-type]\n'
            'main.py:6:22: error: Argument 2 to "consume" has incompatible type "str"; expected "int"  [arg-type]\n',
        )

    def test_unpack_arity(self):
        self.check(
            'def run(xs: dict[str, int]) -> None:\n'
            '    for a, b, c in xs.items():\n'
            '        reveal_type(a)\n'
            '        reveal_type(c)\n'
            '    for d, in xs.items():\n'
            '        reveal_type(d)\n'
            '        bad: int = "x"\n',
            'main.py:2:5: error: Need more than 2 values to unpack (3 expected)  [misc]\n'
            'main.py:3:21: note: Revealed type is "Any"\n'
            'main.py:4:21: note: Revealed type is "Any"\n'
            'main.py:5:5: error: Too many values to unpack (1 expected, 2 provided)  [misc]\n'
            'main.py:6:21: note: Revealed type is "Any"\n'
            'main.py:7:20: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n',
        )

    def test_unpack_scope(self):
        self.check(
            'def run(xs: dict[str, int], key: object, value: object) -> None:\n'
            '    for [key, value] in xs.items():\n'
            '        reveal_type(key)\n'
            '        reveal_type(value)\n'
            '    reveal_type(key)\n'
            '    reveal_type(value)\n',
            'main.py:3:21: note: Revealed type is "str"\n'
            'main.py:4:21: note: Revealed type is "int"\n'
            'main.py:5:17: note: Revealed type is "object"\n'
            'main.py:6:17: note: Revealed type is "object"\n',
        )

    def test_unpack_imported_call(self):
        self.check(
            'from api import rows\n'
            'def run(key: int) -> None:\n'
            '    for key, value in rows("x").items():\n'
            '        reveal_type(key)\n'
            '        reveal_type(value)\n'
            '        ok: str = value\n',
            'main.py:3:5: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
            'main.py:3:28: error: Argument 1 to "rows" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:4:21: note: Revealed type is "int"\n'
            'main.py:5:21: note: Revealed type is "Any"\n',
            'from typing import Mapping, Any\n'
            'def rows(n: int) -> Mapping[str, Any]:\n'
            '    return {}\n',
        )

    def test_unpack_target_errors(self):
        self.check(
            'def run(xs: dict[str, int], key: int, value: str) -> None:\n'
            '    for key, value in xs.items():\n'
            '        reveal_type(key)\n'
            '        reveal_type(value)\n',
            'main.py:2:5: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
            'main.py:2:5: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]\n'
            'main.py:3:21: note: Revealed type is "int"\n'
            'main.py:4:21: note: Revealed type is "str"\n',
        )

    def test_unpack_matching_and_duplicate_errors(self):
        self.check(
            "def run(xs: dict[str, int]) -> None:\n"
            "    for key, value in xs.items():\n"
            "        text: str = key\n"
            "        number: int = value\n"
        )
        self.check(
            "def run(xs: dict[str, str], x: int, y: int) -> None:\n"
            "    for x, y in xs.items():\n        pass\n",
            'main.py:2:5: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n',
        )

    def test_unpack_atomic_fallback(self):
        for loop in (
            "for k, v in xs:",
            "for k, v in xs.items(1):",
            "for k, v in xs.values():",
            "for k, *v in xs.items():",
            "for k, (v, w) in xs.items():",
            "for k, k in xs.items():",
            "for k, v in xs.items():\n        reveal_type(v)\n        int(1)",
            "for k, v in xs.items():\n        if isinstance(v, int):\n            pass",
            "for k, v in xs.items():\n        break",
            "reveal_type(v)\n    for k, v in xs.items():",
        ):
            with self.subTest(loop=loop):
                self.check("def run(xs: dict[str, int]) -> None:\n"
                           "    bad: str = 1\n    " + loop + "\n        pass\n", None)

    def test_iteration_control_flow(self):
        self.check(
            "def take(i: int) -> None: pass\n"
            "def run(xs: list[int], x: object) -> int:\n"
            "    for x in xs:\n        take(x)\n"
            "        for s in 'abc':\n            take(s)\n"
            "        take(x)\n"
            "    take(x)\n"
            "    for s in 'abc':\n        return s\n",
            'main.py:2:1: error: Missing return statement  [return]\n'
            'main.py:6:18: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:8:10: error: Argument 1 to "take" has incompatible type "object"; expected "int"  [arg-type]\n'
            'main.py:10:16: error: Incompatible return value type (got "str", expected "int")  [return-value]\n',
        )
        self.check("def first(xs: list[int]) -> int:\n"
                   "    for x in xs:\n        return x\n    return 0\n")

    def test_guarded_mapping_items(self):
        source = """from typing import Mapping
def take(x: int) -> None: pass
def run(data: Mapping[str, int], x: object, v: object) -> None:
    if isinstance(x, int):
        for k, v in data.items():
            if v < 0:
                take(x)
                return
            else:
                take(k)
    else:
        take(v)
    take(x)
"""
        self.check(source, """main.py:10:22: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:12:14: error: Argument 1 to "take" has incompatible type "object"; expected "int"  [arg-type]
main.py:13:10: error: Argument 1 to "take" has incompatible type "object"; expected "int"  [arg-type]
""")
        self.check(source + "    unknown()\n", None)

    def test_guard_in_mapping_loop_may_not_run(self):
        self.check("""from typing import Mapping
def take(x: int) -> None: pass
def run(data: Mapping[str, int], x: object) -> None:
    for k, v in data.items():
        if not isinstance(x, int):
            raise ValueError(k)
        take(x)
    take(x)
""", 'main.py:8:10: error: Argument 1 to "take" has incompatible type "object"; expected "int"  [arg-type]\n')

    def test_branch_in_loop(self):
        self.check("""def take(n: int) -> None: pass
def first(xs: list[int], x: object) -> int:
    for x in xs:
        if x < 0:
            take(x)
            return 'bad'
        else:
            bad: str = x
            raise ValueError
    take(x)
""", '''main.py:2:1: error: Missing return statement  [return]
main.py:6:20: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:8:24: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:10:10: error: Argument 1 to "take" has incompatible type "object"; expected "int"  [arg-type]
''')

    def test_loop_in_branch(self):
        self.check("""def take(n: int) -> None: pass
def first(xs: list[str], n: int, x: object) -> int:
    if n != 0:
        return 0
    else:
        for x in xs:
            take(x)
            return x
    take(x)
""", '''main.py:2:1: error: Missing return statement  [return]
main.py:7:18: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:8:20: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:9:10: error: Argument 1 to "take" has incompatible type "object"; expected "int"  [arg-type]
''')

    def test_iteration_arm_joins(self):
        self.check("""def take(n: int) -> None: pass
def run(xs: list[int], n: int, x: object) -> None:
    if n < 0:
        for x in xs:
            if x > 0:
                return
            take(x)
    else:
        take(x)
    take(x)
""", '''main.py:9:14: error: Argument 1 to "take" has incompatible type "object"; expected "int"  [arg-type]
main.py:10:10: error: Argument 1 to "take" has incompatible type "object"; expected "int"  [arg-type]
''')

    def test_nested_iteration_atomic_fallback(self):
        for tail in (
            "for x in xs:\n        if x < 0:\n            return\n        else:\n            raise ValueError\n        pass",
            "for x in xs:\n        if x < 0:\n            obj = x",
            "for x in xs:\n        if x < 0:\n            reveal_type(x)\n        else:\n            int(1)",
            "if n < 0:\n        for x in xs:\n            pass\n        else:\n            pass",
            "if n < 0:\n        for x in xs:\n            reveal_type(x)\n            int(1)",
            "if n < 0:\n        return\n        for x in xs:\n            pass",
        ):
            with self.subTest(tail=tail):
                self.check("def f(xs: list[int], n: int, obj: object) -> None:\n"
                           f"    bad: str = n\n    {tail}\n", None)

    def test_iteration_atomic_fallback(self):
        for tail in (
            "for x, y in xs:\n        pass", "for x in xs:\n        break",
            "for x in xs:\n        reveal_type(x)\n        int(1)",
            "for x in xs:\n        return\n        int(1)",
            "for x in xs:\n        pass\n    else:\n        int(1)",
            "for x in unknown():\n        pass", "for x in x:\n        pass",
            "for x in xs:\n        pass\n    int(1)",
        ):
            with self.subTest(tail=tail):
                self.check("def run(xs: list[int]) -> None:\n    bad: str = 1\n    " + tail, None)

    def test_scalar_matrix(self):
        lines, errors = [], []
        for target in TYPES:
            line = f"items_{target}: list[{target}] = ["
            for i, (actual, literal) in enumerate(LITERALS.items()):
                if not compatible(actual, target):
                    errors.append(
                        f"main.py:{len(lines)+1}:{len(line)+1}: error: List item {i} "
                        f'has incompatible type "{actual}"; expected "{target}"  [list-item]\n'
                    )
                line += literal + ", "
            lines.append(line + "]")
        for key, value in product(TYPES, repeat=2):
            line = f"entries_{key}_{value}: dict[{key}, {value}] = {{"
            for i, (k, v) in enumerate(product(LITERALS, repeat=2)):
                if not compatible(k, key) or not compatible(v, value):
                    errors.append(
                        f"main.py:{len(lines)+1}:{len(line)+1}: error: Dict entry {i} "
                        f'has incompatible type "{k}": "{v}"; expected "{key}": "{value}"  [dict-item]\n'
                    )
                line += f"{LITERALS[k]}: {LITERALS[v]}, "
            lines.append(line + "}")
        self.check("\n".join(lines), "".join(errors))

    def test_context_and_locations(self):
        self.check(
            "from api import scores\n"
            "reveal_type(scores)\n"
            "def check() -> None:\n"
            "    xs: list[float] = []\n"
            "    xs = [1, True, 3.5, 'oops']\n"
            "    data: dict[str, int] = {\n"
            "        'ok': 2,\n"
            "        1: 'bad',\n"
            "        'bad':\n"
            "            None,  # type: ignore[dict-item]\n"
            "    }\n"
            "    reveal_type(xs)\n",
            'main.py:2:13: note: Revealed type is "dict[str, int]"\n'
            'main.py:5:25: error: List item 3 has incompatible type "str"; expected "float"  [list-item]\n'
            'main.py:8:9: error: Dict entry 1 has incompatible type "int": "str"; expected "str": "int"  [dict-item]\n'
            'main.py:12:17: note: Revealed type is "list[float]"\n',
            dependency="scores: dict[str, int] = {}\n",
        )

    def test_wrong_ignore_does_not_hide_items(self):
        self.check(
            "x: list[str] = [1, 2]  # type: ignore[assignment]\n",
            'main.py:1:17: error: List item 0 has incompatible type "int"; expected "str"  [list-item]\n'
            'main.py:1:17: note: Error code "list-item" not covered by "type: ignore" comment\n'
            'main.py:1:20: error: List item 1 has incompatible type "int"; expected "str"  [list-item]\n',
        )

    def test_clean(self):
        self.check(
            "xs: list[int] = [1, True,]\n"
            "ys: dict[str, float] = {'x': 1, 'y': 1.5}\n"
            "xs = ['bad']  # type: ignore[list-item]\n"
        )

    def test_imported_round_trips(self):
        api = ["from typing import Any, Mapping"]
        caller, notes = ["import api"], []
        types = [f"list[{t}]" for t in TYPES]
        types.extend(f"dict[{k}, {v}]" for k, v in product(TYPES, repeat=2))
        types.extend(f"Mapping[{k}, {v}]" for k, v in product(TYPES, (*TYPES, "Any")))
        for i, typ in enumerate(types):
            api.append(f"def echo{i}(items: {typ}) -> {typ}:\n    return items")
            empty = "[]" if typ.startswith("list") else "{}"
            caller.append(f"reveal_type(api.echo{i}(items={empty}))")
            shown = "typing." + typ if typ.startswith("Mapping") else typ
            notes.append(f'main.py:{len(caller)}:13: note: Revealed type is "{shown}"\n')
        self.check("\n".join(caller), "".join(notes), "\n".join(api))

    def test_imported_keyword_rename_and_repair(self):
        caller = (
            "from api import pack\n"
            "xs: list[int] = []\n"
            "tags: dict[str, int] = {}\n"
            "reveal_type(pack(xs, label=tags))\n"
        )
        reveal = 'main.py:4:13: note: Revealed type is "dict[str, int]"\n'
        self.check(caller, reveal, API.replace("labels", "label"))
        self.check(
            caller,
            'main.py:4:13: error: Unexpected keyword argument "label" for "pack"; '
            'did you mean "labels"?  [call-arg]\n'
            'main.py:4:13: note: "pack" defined in "api"\n' + reveal,
            API,
        )
        self.check(caller.replace("label=", "labels="), reveal, API)

    def test_contextual_results(self):
        self.check(
            "import api\n"
            "def numbers() -> list[int]:\n"
            "    return [True, 1]\n"
            "def forward(xs: list[int]) -> dict[str, int]:\n"
            "    return api.pack(xs, labels={'red': 2})\n"
            "result: dict[str, int] = forward(numbers())\n"
            "result = api.pack([], labels={})\n"
            "reveal_type(result)\n",
            'main.py:8:13: note: Revealed type is "dict[str, int]"\n',
            API,
        )

    def test_call_and_return_errors(self):
        self.check(
            "import api\n"
            "xs: list[str] = []\n"
            "tags: dict[str, str] = {}\n"
            "api.pack(xs, labels=tags)\n"
            "api.pack([1, 'bad'], labels={1: 'bad'})\n"
            "def bad(xs: list[int]) -> list[str]:\n"
            "    return xs\n"
            "def wrong() -> dict[str, int]:\n"
            "    return {'a': 'bad'}\n"
            "x: list[int] = xs\n",
            'main.py:4:10: error: Argument 1 to "pack" has incompatible type "list[str]"; expected "list[int]"  [arg-type]\n'
            'main.py:4:21: error: Argument "labels" to "pack" has incompatible type "dict[str, str]"; expected "dict[str, int]"  [arg-type]\n'
            'main.py:5:14: error: List item 1 has incompatible type "str"; expected "int"  [list-item]\n'
            'main.py:5:30: error: Dict entry 0 has incompatible type "int": "str"; expected "str": "int"  [dict-item]\n'
            'main.py:7:12: error: Incompatible return value type (got "list[int]", expected "list[str]")  [return-value]\n'
            'main.py:9:13: error: Dict entry 0 has incompatible type "str": "str"; expected "str": "int"  [dict-item]\n'
            'main.py:10:16: error: Incompatible types in assignment (expression has type "list[str]", variable has type "list[int]")  [assignment]\n',
            API,
        )

    def test_mutable_arguments_are_invariant(self):
        self.check(
            "def accept(xs: list[float], data: dict[str, object]) -> None: pass\n"
            "ints: list[int] = []\n"
            "counts: dict[str, int] = {}\n"
            "accept(ints, counts)\n"
            "accept(ints, counts)  # type: ignore[arg-type]\n"
            "accept([1], {'a': 1})\n",
            'main.py:4:8: error: Argument 1 to "accept" has incompatible type "list[int]"; expected "list[float]"  [arg-type]\n'
            'main.py:4:8: note: "list" is invariant -- see https://mypy.readthedocs.io/en/stable/common_issues.html#variance\n'
            'main.py:4:8: note: Consider using "Sequence" instead, which is covariant\n'
            'main.py:4:14: error: Argument 2 to "accept" has incompatible type "dict[str, int]"; expected "dict[str, object]"  [arg-type]\n'
            'main.py:4:14: note: "dict" is invariant -- see https://mypy.readthedocs.io/en/stable/common_issues.html#variance\n'
            'main.py:4:14: note: Consider using "Mapping" instead, which is covariant in the value type\n',
        )

    def test_imported_mapping(self):
        self.check(
            "from api import read, count\n"
            "good: dict[str, int] = {'a': 1}\n"
            "wrong: dict[int, int] = {}\n"
            "bad: dict[str, str] = {}\n"
            "reveal_type(read(good))\n"
            "read(wrong)\n"
            "read({1: 'a'})\n"
            "read({'a': None}, indent='x')\n"
            "count(data=bad)\n"
            "count({'a': 's'})\n"
            "count(read({}))\n"
            "read(False)\n"
            "count(good)\n",
            'main.py:5:13: note: Revealed type is "typing.Mapping[str, Any]"\n'
            'main.py:6:6: error: Argument 1 to "read" has incompatible type "dict[int, int]"; expected "Mapping[str, Any]"  [arg-type]\n'
            'main.py:7:7: error: Dict entry 0 has incompatible type "int": "str"; expected "str": "Any"  [dict-item]\n'
            'main.py:8:26: error: Argument "indent" to "read" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:9:12: error: Argument "data" to "count" has incompatible type "dict[str, str]"; expected "Mapping[str, float]"  [arg-type]\n'
            'main.py:10:8: error: Dict entry 0 has incompatible type "str": "str"; expected "str": "float"  [dict-item]\n'
            'main.py:12:6: error: Argument 1 to "read" has incompatible type "bool"; expected "Mapping[str, Any]"  [arg-type]\n',
            dependency=(
                "from __future__ import annotations\n"
                "from collections.abc import Mapping\n"
                "TYPE_CHECKING = False\n"
                "if TYPE_CHECKING:\n"
                "    from typing import Any\n"
                "def read(obj: Mapping[str, Any], /, *, indent: int = 4) -> Mapping[str, Any]:\n"
                "    return obj\n"
                "def count(data: Mapping[str, float]) -> int:\n"
                "    return len(data)\n"
            ),
        )

    def test_mapping_variance_and_body(self):
        self.check(
            "from typing import Any, Mapping\n"
            "def wide(data: Mapping[str, object]) -> None: pass\n"
            "def check(data: Mapping[str, int]) -> dict[str, int]:\n"
            "    wide(data)\n"
            "    return data\n"
            "keys: dict[bool, int] = {}\n"
            "def use(data: Mapping[int, int]) -> None: pass\n"
            "use(keys)\n"
            "dynamic: dict[str, Any] = {'x': None}\n"
            "check(dynamic)\n"
            "wide({})\n",
            'main.py:5:12: error: Incompatible return value type (got "Mapping[str, int]", expected "dict[str, int]")  [return-value]\n'
            'main.py:8:5: error: Argument 1 to "use" has incompatible type "dict[bool, int]"; expected "Mapping[int, int]"  [arg-type]\n',
        )

    def test_contextual_nominal_and_buffer_values(self):
        api = """from typing import Mapping, Any
class Token: pass
def send(data: Mapping[str, Any]) -> None: pass
"""
        source = """from api import Token, send
def run(t: Token) -> None:
    send({"token": t, "data": bytearray()})
    send({1: t})
    send({2: bytearray()})
"""
        self.check(source,
                   'main.py:4:11: error: Dict entry 0 has incompatible type "int": "Token"; expected "str": "Any"  [dict-item]\n'
                   'main.py:5:11: error: Dict entry 0 has incompatible type "int": "bytearray"; expected "str": "Any"  [dict-item]\n',
                   api)
        for tail in ('send({"x": bytearray(1)})', 'send({"x": unknown()})',
                     'bytearray = 1\n    send({"x": bytearray()})'):
            self.check(source + "    " + tail + "\n", None, api)

    def test_sequence_union_preserves_narrowing_and_list_types(self):
        self.check("""def strict(xs: list[str]) -> None: pass
def either(xs: tuple | list) -> None: pass
def use(x: str | int | None, xs: list[int], ys: list | tuple) -> None:
    if isinstance(x, (int, str)):
        if isinstance(x, str):
            return
        reveal_type(x)
        either(xs)
        strict(xs)
        strict(ys)
    reveal_type(x)
""", """main.py:7:21: note: Revealed type is "int"
main.py:9:16: error: Argument 1 to "strict" has incompatible type "list[int]"; expected "list[str]"  [arg-type]
main.py:10:16: error: Argument 1 to "strict" has incompatible type "list[Any] | tuple[Any, ...]"; expected "list[str]"  [arg-type]
main.py:11:17: note: Revealed type is "int | None"
""")

    def test_sequence_union_clean(self):
        self.check('''def render(obj: list | tuple) -> str:
    if not obj:
        return "[]"
    return ", ".join(obj)
def wrap(obj: tuple | list) -> str:
    return f"{obj[0]}: {render(obj)}"
wrap(("a", "b"))
wrap(["a"])
''')

    def test_sequence_union_calls_and_body(self):
        api = """def echo(xs: tuple | list) -> list | tuple:
    return xs
def strict(xs: list[int]) -> None: pass
"""
        self.check('''from api import echo, strict
def render(obj: tuple | list, level: int) -> str:
    reveal_type(obj)
    if not obj:
        return "[]"
    reveal_type(obj[0])
    for item in obj:
        reveal_type(item)
    reveal_type(len(obj))
    return ", ".join(str(x) for x in obj)
def use(nums: list[int], pairs: list[tuple[str, int]]) -> None:
    for pair in pairs:
        echo(pair)
    echo(())
    echo((1,))
    echo(xs=("a", 1))
    echo([])
    echo([1, "a"])
    echo(nums)
    reveal_type(nums)
    mixed: tuple | list = echo(nums)
    render(mixed, 1)
    reveal_type(echo(mixed))
    strict(echo(nums))
    echo((1))
    render(obj="bad", level="x")
    mixed = (1, "two")
    reveal_type(mixed)
def broken() -> tuple | list:
    return 1
''', '''main.py:3:17: note: Revealed type is "tuple[Any, ...] | list[Any]"
main.py:6:17: note: Revealed type is "Any"
main.py:8:21: note: Revealed type is "Any"
main.py:9:17: note: Revealed type is "int"
main.py:20:17: note: Revealed type is "list[int]"
main.py:23:17: note: Revealed type is "list[Any] | tuple[Any, ...]"
main.py:24:12: error: Argument 1 to "strict" has incompatible type "list[Any] | tuple[Any, ...]"; expected "list[int]"  [arg-type]
main.py:25:11: error: Argument 1 to "echo" has incompatible type "int"; expected "tuple[Any, ...] | list[Any]"  [arg-type]
main.py:26:16: error: Argument "obj" to "render" has incompatible type "str"; expected "tuple[Any, ...] | list[Any]"  [arg-type]
main.py:26:29: error: Argument "level" to "render" has incompatible type "str"; expected "int"  [arg-type]
main.py:28:17: note: Revealed type is "tuple[int, str]"
main.py:30:12: error: Incompatible return value type (got "int", expected "tuple[Any, ...] | list[Any]")  [return-value]
''', dependency=api)

    def test_sequence_union_keeps_concrete_list(self):
        self.check('''def check(xs: list | tuple, nums: list[int]) -> None:
    xs = [1]
    for item in xs:
        reveal_type(item)
    nums = xs
    reveal_type(nums)
    xs = nums
    reveal_type(xs)
    nums = ["x"]
''', '''main.py:4:21: note: Revealed type is "Any"
main.py:6:17: note: Revealed type is "list[int]"
main.py:8:17: note: Revealed type is "list[int]"
main.py:9:13: error: List item 0 has incompatible type "str"; expected "int"  [list-item]
''')

    def test_sequence_union_atomic_fallback(self):
        prefix = 'bad: int = "x"\n'
        error = ('main.py:1:12: error: Incompatible types in assignment '
                 '(expression has type "str", variable has type "int")  [assignment]\n')
        for source, extra in (
            ("class tuple: pass\ndef f(x: tuple | list) -> None: pass", ""),
            ("def f(x: tuple | list | None) -> None: pass", ""),
            ("def f(x: tuple | list) -> None: pass\nf((int(1),))", ""),
            ("def f(x: tuple | list) -> None: pass\nf([missing])",
             'main.py:3:4: error: Name "missing" is not defined  [name-defined]\n'),
            ("def f(x: list | tuple) -> None:\n    x.append(1)",
             'main.py:3:5: error: Item "tuple[Any, ...]" of "list[Any] | tuple[Any, ...]" '
             'has no attribute "append"  [union-attr]\n'),
        ):
            with self.subTest(source=source):
                self.check(prefix + source + "\n", None, rejected_oracle=error + extra)

    def test_bare_dict_callers(self):
        api = """from typing import Mapping, Any
def echo(data: dict) -> dict:
    return data
def consume(data: Mapping[str, Any]) -> None: pass
def strict(data: dict[str, int]) -> None: pass
"""
        self.check("""from api import echo, consume, strict
def check():
    data: dict = {"rows": [{"a": [1, 2]}, {}], 0: None}
    consume(data)
    strict(data)
    data = {"nested": data, "empty": []}
    assert echo(data) == data
    nums: dict[str, int] = {}
    echo(nums)
    loose: list[dict] = [data, {}]
    typed: list[dict[str, int]] = loose
    copied: dict = {data[1]: data[2]}
""", dependency=api, flags=("--check-untyped-defs",))
        self.check("""from api import echo, consume, strict
def check(data: dict, nums: dict[str, int]) -> None:
    reveal_type(data)
    reveal_type(data[0])
    for key in data:
        reveal_type(key)
    for k, v in echo(data).items():
        reveal_type(k)
        reveal_type(v)
        copied: dict = {k: v}
    nums = data
    reveal_type(nums)
    number: int = 1
    number = data['count']
    reveal_type(number)
    number = 'bad'
    data = 2
    echo(False)
    consume({1: 0})
    strict({'n': 'bad'})
    assert echo(42) == data
    bad: str = echo({})
def invalid() -> dict:
    return 1
""", '''main.py:3:17: note: Revealed type is "dict[Any, Any]"
main.py:4:17: note: Revealed type is "Any"
main.py:6:21: note: Revealed type is "Any"
main.py:8:21: note: Revealed type is "Any"
main.py:9:21: note: Revealed type is "Any"
main.py:12:17: note: Revealed type is "dict[str, int]"
main.py:15:17: note: Revealed type is "int"
main.py:16:14: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:17:12: error: Incompatible types in assignment (expression has type "int", variable has type "dict[Any, Any]")  [assignment]
main.py:18:10: error: Argument 1 to "echo" has incompatible type "bool"; expected "dict[Any, Any]"  [arg-type]
main.py:19:14: error: Dict entry 0 has incompatible type "int": "int"; expected "str": "Any"  [dict-item]
main.py:20:13: error: Dict entry 0 has incompatible type "str": "str"; expected "str": "int"  [dict-item]
main.py:21:17: error: Argument 1 to "echo" has incompatible type "int"; expected "dict[Any, Any]"  [arg-type]
main.py:22:16: error: Incompatible types in assignment (expression has type "dict[Any, Any]", variable has type "str")  [assignment]
main.py:24:12: error: Incompatible return value type (got "int", expected "dict[Any, Any]")  [return-value]
''', api)

    def test_dynamic_dict_items_keep_other_checks(self):
        self.check("""def f(data: dict) -> None:
    x: dict[str, int] = {'k': data[0]}
    y: dict[str, int] = {data[0]: 'bad'}
    z: dict[str, int] = {0: data['k']}
    v: list[int] = [data['key']]
""", """main.py:3:26: error: Dict entry 0 has incompatible type "Any": "str"; expected "str": "int"  [dict-item]
main.py:4:26: error: Dict entry 0 has incompatible type "int": "Any"; expected "str": "int"  [dict-item]
""")

    def test_bare_dict_fallback_is_atomic(self):
        for tail in (
            "dict = 1\nx: dict = {}",
            "x: dict = {}\ndict = 1",
            "class dict: pass\nx: dict = {}",
            "def dict() -> int: return 1\ndef f(x: dict) -> None: pass",
            "import typing as dict\nx: dict = {}",
            "def f(dict: int) -> None:\n    x: dict = {}",
            "def f() -> None:\n    x: dict = {}\n    dict = 1",
            "class Box:\n    dict: int\n    data: dict",
            "d: dict = {}\nx: Any = 1",
            "d: dict = {}\nx: dict[str, Any] = {}",
            "d: dict = {'nested': [{'key': unknown()}]}",
            "d: dict = {}\nx = d[unknown()]",
            "d: dict = {}\nd[1] = 2",
            "d: dict = {}\nd.update({})",
        ):
            with self.subTest(tail=tail):
                self.check("bad: int = 'oops'\nreveal_type(bad)\n" + tail, None)

    def test_unannotated_dictionary_callers(self):
        self.check(
            "from api import write, numbers\n"
            "def test_write(tmp_path):\n"
            "    data = {'testing': 'test\\ntest'}\n"
            "    reveal_type(data)\n"
            "    write(data)\n"
            "    numbers(data)\n"
            "    mixed = {'a': 1, 'b': 2.5, 'c': True}\n"
            "    numbers(mixed)\n"
            "    wrong = {1: 's'}\n"
            "    write(wrong)\n"
            "    write({1: [{'name': 'v'}]})\n"
            "    write({'table': {'empty': {}, 'rows': [1, [], data]}})\n"
            "    reveal_type({'x': [1, 's'], 'y': [2, 't']})\n"
            "    reveal_type({'a': True, 'b': 2})\n",
            'main.py:4:17: note: Revealed type is "dict[str, str]"\n'
            'main.py:6:13: error: Argument 1 to "numbers" has incompatible type "dict[str, str]"; expected "Mapping[str, float]"  [arg-type]\n'
            'main.py:10:11: error: Argument 1 to "write" has incompatible type "dict[int, str]"; expected "Mapping[str, Any]"  [arg-type]\n'
            'main.py:11:12: error: Dict entry 0 has incompatible type "int": "list[Any]"; expected "str": "Any"  [dict-item]\n'
            'main.py:13:17: note: Revealed type is "dict[str, list[object]]"\n'
            'main.py:14:17: note: Revealed type is "dict[str, int]"\n',
            "from typing import Mapping, Any\n"
            "def write(obj: Mapping[str, Any], /) -> None: pass\n"
            "def numbers(obj: Mapping[str, float]) -> None: pass\n",
            flags=("--check-untyped-defs",),
        )

    def test_nested_context_and_invariance(self):
        self.check(
            "from api import read, rows\n"
            "data = {'x': {'a': 1}}\n"
            "read(data)\n"
            "read({'x': {}, 'y': {'a': 1}})\n"
            "read({'x': {1: 'bad'}})\n"
            "rows(data={'x': [1, 's']})\n"
            "items = {'x': [1]}\n"
            "rows(items)\n"
            "reveal_type(read({'x': {'k': 2}}))\n",
            'main.py:5:13: error: Dict entry 0 has incompatible type "int": "str"; expected "str": "float"  [dict-item]\n'
            'main.py:6:21: error: List item 1 has incompatible type "str"; expected "float"  [list-item]\n'
            'main.py:8:6: error: Argument 1 to "rows" has incompatible type "dict[str, list[int]]"; expected "Mapping[str, list[float]]"  [arg-type]\n'
            'main.py:9:13: note: Revealed type is "typing.Mapping[str, typing.Mapping[str, float]]"\n',
            "from collections.abc import Mapping\n"
            "def read(data: Mapping[str, Mapping[str, float]]) -> Mapping[str, Mapping[str, float]]:\n"
            "    return data\n"
            "def rows(data: Mapping[str, list[float]]) -> None: pass\n",
        )

    def test_context_through_lists_of_records(self):
        self.check(
            "from typing import Any, Mapping\n"
            "def records(x: Mapping[str, list[dict[str, int]]]) -> None: pass\n"
            "def loose(x: Mapping[str, list[dict[str, Any]]]) -> None: pass\n"
            "records({'rows': [{}, {'n': True}]})\n"
            "records({'rows': [{'n': 'bad'}]})\n"
            "data = {'rows': [{'n': 1}]}\n"
            "loose(data)\n"
            "records(data)\n",
            'main.py:5:20: error: Dict entry 0 has incompatible type "str": "str"; expected "str": "int"  [dict-item]\n',
        )

    def test_nested_failure_discards_output(self):
        for value in ("{'a': {}}", "{'a': []}", "{'a': [1, None]}",
                      "{'a': [*items]}", "{'x': {**data}}", "{'x': [unknown()]}",
                      "{'x': [x for x in xs]}", "{[1]: 2}",
                      "{'x': " + "[" * 70 + "1" + "]" * 70 + "}"):
            with self.subTest(value=value):
                self.check("bad: int = 'x'\nreveal_type(bad)\ndata = " + value, None)
        self.check(
            "from typing import Mapping, Any\n"
            "def write(data: Mapping[str, Any]) -> None: pass\n"
            "write({1: 2, 'x': [{'k': unknown()}]})", None,
        )

    def test_instance_truth_chain(self):
        self.check("""from typing import Any, Mapping
Kinds = (tuple, list)
def tables(items: object) -> bool:
    reveal_type(bool(isinstance(items, Kinds) and items and all(isinstance(v, Mapping) for v in items)))
    reveal_type(items)
    return bool(isinstance(items, (list, tuple)) and items)
def positive(n: int) -> bool: return True
def f(x: str | int) -> None:
    reveal_type(bool(isinstance(x, int) and positive(x)))
    reveal_type(bool(isinstance(x, str) and positive(x)))
    reveal_type(x)
""", """main.py:4:17: note: Revealed type is "bool"
main.py:5:17: note: Revealed type is "object"
main.py:9:17: note: Revealed type is "bool"
main.py:10:17: note: Revealed type is "bool"
main.py:10:54: error: Argument 1 to "positive" has incompatible type "str"; expected "int"  [arg-type]
main.py:11:17: note: Revealed type is "str | int"
""")
        self.check("""from collections.abc import Mapping
from typing import Any
groups = (list, tuple)
def valid(x: Any) -> bool:
    return bool(
        isinstance(x, groups)
        and x
        and all(isinstance(element, Mapping) for element in x)
    )
""")

    def test_instance_truth_refuses_atomically(self):
        prefix = """from typing import Any
def test(x: Any) -> None:
    bad: int = 'x'
"""
        self.check(prefix + "    reveal_type(isinstance(x, (list, tuple)) and x)\n", None,
                   rejected_oracle="""main.py:3:16: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:4:17: note: Revealed type is "Literal[False] | list[Any] | tuple[Any, ...]"
""")
        for tail in ("isinstance(x, list) or x", "isinstance(x, list) and x and unknown()",
                     "isinstance(x, list) and x and all(unknown(v) for v in x)",
                     "isinstance(x, (list, missing)) and x", "isinstance(x, list), x"):
            with self.subTest(tail=tail):
                self.check(prefix + f"    reveal_type(bad)\n    bool({tail})\n", None)
        for shadow in ("bool", "isinstance", "list", "all"):
            with self.subTest(shadow=shadow):
                self.check(prefix + f"    {shadow} = 0\n"
                           "    bool(isinstance(x, list) and x and all(v for v in x))\n", None)

    def test_bare_mapping_iteration_and_predicates(self):
        self.check("""from collections.abc import Mapping
def need(n: int) -> None: pass
def visit(data: Mapping, obj: object) -> Mapping:
    for key in data:
        need(key)
        need(data[key])
    for k, v in data.items():
        need(k)
        need(v)
        if isinstance(v, Mapping):
            for a, b in v.items():
                need(b)
    if isinstance(obj, Mapping):
        for item in obj:
            need(obj[item])
    return data
visit({'a': 3}, 1)
""")
        self.check("""from typing import Mapping, Any
def tables(obj: Any) -> bool:
    return all(isinstance(v, Mapping) for v in obj)
def is_table(obj: object) -> bool:
    return isinstance(obj, Mapping)
""")

    def test_bare_mapping_import_and_late_refusal(self):
        api = """from typing import Mapping
def load() -> Mapping:
    return {'a': 1}
"""
        source = """from api import load
def use() -> None:
    for k, v in load().items():
        reveal_type(k)
        reveal_type(v)
    for key in load():
        reveal_type(key)
    load(1)
"""
        expected = """main.py:4:21: note: Revealed type is "Any"
main.py:5:21: note: Revealed type is "Any"
main.py:7:21: note: Revealed type is "Any"
main.py:8:5: error: Too many arguments for "load"  [call-arg]
"""
        self.check(source, expected, api)
        self.check(source + "    int(1)\n", None, api, rejected_oracle=expected)

    def test_bare_mapping_is_read_only(self):
        self.check("""from collections.abc import Mapping
def emit(row: Mapping) -> None:
    for key, value in row.items():
        reveal_type(key)
        reveal_type(value)
        if isinstance(value, Mapping):
            value[key] = row[key]
    row.clear()
    row.update({'a': 1})
emit(42)
""", """main.py:4:21: note: Revealed type is "Any"
main.py:5:21: note: Revealed type is "Any"
main.py:7:13: error: Unsupported target for indexed assignment ("Mapping[Any, Any]")  [index]
main.py:8:5: error: "Mapping[Any, Any]" has no attribute "clear"  [attr-defined]
main.py:9:5: error: "Mapping[Any, Any]" has no attribute "update"  [attr-defined]
main.py:10:6: error: Argument 1 to "emit" has incompatible type "int"; expected "Mapping[Any, Any]"  [arg-type]
""")

    def test_mapping_guard_keeps_known_types(self):
        self.check("""from typing import Mapping
def need(n: int) -> None: pass
def visit(data: Mapping[str, int], obj: object) -> None:
    if isinstance(data, Mapping):
        for k, v in data.items():
            need(k)
            wrong: str = v
        reveal_type(data)
        data[1] = 'bad'
        reveal_type(data[1])
    if isinstance(obj, Mapping):
        reveal_type(obj)
        obj.clear()
        for key in obj:
            need('bad')
    reveal_type(obj)
""", """main.py:6:18: error: Argument 1 to "need" has incompatible type "str"; expected "int"  [arg-type]
main.py:7:26: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:8:21: note: Revealed type is "typing.Mapping[str, int]"
main.py:9:9: error: Unsupported target for indexed assignment ("Mapping[str, int]")  [index]
main.py:10:21: note: Revealed type is "int"
main.py:10:26: error: Invalid index type "int" for "Mapping[str, int]"; expected type "str"  [index]
main.py:12:21: note: Revealed type is "typing.Mapping[Any, Any]"
main.py:13:9: error: "Mapping[Any, Any]" has no attribute "clear"  [attr-defined]
main.py:15:18: error: Argument 1 to "need" has incompatible type "str"; expected "int"  [arg-type]
main.py:16:17: note: Revealed type is "object"
""")

    def test_mapping_gradual_reassignment(self):
        self.check("""from typing import Mapping
def f(data: Mapping[str, int], raw: Mapping, mutable: dict[str, int]) -> int:
    data = raw
    if isinstance(mutable, Mapping):
        reveal_type(mutable)
    reveal_type(data)
    return data['x']
def nested(x: Mapping[str, Mapping[str, int]], y: Mapping[str, Mapping]) -> None:
    x = y
    reveal_type(x)
""", """main.py:5:21: note: Revealed type is "dict[str, int]"
main.py:6:17: note: Revealed type is "typing.Mapping[str, int]"
main.py:10:17: note: Revealed type is "typing.Mapping[str, typing.Mapping[str, int]]"
""")

    def test_unsupported_mapping(self):
        prefix = "from collections.abc import Mapping\n"
        for source in (
            "def f(x: Mapping[str, int]) -> None: pass",
            prefix + "def f(x: Mapping[str, Any]) -> None: pass",
            prefix + "def f(x: Mapping[str, Unknown]) -> None: pass",
            prefix + "def f(x: Mapping[str, list[Unknown]]) -> None: pass",
            prefix + "def f(x: Mapping[str]) -> None: pass",
            "def f(x: Mapping) -> None: pass",
            prefix + "def f(x: Mapping, y: Any) -> None: pass",
            prefix + "def f(x: Mapping) -> None:\n    x.clear()\n    x.update(unknown())",
            prefix + "def f(x: Mapping) -> None:\n    x['key'] = unknown()",
            prefix + "def f(x: object) -> None:\n    if isinstance(x, Mapping[str, int]):\n        pass",
            prefix + "def f(x: object, Mapping: int) -> None:\n    if isinstance(x, Mapping):\n        pass",
            prefix + "def f(x: Mapping[str, int]) -> None: pass\nf({'a': unknown()})",
            prefix + "Mapping = 1",
        ):
            with self.subTest(source=source):
                self.check("bad: int = 's'\n" + source, None)

    def test_unsupported_discards_pending_errors(self):
        for tail in (
            "x = [1]", "x = {}\nx.update(**other)", "x: dict[int] = {}", "x: list[str, int] = []",
            "x: list[list[int]] = [[]]", "x: list[Missing] = []",
            "x: list[int] = [*xs]", "x: dict[str, int] = {**other}",
            "x: list[int] = [i for i in xs if i]", "x: list[int] = [1, bad()]",
            "x: list[int] = [1, {}]", "x: list[int] = {}",
            "def f(x: list[list[int]]) -> None: pass",
            "def f(x: list[int] = []) -> None: pass",
            "def f() -> dict[str, Missing]:\n    return {}",
            "list = 1\ndef f(xs: list[int]) -> None: pass",
            "def f() -> list[int]:\n    return [*xs]",
            "def f(x: list[int]) -> None: pass\nf([1, 'bad', *xs])",
            "def f(x: list[int]) -> None: pass\nf(other=[])",
            "def f(x: list[int]) -> None: pass\nf({})",
            "class list: pass\nx: list[int] = []",
            "dict = 1\nx: dict[str, int] = {}", "def f(int: str) -> None:\n    x: list[int] = []",
            "x: list[int] = [1, 'bad', *xs]  # type: ignore",
        ):
            with self.subTest(tail=tail):
                self.check("xs: list[str] = [1]\n" + tail, None)


if __name__ == "__main__":
    unittest.main()
