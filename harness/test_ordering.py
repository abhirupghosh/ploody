"""Scalar ordering and bounded suites; VERIFY_MYPY=1 compares with mypy 1.20.2."""

import os
import subprocess
import tempfile
import unittest
from itertools import product
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT


HEADER = """def take(n: int) -> None: pass
def run(n: int, s: str) -> None:
"""
ARG = 'error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]\n'


class Ordering(unittest.TestCase):
    def check(self, source, expected="", *, reference=None):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "main.py").write_text(source)
            Path(tmp, "empty.ini").write_text("[mypy]\n")

            def run(*args):
                p = subprocess.run([*args, "main.py"], cwd=tmp, env=ENV,
                                   text=True, capture_output=True, timeout=15)
                return p.returncode, p.stdout, p.stderr

            result = run(ROOT.parent / "check", "--cli")
            if expected is None:
                self.assertEqual(result, (3, "", "UNSUPPORTED\n"))
            else:
                status = int(": error:" in expected)
                self.assertEqual(result, (status, expected, "SUPPORTED\n"))
                reference = expected
            if reference is not None and os.getenv("VERIFY_MYPY") == "1":
                self.assertEqual(run(MYPY, *FLAGS), (int(": error:" in reference), reference, ""))

    def test_constructor_field_flow(self):
        for annotation in ("object", "object = 0", "int | str", "ClassVar[object]"):
            with self.subTest(annotation=annotation):
                src = (f"from typing import ClassVar\nclass A:\n    x: {annotation}\n"
                       "    def __init__(self, peer: A) -> None:\n        self.x = 1\n")
                error = ('main.py:5:9: error: Cannot assign to class variable "x" via instance  [misc]\n'
                         if annotation.startswith("ClassVar") else "")
                self.check(src, error)
                peer = "int | str" if annotation == "int | str" else "object"
                self.check(src + "        reveal_type(peer.x)\n",
                           error + f'main.py:6:21: note: Revealed type is "{peer}"\n')
                self.check(src + "        n: int = peer.x\n",
                           error + 'main.py:6:18: error: Incompatible types in assignment '
                           f'(expression has type "{peer}", variable has type "int")  [assignment]\n')
                self.check(src + "        return self.x\n",
                           error + "main.py:6:9: error: No return value expected  [return-value]\n")
                if error:
                    self.check(src + "        reveal_type(A.x)\n",
                               error + 'main.py:6:21: note: Revealed type is "object"\n')
                self.check(src + "        peer = A(self)\n        return self.x\n",
                           error + "main.py:7:9: error: No return value expected  [return-value]\n")
                rebound = src + "        self = self\n        reveal_type(self.x)\n"
                declared = error + f'main.py:7:21: note: Revealed type is "{peer}"\n'
                if error:
                    self.check(rebound, declared)
                else:
                    self.check(rebound, None, reference=declared)
                self.check(src + "        reveal_type(peer.x)\n        reveal_type(self.x)\n",
                           error + f'main.py:6:21: note: Revealed type is "{peer}"\n'
                           'main.py:7:21: note: Revealed type is "int"\n')
                self.check(src + "        self.x = self.x\n        reveal_type(self.x)\n",
                           error + error.replace(":5:", ":6:") +
                           'main.py:7:21: note: Revealed type is "int"\n')
                self.check(src + '        print(f"{self.x}")\n', error)
                self.check(src + '        print(f"{self.x[0]}")\n', None)
                self.check(src + "        other = self\n        reveal_type(other.x)\n",
                           error + f'main.py:7:21: note: Revealed type is "{peer}"\n')
                self.check(src + "        reveal_type(self.x)\n        reveal_type(peer.x)\n",
                           error + 'main.py:6:21: note: Revealed type is "int"\n'
                           f'main.py:7:21: note: Revealed type is "{peer}"\n')

    def test_scalar_field_union(self):
        src = ("class A:\n    x: int | bool\n    def __init__(me, peer: A) -> None:\n"
               "        me.x = True\n        reveal_type(me.x)\n        reveal_type(peer.x)\n")
        self.check(src, 'main.py:5:21: note: Revealed type is "bool"\n'
                   'main.py:6:21: note: Revealed type is "int"\n')

    def test_restricted_field_flow(self):
        for decl in ("ClassVar[int]", "Final[int]", "Final[int] = 1"):
            prefix = f"from typing import ClassVar, Final\nclass A:\n    x: {decl}\n"
            missing = "main.py:3:5: error: Final name must be initialized with a value  [misc]\n" if decl == "Final[int]" else ""
            reason = ('Cannot assign to class variable "x" via instance' if decl.startswith("ClassVar")
                      else 'Cannot assign to final attribute "x"')
            start = prefix + "class B(A): pass\nb = B()\nb.x = True\n"
            errors = missing + "".join(f"main.py:{row}:1: error: {reason}  [misc]\n" for row in (6, 7))
            for value in ("1", '"bad"'):
                mismatch = ('main.py:7:7: error: Incompatible types in assignment '
                            '(expression has type "str", variable has type "int")  [assignment]\n'
                            if value != "1" else "")
                self.check(start + f"b.x = {value}\nreveal_type(b.x)\n",
                           errors + mismatch + 'main.py:8:13: note: Revealed type is "int"\n')
            self.check(start + "b.x = True\nreveal_type(b.x)\n",
                       errors + 'main.py:8:13: note: Revealed type is "bool"\n')
            self.check(start + "b.x = b.x\nreveal_type(b.x)\n",
                       errors + 'main.py:8:13: note: Revealed type is "bool"\n')
            self.check(start + "b = b\nreveal_type(b.x)\n",
                       missing + f"main.py:6:1: error: {reason}  [misc]\n"
                       'main.py:8:13: note: Revealed type is "int"\n')
            if not missing:
                init = prefix + "    def __init__(me) -> None:\n        me.x = True\n"
                self.check(init + "        n: int = me.x\n", f"main.py:5:9: error: {reason}  [misc]\n")
                self.check(init + "        n: str = me.x\n", f"main.py:5:9: error: {reason}  [misc]\n"
                           'main.py:6:18: error: Incompatible types in assignment '
                           '(expression has type "bool", variable has type "str")  [assignment]\n')
            self.check(start + "b = B()\nreveal_type(b.x)\n",
                       missing + f"main.py:6:1: error: {reason}  [misc]\n"
                       'main.py:8:13: note: Revealed type is "int"\n')
            method = ("from typing import ClassVar, Final\nclass A:\n    def reset(me) -> None:\n"
                      f"        me.x = 1\n        reveal_type(me.x)\n    x: {decl}\n")
            self.check(method, f"main.py:4:9: error: {reason}  [misc]\n"
                       'main.py:5:21: note: Revealed type is "int"\n' + missing.replace(":3:", ":6:"))
            self.check(method.replace("me.x = 1", "me.x = True"), None)

    def test_field_ownership(self):
        head = "class A:\n    x = 1  # type: int\nclass B(A):\n"
        self.check(head + "    x: str\n", 'main.py:4:5: error: Incompatible types in assignment '
                   '(expression has type "str", base class "A" defined the type as "int")  [assignment]\n')
        self.check(head + "    def reset(self) -> None:\n        self.x = 3\nb = B()\nb.x = 4\n")
        self.check(head + "    pass\nb = B()\nb.y\nB.z\n",
                   'main.py:6:1: error: "B" has no attribute "y"  [attr-defined]\n'
                   'main.py:7:1: error: "type[B]" has no attribute "z"  [attr-defined]\n')
        self.check("class A:\n    def f(self) -> None:\n        self.x = 1\n        self.x: int = 1\n",
                   'main.py:4:9: error: Attribute "x" already defined on line 3  [no-redef]\n')
        self.check("class A:\n    x: object\na = A()\na.x = 1\nreveal_type(a.x)\n",
                   None, reference='main.py:5:13: note: Revealed type is "int"\n')
        self.check(head + "    def f(self) -> None:\n        self.x = True\n        reveal_type(self.x)\n",
                   None, reference='main.py:6:21: note: Revealed type is "bool"\n')
        self.check("class Slot:\n    def __get__(self, obj: object, owner: object) -> int: return 1\n"
                   "class A:\n    x = Slot()\nclass B(A):\n    x = 2\n", None)
        self.check("class D: pass\nclass A:\n    def f(self, D: int) -> None:\n        self.x: D = 1\n", None)
        self.check("class A:\n    mro = 1\nreveal_type(A.mro)\n", None,
                   reference='main.py:3:13: note: Revealed type is "def () -> list[type]"\n')

    def test_final_field_initializers(self):
        header = """from typing import Final
class Parent:
    token: Final[str]
"""
        init = """    def __init__(self, value: str) -> None:
        self.token = value
"""
        self.check(header + init)
        self.check(header + """    def update(self) -> None:
        self.token = 'bad'
""" + init + """        self.token = 'again'
class Child(Parent):
    token = 'new'
    def __init__(self) -> None:
        self.token = 'child'
class Leaf(Child): pass
leaf: Leaf
leaf.token = 'later'
""", """main.py:5:9: error: Cannot assign to final attribute "token"  [misc]
main.py:8:9: error: Cannot assign to final attribute "token"  [misc]
main.py:10:5: error: Cannot assign to final name "token"  [misc]
main.py:12:9: error: Cannot assign to final attribute "token"  [misc]
main.py:15:1: error: Cannot assign to final attribute "token"  [misc]
""")
        self.check(header + """    initial: Final[int] = 1
    def __init__(self) -> None:
        self.initial = 2
        self.token = 3
""", """main.py:6:9: error: Cannot assign to final attribute "initial"  [misc]
main.py:7:22: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
""")
        self.check(header + """class Child(Parent):
    def __init__(self) -> None:
        self.token = 'child'
""", """main.py:3:5: error: Final name must be initialized with a value  [misc]
main.py:6:9: error: Cannot assign to final attribute "token"  [misc]
""")

    def test_final_field_slot_writes(self):
        missing = 'error: Trying to assign name "code" that is not in "__slots__" of type "main.Record"  [misc]\n'
        final = 'main.py:7:1: error: Cannot assign to final attribute "code"  [misc]\n'
        for slots in ("()", "('other',)", "('code',)", "('__dict__',)"):
            with self.subTest(slots=slots):
                src = f"""from typing import Final
class Record:
    __slots__ = {slots}
    def __init__(self) -> None:
        self.code: Final[int] = 1
record: Record
record.code = """
                expected = final
                if slots in ("()", "('other',)"):
                    expected = "main.py:5:9: " + missing + final + "main.py:7:1: " + missing
                self.check(src + "2\n", expected)
                self.check(src + "'bad'\n", expected +
                           'main.py:7:15: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n')

    def test_final_field_refusals(self):
        head = "from typing import Final\nclass Record:\n"
        self.check(head + """    tag: Final[int]
    def __init__(self, flag: bool) -> None:
        if flag:
            self.tag = 1
""", None, reference="")
        self.check(head + """    def __init__(self) -> None:
        self.tag: Final[int] = 1
    tag = 2
""", None, reference="""main.py:4:9: error: Cannot redefine an existing name as final  [misc]
main.py:4:9: error: Attribute "tag" already defined on line 5  [no-redef]
""")
        self.check(head + """    tag: Final[int]
    def reset(self) -> None:
        self.tag = 2
int(1)
""", None, reference="""main.py:3:5: error: Final name must be initialized with a value  [misc]
main.py:5:9: error: Cannot assign to final attribute "tag"  [misc]
""")

    def test_string_equality_guards(self):
        header = """def take(n: int) -> None: pass
def f(outer: bool, flag: bool, s: str, other: str) -> None:
    if outer:
"""
        for guard in ('flag and s == "\\n"', 'not (s == other) or flag', '"abc" == s'):
            with self.subTest(guard=guard):
                self.check(header + f"        if {guard}:\n            pass\n")
        self.check(header + """        if flag and s == other:
            reveal_type(flag)
            reveal_type(s)
            take(s)
        else:
            reveal_type(flag)
""", """main.py:5:25: note: Revealed type is "Literal[True]"
main.py:6:25: note: Revealed type is "str"
main.py:7:18: """ + ARG + 'main.py:9:25: note: Revealed type is "bool"\n')
        for guard in ("s == other == s", "s == flag", "flag == outer"):
            with self.subTest(guard=guard):
                self.check(header + f"""        take(s)
        if flag and {guard}:
            pass
""", None, reference="main.py:4:14: " + ARG)

    def test_scalar_addition(self):
        self.check("""def f(s: str, n: int) -> None:
    s += 'x'
    n += n + 1
    reveal_type(s)
    reveal_type(n)
""", """main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "int"
""")
        self.check("""def count(s: str) -> int: return 0
def f(s: str, i: int, flag: bool) -> None:
    s += count(i)
    if flag:
        i += s
    else:
        s += (i)
    reveal_type(s)
    reveal_type(i)
""", """main.py:3:10: error: Unsupported operand types for + ("str" and "int")  [operator]
main.py:3:16: error: Argument 1 to "count" has incompatible type "int"; expected "str"  [arg-type]
main.py:5:14: error: Unsupported operand types for + ("int" and "str")  [operator]
main.py:7:15: error: Unsupported operand types for + ("str" and "int")  [operator]
main.py:8:17: note: Revealed type is "str"
main.py:9:17: note: Revealed type is "int"
""")

    def test_scalar_addition_in_loop(self):
        self.check("""def render(s: str, flag: bool, mapping: dict[str, str]) -> str:
    result = ""
    pos = 0
    start = 0
    while True:
        try:
            char = s[pos]
        except IndexError:
            result += s[start:pos]
            if flag:
                return result + '!'
            return result
        if char in mapping:
            result += s[start:pos]
            if flag:
                result += 'x'
            else:
                result += mapping[char]
            start = pos + 1
        pos += 1
""")

    def test_scalar_addition_refusals(self):
        prefix = "from typing import Final\n" + HEADER + "    take(s)\n"
        for statement in (
            "missing += 1", "s += 1.0", "n += int(1)", "s -= s",
            "s[0] += s", "n += 1, 2", "s += s  # type: str",
            "x: Final[int] = 1\n    x += n",
            "x: int | None = n\n    if x is not None:\n        x += 1",
            "if n < 1:\n        s += int(1)",
        ):
            with self.subTest(statement=statement):
                self.check(prefix + "    " + statement + "\n", None)

    def test_alternate_locals(self):
        self.check("""def render(items: list[str], cache: dict[int, str]) -> str:
    if not items:
        text = 'empty'
        index = 0
    else:
        index = 1
        text = (
            '[' + ', '.join(items) + ']'
        )
    cache[index] = text
    return text
""")
        self.check("""def pick(flag: bool, s: str) -> int:
    if flag:
        out = s
    else:
        out = 1
    reveal_type(out)
    return out
""", """main.py:5:15: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
main.py:6:17: note: Revealed type is "str"
main.py:7:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
""")

    def test_alternate_locals_atomic(self):
        prefix = HEADER + "    take(s)\n    if n < 1:\n        value = s\n"
        self.check(HEADER + "    take(s)\n", "main.py:3:10: " + ARG)
        for tail in ("", "    take(value)\n", "    else:\n        pass\n",
                     "    else:\n        value = value\n",
                     "    else:\n        other = s\n",
                     "    else:\n        value = None\n",
                     "    else:\n        value = 1\n    int(1)\n"):
            with self.subTest(tail=tail):
                self.check(prefix + tail, None)

    def test_local_chains(self):
        self.check("""def span() -> int:
    start = end = 0
    end = 1
    return start + end
""")
        for typ in ("str", "bytes", "bool", "float"):
            with self.subTest(typ=typ):
                self.check(f"""def copy(value: {typ}) -> {typ}:
    first = second = value
    reveal_type(first)
    return second
""", f'main.py:3:17: note: Revealed type is "{typ}"\n')
        self.check("""def number(n: int) -> int:
    return n
def run(s: str) -> str:
    left = middle = right = number(s)
    reveal_type(left)
    reveal_type(middle)
    reveal_type(right)
    middle = s
    return right
""", """main.py:4:36: error: Argument 1 to "number" has incompatible type "str"; expected "int"  [arg-type]
main.py:5:17: note: Revealed type is "int"
main.py:6:17: note: Revealed type is "int"
main.py:7:17: note: Revealed type is "int"
main.py:8:14: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:9:12: error: Incompatible return value type (got "int", expected "str")  [return-value]
""")

    def test_local_chains_atomic(self):
        prefix = HEADER + "    take(s)\n"
        self.check(prefix, "main.py:3:10: " + ARG)
        for tail in ("a = b = b", "take(b)\n    a = b = n", "a = b = a = n",
                     "a = n = 1", "a = _ = n", "a = int = n", "a = take = n",
                     "a = b.attr = n", "a = b, c = n", "a = b = [n]",
                     "a = b = None", "a = b = take(n)", "a = b = n  # type: int",
                     "if n < 1:\n        a = b = n", "a = b = n\n    int(1)"):
            with self.subTest(tail=tail):
                self.check(prefix + "    " + tail + "\n", None)
        self.check("bad: str = 0\na = b = 1\n", None)

    def test_while_termination(self):
        self.check("""def spin() -> int:
    while True:
        pass
def choose(flag: bool) -> int:
    while True:
        if flag:
            return 1
        raise ValueError
def nested(n: int) -> int:
    if n < 0:
        while True:
            while True:
                break
            continue
    else:
        return n
def last() -> int:
    while True:
        continue
""")

    def test_while_missing_returns(self):
        self.check("""def maybe(flag: bool) -> int:
    while flag:
        return 1
def stop(flag: bool) -> int:
    while True:
        if flag:
            break
        continue
def outside(xs: list[int]) -> int:
    for x in xs:
        while True:
            return x
""", """main.py:1:1: error: Missing return statement  [return]
main.py:4:1: error: Missing return statement  [return]
main.py:9:1: error: Missing return statement  [return]
""")

    def test_while_checked_body_and_continuation(self):
        self.check("""def take(n: int) -> None: pass
def pred(n: int) -> bool: return True
def run(s: str) -> int:
    while pred(s):
        take(s)
        break
    while True:
        x: int = s
        if x < 0:
            return s
        break
    take(s)
    return 0
""", """main.py:4:16: error: Argument 1 to "pred" has incompatible type "str"; expected "int"  [arg-type]
main.py:5:14: """ + ARG + """main.py:8:18: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:10:20: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:12:10: """ + ARG)

    def test_while_only_reachable_exits_join(self):
        self.check("""def run(x: int | str, flag: bool) -> int:
    while flag:
        reveal_type(flag)
        return 1
    reveal_type(flag)
    while True:
        if isinstance(x, str):
            break
        reveal_type(x)
        continue
    reveal_type(x)
    return x
def normal(x: int | str) -> int:
    while isinstance(x, str):
        raise ValueError
    return x
def multiple(x: int | str, flag: bool) -> None:
    while True:
        if flag:
            break
        if isinstance(x, str):
            break
        return
    reveal_type(x)
""", """main.py:3:21: note: Revealed type is "Literal[True]"
main.py:5:17: note: Revealed type is "Literal[False]"
main.py:9:21: note: Revealed type is "int"
main.py:11:17: note: Revealed type is "str"
main.py:12:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:24:17: note: Revealed type is "int | str"
""")

    def test_while_narrowing_with_handler_exits(self):
        self.check("""def f(x: int | str) -> None:
    while isinstance(x, int):
        try:
            continue
        except ValueError:
            break
    reveal_type(x)
def g(x: int | str) -> None:
    while isinstance(x, int):
        try:
            return
        except ValueError:
            continue
    reveal_type(x)
""", """main.py:7:17: note: Revealed type is "int | str"
main.py:14:17: note: Revealed type is "str"
""")

    def test_while_handler_exits(self):
        self.check("""def zero(flag: bool) -> int:
    while flag:
        try:
            return 1
        except ValueError:
            return 2
def escape() -> int:
    while True:
        try:
            return 1
        except IndexError:
            break
def again() -> int:
    while True:
        try:
            continue
        except ValueError:
            return 1
def read(s: str) -> str:
    while True:
        try:
            x = s
        except IndexError:
            break
        return x
    return 1
""", """main.py:1:1: error: Missing return statement  [return]
main.py:7:1: error: Missing return statement  [return]
main.py:26:12: error: Incompatible return value type (got "int", expected "str")  [return-value]
""")

    def test_while_handler_continuation(self):
        self.check("""def take(n: int) -> None: pass
def run(s: str) -> int:
    while True:
        try:
            break
        except IndexError:
            take(s)
        take(s)
        continue
    return s
""", "main.py:7:18: " + ARG + "main.py:8:14: " + ARG +
            'main.py:10:12: error: Incompatible return value type (got "str", expected "int")  [return-value]\n')

    def test_handler_path_product(self):
        # Exhaust the protected path and both handler arms independently.
        # Batch by loop kind so VERIFY_MYPY needs only four oracle runs.
        for loop in ("", "while flag", "while True", "for n in xs"):
            lines = []
            expected = []
            actions = ["pass", "return 1", "raise ValueError"]
            if loop.startswith("while"):
                actions.extend(["break", "continue"])

            def reveal(indent, typ):
                lines.append(indent + "reveal_type(x)")
                expected.append(f'main.py:{len(lines)}:{len(indent)+13}: note: Revealed type is "{typ}"\n')

            for i, paths in enumerate(product(actions, repeat=3)):
                normal, yes, no = paths
                lines.append(f"def run{i}(x: int | str, flag: bool, xs: list[int]) -> int:")
                zero_trip = loop in ("while flag", "for n in xs")
                after_loop = zero_trip or "break" in paths
                if after_loop or (not loop and "pass" in paths):
                    expected.append(f"main.py:{len(lines)}:1: error: Missing return statement  [return]\n")
                indent = "    "
                if loop:
                    lines.append(f"    {loop}:")
                    indent *= 2
                lines.extend(indent + stmt for stmt in (
                    "try:", f"    {normal}", "except ValueError:",
                    "    if isinstance(x, str):", f"        {yes}",
                    "    else:", f"        {no}",
                ))
                if "pass" in paths:
                    live = "int | str" if normal == "pass" or yes == no else "str" if yes == "pass" else "int"
                    reveal(indent, live)
                if after_loop:
                    broad = zero_trip or normal == "break" or yes == no
                    reveal("    ", "int | str" if broad else "str" if yes == "break" else "int")
            with self.subTest(loop=loop):
                self.check("\n".join(lines) + "\n", "".join(expected))

    def test_handler_loop_fallthrough(self):
        self.check(HEADER + """    take(s)
    while True:
        try:
            pass
        except ValueError:
            if n < 1:
                break
            elif n < 2:
                continue
            take(s)
        take(s)
    take(s)
""", "".join(f"main.py:{row}:{col}: " + ARG for row, col in (
            (3, 10), (12, 18), (13, 14), (14, 10),
        )))

    def test_handler_nested_and_implicit_paths(self):
        self.check("""def read(s: str, flag: bool) -> str:
    while True:
        try:
            item = s
        except IndexError:
            if flag:
                return 1
            return s
        return item
def nested(x: int | str, flag: bool) -> int:
    try:
        return 1
    except ValueError:
        if flag:
            if isinstance(x, str):
                raise
            reveal_type(x)
        else:
            raise TypeError from None
    return x
def exhaustive(x: int | str) -> int:
    try:
        raise ValueError
    except ValueError:
        if isinstance(x, str):
            return x
        elif isinstance(x, int):
            return x
def partial(flag: bool) -> int:
    try:
        return 1
    except TypeError:
        if flag:
            raise
""", """main.py:7:24: error: Incompatible return value type (got "int", expected "str")  [return-value]
main.py:17:25: note: Revealed type is "int"
main.py:26:20: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:29:1: error: Missing return statement  [return]
""")

    def test_string_reads_in_conditional_handler(self):
        source = """def read(s: str, pos: int, flag: bool) -> str:
    while True:
        try:
            char = s[pos]
        except IndexError:
            if flag:
                return s[:pos]
            return s[pos:]
        return char
"""
        self.check(source)
        self.check(source.replace("s[pos:]", "s[s:]"),
                   "main.py:8:22: error: Slice index must be an integer, SupportsIndex or None  [misc]\n"
                   'main.py:8:22: error: Invalid index type "slice[str, None, None]" for "str"; '
                   'expected type "SupportsIndex | slice[SupportsIndex | None, SupportsIndex | None, '
                   'SupportsIndex | None]"  [index]\n')

    def test_handler_atomic_rejection(self):
        prefix = HEADER + """    take(s)
    try:
        item = n
    except TypeError:
        if n < 1:
            take(s)
"""
        for tail in (
            "            int(1)",
            "            return\n            pass",
            "            raise\n        else:\n            take(item)",
            "            new = n\n        else:\n            take(new)",
            "            break",
            "            try:\n                pass\n            except ValueError:\n                pass",
            "            return\n    take(item)",
        ):
            with self.subTest(tail=tail):
                self.check(prefix + tail + "\n", None)

    def test_while_atomic_rejection(self):
        prefix = HEADER + "    take(s)\n"
        for tail in (
            "while True:\n        int(1)",
            "while True:\n        break\n        take(s)",
            "while True:\n        continue\n        take(s)",
            "while True:\n        return\n    take(s)",
            "while n < 3:\n        pass\n    else:\n        take(s)",
            "while False:\n        take(s)",
            "while True:\n        try:\n            pass\n        except ValueError:\n            if n < 1:\n                break\n            else:\n                int(1)",
            "while True:\n        try:\n            x = n\n        except ValueError:\n            take(x)",
            "while True:\n        try:\n            x = n\n        except ValueError:\n            x = s",
            "while True:\n        try:\n            break\n        except ValueError:\n            continue\n        take(s)",
            "while True:\n        try:\n            pass\n        except ValueError:\n            int(1)",
            "break", "continue", "while True:\n        break 1",
        ):
            with self.subTest(tail=tail):
                self.check(prefix + "    " + tail + "\n", None)

    def test_conditional_positive(self):
        self.check("""def render(obj: object) -> str:
    if isinstance(obj, bool):
        return "true" if obj else "false"
    return "other"
def integer(n: int) -> str: return "ok"
def text(s: str) -> str: return s
def format_value(x: int | str) -> str:
    return integer(x) if isinstance(x, int) else text(x)
def optional(x: str | None) -> str:
    return "missing" if not isinstance(x, str) else x
""")

    def test_conditional_results(self):
        self.check("""def run(b: bool, n: int, s: str, f: float) -> None:
    reveal_type("true" if b else "false")
    result = "true" if b else "false"
    reveal_type(result)
    reveal_type(n if b else s)
    reveal_type(1 if b else "s")
    reveal_type(s if n < 0 else None)
    reveal_type(s if b else n if n > 0 else None)
    reveal_type((1 if b else 2) + n)
    reveal_type(n if not b else f)
    reveal_type(1 if b else 2 if n > 0 else 1)
    reveal_type(s if b else "other")
    bad: int = s if b else n
""", """main.py:2:17: note: Revealed type is "Literal['true']? | Literal['false']?"
main.py:4:17: note: Revealed type is "str"
main.py:5:17: note: Revealed type is "int | str"
main.py:6:17: note: Revealed type is "Literal[1]? | Literal['s']?"
main.py:7:17: note: Revealed type is "str | None"
main.py:8:17: note: Revealed type is "str | int | None"
main.py:9:17: note: Revealed type is "int"
main.py:10:17: note: Revealed type is "int | float"
main.py:11:17: note: Revealed type is "Literal[1]? | Literal[2]?"
main.py:12:17: note: Revealed type is "str"
main.py:13:16: error: Incompatible types in assignment (expression has type "str | int", variable has type "int")  [assignment]
""")

    def test_conditional_paths(self):
        self.check("""def integer(n: int) -> str: return "ok"
def text(s: str) -> str: return s
def run(x: int | str) -> None:
    reveal_type(x if isinstance(x, str) else x)
    text(x) if isinstance(x, int) else integer(x)
    reveal_type(x)
    integer(x if isinstance(x, int) else x)
def wrong(x: int | str) -> str:
    return text(x) if not isinstance(x, str) else integer(x)
def wrong_type(x: int | str) -> int:
    return x if isinstance(x, str) else 1
def nested(x: int | str | None) -> str:
    return integer(x) if isinstance(x, int) else text(x) if isinstance(x, str) else ""
""", """main.py:4:17: note: Revealed type is "str | int"
main.py:5:10: error: Argument 1 to "text" has incompatible type "int"; expected "str"  [arg-type]
main.py:5:48: error: Argument 1 to "integer" has incompatible type "str"; expected "int"  [arg-type]
main.py:6:17: note: Revealed type is "int | str"
main.py:7:13: error: Argument 1 to "integer" has incompatible type "int | str"; expected "int"  [arg-type]
main.py:9:17: error: Argument 1 to "text" has incompatible type "int"; expected "str"  [arg-type]
main.py:9:59: error: Argument 1 to "integer" has incompatible type "str"; expected "int"  [arg-type]
main.py:11:12: error: Incompatible return value type (got "str | int", expected "int")  [return-value]
""")

    def test_conditional_atomic_failure(self):
        prefix = "def take(n: int) -> int: return n\ndef run(b: bool, x: object) -> int:\n    reveal_type(x)\n    return "
        for expr in (
            "take('bad') if b else int(1)", "int(1) if b else 1",
            "1 if b", "1 if b else", "1 if b else 2 else 3",
            "1 if x else 2", "1 if True else 2", "1 if b and b else 2",
            "b if b else 1", "1 if b else 2 if b else 3",
            "1 if isinstance(x, (int, str())) else 2",
            "1 if b else " * 65 + "2",
        ):
            with self.subTest(expr=expr):
                self.check(prefix + expr + "\n", None)
        self.check("""def run(x: object, str: int) -> int:
    return 1 if isinstance(x, str) else 0
""", None, reference="""main.py:2:31: error: Argument 2 to "isinstance" has incompatible type "int"; expected "_ClassInfo"  [arg-type]
""")

    def test_nested_writer_probe(self):
        # Reduced shape of Tomli-W a8f8017 _writer.py:105-108, not a project check.
        source = "\n" * 103 + """def format_literal(obj: int | str, offset: bool) -> str:
    if isinstance(obj, int):
        if offset:
            raise ValueError("TOML does not support offset times")
        return str(obj)
    return obj
"""
        self.check(source)
        self.check(source.replace("return str(obj)", "return obj"),
                   'main.py:108:16: error: Incompatible return value type (got "int", expected "str")  [return-value]\n')

    def test_nested_arms(self):
        self.check("""def take(n: int) -> None: pass
def f(x: int | str, y: int | str) -> int:
    if isinstance(x, str):
        if isinstance(y, int):
            take(x)
            return x
        else:
            take(y)
        reveal_type(y)
        return y
    else:
        reveal_type(y)
        if isinstance(y, str):
            raise ValueError
        else:
            return "bad"
""", """main.py:5:18: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:6:20: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:8:18: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:9:21: note: Revealed type is "str"
main.py:10:16: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:12:21: note: Revealed type is "int | str"
main.py:16:20: error: Incompatible return value type (got "str", expected "int")  [return-value]
""")

    def test_nested_join(self):
        self.check("""def f(x: int | str | None, n: int) -> None:
    if not isinstance(x, int):
        if isinstance(x, str):
            return
        reveal_type(x)
    else:
        reveal_type(x)
    reveal_type(x)
    if n > 0:
        if isinstance(x, int):
            return
        else:
            raise ValueError
    else:
        if not isinstance(x, int):
            return
    reveal_type(x)
""", """main.py:5:21: note: Revealed type is "None"
main.py:7:21: note: Revealed type is "int"
main.py:8:17: note: Revealed type is "int | None"
main.py:17:17: note: Revealed type is "int"
""")

    def test_nested_compound(self):
        self.check("""def f(x: int | str, n: int, b: bool) -> None:
    if isinstance(x, int) and b:
        if x < "bad":
            return
        reveal_type(x)
    else:
        if n < "bad":
            reveal_type(x)
        else:
            raise ValueError
    reveal_type(x)
""", """main.py:3:16: error: Unsupported operand types for < ("int" and "str")  [operator]
main.py:5:21: note: Revealed type is "int"
main.py:7:16: error: Unsupported operand types for < ("int" and "str")  [operator]
main.py:8:25: note: Revealed type is "int | str"
main.py:11:17: note: Revealed type is "int | str"
""")

    def test_nested_loop(self):
        self.check("""def run(xs: list[int], x: int | str, y: int | str) -> None:
    if isinstance(x, int):
        for n in xs:
            if isinstance(y, str):
                if n < 1:
                    return
                else:
                    raise ValueError
            reveal_type(y)
        reveal_type(y)
        reveal_type(x)
    reveal_type(x)
""", """main.py:9:25: note: Revealed type is "int"
main.py:10:21: note: Revealed type is "int | str"
main.py:11:21: note: Revealed type is "int"
main.py:12:17: note: Revealed type is "int | str"
""")

    def test_nested_continuations(self):
        for exits in range(8):
            with self.subTest(exits=exits):
                source = f"""def run(x: int | str | None) -> None:
    if isinstance(x, int):
        {"return" if exits & 1 else "pass"}
    else:
        if isinstance(x, str):
            {"raise ValueError" if exits & 2 else "pass"}
        else:
            {"return" if exits & 4 else "pass"}
"""
                live = " | ".join(t for i, t in enumerate(("int", "str", "None")) if not exits & (1 << i))
                if live:
                    self.check(source + "    reveal_type(x)\n", f'main.py:9:17: note: Revealed type is "{live}"\n')
                else:
                    self.check(source)
                    self.check(source + "    reveal_type(x)\n", None, reference="")

    def test_nested_atomic_fallback(self):
        prefix = HEADER + "    if n < s:\n        take(s)\n"
        self.check(prefix + "        if n > 2:\n            pass\n",
                   'main.py:3:12: error: Unsupported operand types for < ("int" and "str")  [operator]\n'
                   f"main.py:4:14: {ARG}")
        for tail in (
            "        if n > 2:\n            pass\n        else:\n            int(1)",
            "        if n > 2:\n            return\n        else:\n            raise ValueError\n        pass",
            "        if n > 2:\n            pass\n        else:\n            pass\n        else:\n            pass",
            "        if n > 2:\n            pass\n    else:\n        if n is None:\n            pass",
            "        if n > 2:\n            pass\n    else:\n        unknown()",
        ):
            with self.subTest(tail=tail):
                self.check(prefix + tail + "\n", None)

    def test_short_circuit_refinements(self):
        self.check("""def positive(n: int) -> bool: return n > 0
def text(s: str) -> bool: return s != ""
def f(x: int | str, y: str | int, b: bool) -> None:
    if isinstance(x, int) and positive(x) and not text(x):
        reveal_type(x)
    else:
        reveal_type(x)
    if isinstance(x, int) or text(x) or positive(x):
        reveal_type(x)
    else:
        reveal_type(x)
    if not (isinstance(x, int) or not isinstance(y, str)):
        reveal_type(x)
        reveal_type(y)
    if b and isinstance(x, int):
        reveal_type(b)
        reveal_type(x)
    else:
        reveal_type(b)
        reveal_type(x)
    reveal_type(x)
def g(z: int | str | None) -> None:
    if isinstance(z, str) or isinstance(z, int):
        reveal_type(z)
        return
    reveal_type(z)
""", """main.py:4:56: error: Argument 1 to "text" has incompatible type "int"; expected "str"  [arg-type]
main.py:5:21: note: Revealed type is "int"
main.py:7:21: note: Revealed type is "int | str"
main.py:8:50: error: Argument 1 to "positive" has incompatible type "str"; expected "int"  [arg-type]
main.py:9:21: note: Revealed type is "int | str"
main.py:11:21: note: Revealed type is "str"
main.py:13:21: note: Revealed type is "str"
main.py:14:21: note: Revealed type is "str"
main.py:16:21: note: Revealed type is "Literal[True]"
main.py:17:21: note: Revealed type is "int"
main.py:19:21: note: Revealed type is "bool"
main.py:20:21: note: Revealed type is "int | str"
main.py:21:17: note: Revealed type is "int | str"
main.py:24:21: note: Revealed type is "int | str"
main.py:26:17: note: Revealed type is "None"
""")

    def test_guard_joins_and_zero_trip_loop(self):
        self.check("""def take(n: int) -> None: pass
def check(x: int | str, ys: list[int], flag: bool) -> None:
    for y in ys:
        if not isinstance(x, int) or not flag:
            return
        take(x)
        reveal_type(flag)
    reveal_type(x)
    reveal_type(flag)
def choose(x: int | str, flag: bool) -> int:
    if isinstance(x, int) and x > 0 or flag:
        return x
    return 0
def ordered(n: int, s: str) -> None:
    if not n < s and (n > 0 or s < 1):
        take(s)
""", """main.py:7:21: note: Revealed type is "Literal[True]"
main.py:8:17: note: Revealed type is "int | str"
main.py:9:17: note: Revealed type is "bool"
main.py:12:16: error: Incompatible return value type (got "int | str", expected "int")  [return-value]
main.py:15:16: error: Unsupported operand types for < ("int" and "str")  [operator]
main.py:15:36: error: Unsupported operand types for < ("str" and "int")  [operator]
main.py:16:14: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
""")

    def test_tomli_w_compound_shapes(self):
        # Isolated writer lines 71–81 with helper signatures, not a project run.
        source = """from collections.abc import Mapping
from typing import Any
class Context: pass
def is_aot(obj: Any) -> bool: return True
def is_suitable_inline_table(obj: Mapping[str, Any], ctx: Context) -> bool: return True
def write(table: Mapping[str, Any], ctx: Context, inside_aot: bool, name: str) -> None:
""" + "\n" * 64 + """    literals = []
    tables: list[tuple[str, Any, bool]] = []
    for k, v in table.items():
        if isinstance(v, Mapping):
            tables.append((k, v, False))
        elif is_aot(v) and not all(is_suitable_inline_table(t, ctx) for t in v):
            tables.extend((k, t, True) for t in v)
        else:
            literals.append((k, v))

    if inside_aot or name and (literals or not tables):
        pass
"""
        self.check(source)
        bad = source.replace("(t, ctx)", "(t, 1)").replace("        pass", "        is_suitable_inline_table(table, name)")
        self.check(bad, """main.py:76:64: error: Argument 2 to "is_suitable_inline_table" has incompatible type "int"; expected "Context"  [arg-type]
main.py:82:41: error: Argument 2 to "is_suitable_inline_table" has incompatible type "str"; expected "Context"  [arg-type]
""")
        self.check(bad.replace("for t in v):", "for t in v if t):"), None)

    def test_compound_boundaries(self):
        prefix = "bad: int = 'oops'\ndef run(x: object, b: bool, n: int) -> None:\n"
        for guard in (
            "b and False", "b or True", "b and x", "b and not", "b or or b",
            "not (b or b)", "n < 1 and missing()", "b and (n < 1 or x is None)",
            "isinstance(x, str) or isinstance(x, int)", "not isinstance(n, int)",
            "b and isinstance(x, (str, int[0]))", "b and int()", "not (n < 1 < 2)",
        ):
            with self.subTest(guard=guard):
                self.check(prefix + f"    if {guard}:\n        pass\n", None)
        self.check(prefix + "    return b and n\n", None)
        self.check(prefix + "    if " + "not " * 65 + "b:\n        pass\n", None)

    def test_typed_truth_operand(self):
        self.check(HEADER + "    if n < 1 and s:\n        take(s)\n", f"main.py:4:14: {ARG}")

    def test_instance_branches_and_join(self):
        self.check("""def integer(n: int) -> None: pass
def text(s: str) -> None: pass
def test(x: int | str) -> None:
    if isinstance(x, int):
        integer(x)
        text(x)
    else:
        text(x)
        integer(x)
    text(x)
def narrow(x: object) -> str:
    if not isinstance(x, str):
        return x
    return x
def narrow_else(x: str | None) -> str:
    if isinstance(x, str):
        text(x)
    else:
        return x
    return x
""", """main.py:6:14: error: Argument 1 to "text" has incompatible type "int"; expected "str"  [arg-type]
main.py:9:17: error: Argument 1 to "integer" has incompatible type "str"; expected "int"  [arg-type]
main.py:10:10: error: Argument 1 to "text" has incompatible type "int | str"; expected "str"  [arg-type]
main.py:13:16: error: Incompatible return value type (got "object", expected "str")  [return-value]
main.py:19:16: error: Incompatible return value type (got "None", expected "str")  [return-value]
""")

    def test_unmatched_path_in_generator_predicate(self):
        source = """def accept(s: str, n: int) -> bool: return True
def collect(xs: list[int], x: int | str) -> None:
    out = []
    for n in xs:
        if isinstance(x, int):
            return
        elif n < 2 and not all(accept(x, t) for t in xs):
            out.append(x)
        else:
            out.append(x)
        reveal_type(x)
    reveal_type(out)
    reveal_type(x)
"""
        notes = """main.py:11:21: note: Revealed type is "str"
main.py:12:17: note: Revealed type is "list[str]"
main.py:13:17: note: Revealed type is "int | str"
"""
        self.check(source, notes)
        bad = source.replace("accept(x, t)", "accept(x, x)")
        self.check(bad, 'main.py:7:42: error: Argument 2 to "accept" has incompatible type "str"; expected "int"  [arg-type]\n' + notes)
        self.check(bad.replace("for t in xs)", "for t in xs if t)"), None)

    def test_loop_elif_mapping_exits(self):
        self.check("""from typing import Mapping
def take(n: int) -> None: pass
def run(items: Mapping[str, object]) -> int:
    for key, x in items.items():
        if isinstance(x, int):
            take(key)
            return x
        elif isinstance(x, str):
            take(x)
            return x
        elif isinstance(x, float):
            take(x)
            raise ValueError(key)
        else:
            take(x)
            return 0
""", """main.py:3:1: error: Missing return statement  [return]
main.py:6:18: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:9:18: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:10:20: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:12:18: error: Argument 1 to "take" has incompatible type "float"; expected "int"  [arg-type]
main.py:15:18: error: Argument 1 to "take" has incompatible type "object"; expected "int"  [arg-type]
""")

    def test_loop_elif_comparison_errors(self):
        self.check("""def take(n: int) -> None: pass
def run(xs: list[int]) -> None:
    for n in xs:
        if n < 0:
            return
        elif n < "bad":
            take("bad")
        elif n != 1:
            return
        else:
            raise ValueError
        take("after")
""", """main.py:6:18: error: Unsupported operand types for < ("int" and "str")  [operator]
main.py:7:18: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:12:14: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
""")

    def test_loop_elif_exhaustive_union(self):
        self.check("""def run(xs: list[int], x: int | str) -> None:
    for n in xs:
        if isinstance(x, int):
            return
        elif isinstance(x, str):
            bad: int = x
        reveal_type(x)
    reveal_type(x)
""", """main.py:6:24: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:7:21: note: Revealed type is "str"
main.py:8:17: note: Revealed type is "int | str"
""")

    def test_loop_elif_prior_fallthrough(self):
        self.check("""def take(n: int) -> None: pass
def run(xs: list[int], x: int | str | None) -> None:
    for n in xs:
        if n < 0:
            pass
        elif isinstance(x, int):
            return
        elif not isinstance(x, str):
            raise ValueError
        take(x)
    reveal_type(x)
""", """main.py:10:14: error: Argument 1 to "take" has incompatible type "int | str | None"; expected "int"  [arg-type]
main.py:11:17: note: Revealed type is "int | str | None"
""")

    def test_loop_elif_nested_target(self):
        self.check("""def run(xs: list[int], x: object) -> None:
    for n in xs:
        if not isinstance(x, str):
            for x in xs:
                return
        elif n < 0:
            reveal_type(x)
        else:
            reveal_type(x)
        reveal_type(x)
    reveal_type(x)
""", """main.py:7:25: note: Revealed type is "str"
main.py:9:25: note: Revealed type is "str"
main.py:10:21: note: Revealed type is "object"
main.py:11:17: note: Revealed type is "object"
""")

    def test_loop_elif_dead_arm(self):
        self.check("""def run(xs: list[int], x: int | str) -> None:
    for n in xs:
        if isinstance(x, int):
            pass
        elif isinstance(x, int):
            bad: int = "oops"
        else:
            reveal_type(x)
""", None, reference="""main.py:8:25: note: Revealed type is "str"
""")

    def test_loop_elif_dead_continuation(self):
        self.check("""def run(xs: list[int], x: int | str) -> None:
    for n in xs:
        if isinstance(x, int):
            return
        elif isinstance(x, str):
            bad: int = x
            return
        bad2: int = "oops"
    reveal_type(x)
""", None, reference="""main.py:6:24: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:9:17: note: Revealed type is "int | str"
""")

    def test_loop_elif_join(self):
        for exits in range(7):
            with self.subTest(exits=exits):
                source = """def run(xs: list[int], x: int | str | None) -> None:
    for n in xs:
"""
                for i, guard in enumerate(("if isinstance(x, str)", "elif isinstance(x, int)", "else")):
                    body = "return" if exits & (1 << i) else "pass"
                    source += f"        {guard}:\n            {body}\n"
                source += "        reveal_type(x)\n    reveal_type(x)\n"
                live = " | ".join(t for bit, t in ((2, "int"), (1, "str"), (4, "None")) if not exits & bit)
                self.check(source, f'''main.py:9:21: note: Revealed type is "{live}"
main.py:10:17: note: Revealed type is "int | str | None"
''')

    def test_loop_elif_atomic_fallback(self):
        prefix = """def run(xs: list[int], x: object) -> None:
    bad: int = "oops"
    for n in xs:
"""
        for chain in (
            "elif n < 1:\n            pass",
            "if n < 1:\n            pass\n        else:\n            pass\n        elif n < 2:\n            pass",
            "if n < 1:\n            return\n        elif n < 2:\n            return\n        else:\n            return\n        pass",
            "if n < 1:\n            pass\n        elif n < 2:\n            reveal_type(n)\n            int(1)",
            "if n < 1:\n            return\n        elif n < 2 and n is None:\n            pass",
            "if isinstance(x, int):\n            pass\n        elif isinstance(n, bool):\n            pass",
        ):
            with self.subTest(chain=chain):
                self.check(prefix + "        " + chain + "\n", None)

    def test_instance_types(self):
        for typ, target, yes, no in (
            ("object", "(float, int)", "float | int", "object"),
            ("object", "(bool, str, int, bytes,)", "str | int | bytes", "object"),
            ("str | int | None", "(int, str)", "str | int", "None"),
            ("int | str | None", "(bool, str)", "bool | str", "int | None"),
            ("bool | str | None", "(int, bytes)", "bool", "str | None"),
            ("int | float", "(float,)", "float", "int"),
            ("object", "bool", "bool", "object"),
            ("object", "bytes", "bytes", "object"),
            ("int", "bool", "bool", "int"),
            ("bool | str", "int", "bool", "str"),
            ("int | float", "float", "float", "int"),
            ("int | str | None", "str", "str", "int | None"),
        ):
            with self.subTest(typ=typ, target=target):
                self.check(f"""def run(x: {typ}) -> None:
    if isinstance(x, {target}):
        reveal_type(x)
    else:
        reveal_type(x)
    reveal_type(x)
""", f"""main.py:3:21: note: Revealed type is "{yes}"
main.py:5:21: note: Revealed type is "{no}"
main.py:6:17: note: Revealed type is "{typ}"
""")

    def test_nested_tuple_exits(self):
        self.check("""def run(x: int | str | None, n: int) -> None:
    if isinstance(x, (int, str)):
        if isinstance(x, (int,)):
            return
        reveal_type(x)
    else:
        if n < 0:
            raise ValueError
        reveal_type(x)
    reveal_type(x)
""", """main.py:5:21: note: Revealed type is "str"
main.py:9:21: note: Revealed type is "None"
main.py:10:17: note: Revealed type is "str | None"
""")

    def test_tuple_paths(self):
        self.check("""def text(x: str) -> int: return 1
def number(x: float) -> int: return 2
def run(x: str | float | None) -> None:
    if isinstance(x, (str, float)):
        text(x)
    else:
        number(x)
def choose(x: str | int) -> int:
    return text(x) if not isinstance(x, (float, int)) else number(x)
def stop(x: int | str | None) -> None:
    if not isinstance(x, (str, int)):
        raise ValueError
    reveal_type(x)
def compound(x: str | int, b: bool) -> None:
    if b and isinstance(x, (str, bytes)):
        text(x)
""", """main.py:5:14: error: Argument 1 to "text" has incompatible type "str | float"; expected "str"  [arg-type]
main.py:7:16: error: Argument 1 to "number" has incompatible type "None"; expected "float"  [arg-type]
main.py:13:17: note: Revealed type is "int | str"
""")

    def test_writer_tuple_reduction(self):
        # Both reductions use the CLI without external stubs; neither checks the whole writer.
        source = """def literal(obj: object) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        reveal_type(obj)
    else:
        reveal_type(obj)
"""
        self.check(source, """main.py:5:21: note: Revealed type is "int | float"
main.py:7:21: note: Revealed type is "object"
""")
        self.check("from datetime import date, datetime\n" +
                   source.replace("int, float", "int, float, date, datetime"),
                   """main.py:6:21: note: Revealed type is "int | float | datetime.date"
main.py:8:21: note: Revealed type is "object"
""")

    def test_reusable_class_tuple(self):
        self.check("""Kinds = (list, tuple)
def render(data: tuple | list) -> str: return "ok"
def fmt(data: object) -> str:
    if isinstance(data, Kinds):
        return render(data)
    return "other"
def size(x: object) -> int:
    if isinstance(x, Kinds):
        return len(x)
    return 0
""")
        self.check("""from typing import Any
Mutable = list
Frozen = tuple
Containers = (Mutable, Frozen)
Kinds = Containers
def run(x: Any, list: int) -> None:
    if isinstance(x, Kinds):
        reveal_type(x)
        reveal_type(x[0])
    else:
        reveal_type(x)
    reveal_type(x)
def select(x: str | tuple | list) -> None:
    if not isinstance(x, Kinds):
        reveal_type(x)
        x.upper()
    else:
        reveal_type(x)
    reveal_type(x)
""", """main.py:8:21: note: Revealed type is "list[Any] | tuple[Any, ...]"
main.py:9:21: note: Revealed type is "Any"
main.py:11:21: note: Revealed type is "Any"
main.py:12:17: note: Revealed type is "Any"
main.py:15:21: note: Revealed type is "str"
main.py:18:21: note: Revealed type is "tuple[Any, ...] | list[Any]"
main.py:19:17: note: Revealed type is "str | tuple[Any, ...] | list[Any]"
""")
        self.check("""def f(x: int | str | None) -> None:
    types = (int, str)
    alias = types
    if not isinstance(x, alias):
        reveal_type(x)
    else:
        reveal_type(x)
""", """main.py:5:21: note: Revealed type is "None"
main.py:7:21: note: Revealed type is "int | str"
""")

    def test_class_tuple_partitions(self):
        self.check("""Kinds = (list, tuple)
def first(x: list[int] | tuple[str, ...] | str) -> None:
    if isinstance(x, Kinds):
        reveal_type(len(x))
        reveal_type(x[0])
    else:
        reveal_type(x[0])
""", """main.py:4:21: note: Revealed type is "int"
main.py:5:21: note: Revealed type is "int | str"
main.py:7:21: note: Revealed type is "str"
""")
        for target in ("Kinds", "(list, int)"):
            self.check(f"""Kinds = (list, int)
def inspect(x: str | list[int] | int | tuple[str, ...]) -> None:
    if isinstance(x, {target}):
        reveal_type(x)
    else:
        reveal_type(x)
    reveal_type(x)
""", """main.py:4:21: note: Revealed type is "list[int] | int"
main.py:6:21: note: Revealed type is "str | tuple[str, ...]"
main.py:7:17: note: Revealed type is "str | list[int] | int | tuple[str, ...]"
""")

    def test_class_tuple_branch_errors(self):
        self.check("""Kinds = (list, tuple)
def consume(x: str) -> None: pass
def f(x: object) -> None:
    if isinstance(x, Kinds):
        consume(x)
    else:
        x.encode()
""", """main.py:5:17: error: Argument 1 to "consume" has incompatible type "list[Any] | tuple[Any, ...]"; expected "str"  [arg-type]
main.py:7:9: error: "object" has no attribute "encode"  [attr-defined]
""")
        self.check("""Kinds = (list, tuple)
Alias = Kinds
def f(x: list[int] | tuple[str, ...] | str) -> None:
    if isinstance(x, Alias):
        reveal_type(x)
        x.upper()
    else:
        reveal_type(x)
        x.append(1)
""", """main.py:5:21: note: Revealed type is "list[int] | tuple[str, ...]"
main.py:6:9: error: Item "list[int]" of "list[int] | tuple[str, ...]" has no attribute "upper"  [union-attr]
main.py:6:9: error: Item "tuple[str, ...]" of "list[int] | tuple[str, ...]" has no attribute "upper"  [union-attr]
main.py:8:21: note: Revealed type is "str"
main.py:9:9: error: "str" has no attribute "append"  [attr-defined]
""")

    def test_class_tuple_atomic_refusal(self):
        prefix = 'bad: int = "x"\n'
        base = """Kinds = (list, tuple)
def f(x: object) -> None:
    if isinstance(x, Kinds):
        pass
"""
        self.check(prefix + base.replace("x: object", "x: object, Kinds: int"), None,
                   reference="""main.py:1:12: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:4:22: error: Argument 2 to "isinstance" has incompatible type "int"; expected "_ClassInfo"  [arg-type]
""")
        for src in (
            base + "    Kinds = 1\n", base + "Kinds = (str, int)\n",
            "list = 1\n" + base, "class tuple: pass\n" + base,
            base.replace("x: object", "x: object, isinstance: int"),
            base.replace("pass", "x.upper()\n        int(1)"),
            *(base.replace("(list, tuple)", rhs) for rhs in (
                "(list, 1)", "(list[int], tuple)", "(list, list)", "(list, missing)",
                "[list, tuple]", "(list, tuple)\nKinds = []",
            )),
        ):
            with self.subTest(src=src):
                self.check(prefix + src, None)

    def test_tuple_boundaries(self):
        source = """def run(x: object) -> None:
    if isinstance(x, (int, str)):
        reveal_type(x)
    else:
        reveal_type(x)
"""
        self.check(source.replace("x: object", "x: object, str: int"), None,
                   reference="""main.py:2:22: error: Argument 2 to "isinstance" has incompatible type "tuple[type[int], int]"; expected "_ClassInfo"  [arg-type]
main.py:3:21: note: Revealed type is "int"
main.py:5:21: note: Revealed type is "object"
""")
        self.check(source.replace("int, str", "int, (float, str)"), None,
                   reference="""main.py:3:21: note: Revealed type is "int | float | str"
main.py:5:21: note: Revealed type is "object"
""")
        prefix = "bad: int = 'oops'\n"
        for target in ("()", "(int, int)", "(int, unknown)", "(int, m.C)",
                       "(int, *classes)", "(int,, str)", "(int, 1)", "[int, str]"):
            with self.subTest(target=target):
                self.check(prefix + source.replace("(int, str)", target), None)
        for case in (source + "    str = 1\n", "int = 1\n" + source,
                     source.replace("object", "object, isinstance: int"),
                     source.replace("object", "int | str"),
                     source.replace("object", "float"),
                     source.replace("reveal_type(x)", "int(1)")):
            with self.subTest(case=case):
                self.check(prefix + case, None)

    def test_instance_boundaries(self):
        self.check("""def run(x: object, str: int) -> None:
    if isinstance(x, str):
        reveal_type(x)
    else:
        reveal_type(x)
""", None, reference="""main.py:2:22: error: Argument 2 to "isinstance" has incompatible type "int"; expected "_ClassInfo"  [arg-type]
main.py:5:21: note: Revealed type is "object"
""")
        prefix = "bad: int = 'oops'\n"
        guard = "    if isinstance(x, str):\n        pass\n"
        header = "def f(x: object) -> None:\n"
        for src in (
            "def f(x: object, isinstance: int) -> None:\n" + guard,
            "def isinstance(x: object, t: object) -> bool: return False\n" + header + guard,
            header + guard + "    str = 1\n", "isinstance = 1\n" + header + guard,
            "def f(x: str) -> None:\n" + guard, "def f(x: int) -> None:\n" + guard,
            header + guard + "    else:\n        int(1)\n",
            header + guard + "        x = 1\n", header + guard.replace("str", "(str, unknown)"),
            header + guard.replace("x,", "x.value,"), header + guard.replace("str", "unknown"),
        ):
            with self.subTest(src=src):
                self.check(prefix + src, None)

    def test_product_matrix(self):
        names = {"n": "int", "b": "bool", "f": "float", "s": "str", "None": "None"}
        results = (
            ("int", "int", "float", "str", "int"),
            ("int", "int", "float", "str", "int"),
            ("float", "float", "float", "Any", "float"),
            ("str", "str", "Any", "str", "str"),
            ("int", "int", "float", "str", "Any"),
        )
        lines = ["def run(n: int, b: bool, f: float, s: str) -> None:"]
        expected = []
        for a, row in zip(names, results, strict=True):
            for b, result in zip(names, row, strict=True):
                lines.append(f"    reveal_type({a} * {b})")
                loc = f"main.py:{len(lines)}"
                note = f'{loc}:17: note: Revealed type is "{result}"\n'
                if a != "None":
                    expected.append(note)
                if "None" in (a, b) or (a, b) in {("s", "s"), ("s", "f"), ("f", "s")}:
                    msg = f'Unsupported operand types for * ("{names[a]}" and "{names[b]}")'
                    if a == b == "None":
                        msg = 'Unsupported left operand type for * ("None")'
                    col = 17 if a == "None" else 21
                    expected.append(f"{loc}:{col}: error: {msg}  [operator]\n")
                if a == "None":
                    expected.append(note)
        self.check("\n".join(lines) + "\n", "".join(expected))

    def test_product_precedence_and_assignments(self):
        self.check("""def run(s: str, n: int, f: float) -> None:
    a: int = s * n
    b: int = n * s
    c: str = f * n
    d: bool = n * n
    e: str = s + n * s
    g: str = (n + n) * s
    h: bool = n + n * f < f * n + n
    i: str = n * s * n
    j: int = 1 + 1
    k: str = -2 * "x"
""", "".join(
            f'main.py:{loc}: error: Incompatible types in assignment '
            f'(expression has type "{got}", variable has type "{want}")  [assignment]\n'
            for loc, got, want in (("2:14", "str", "int"), ("3:14", "str", "int"),
                                   ("4:14", "float", "str"), ("5:15", "int", "bool"))
        ))

    def test_product_fields(self):
        self.check("""from typing import Final
class Label:
    def __init__(self, n: int, s: str, x: float) -> None:
        self.text: Final = " " * n
        self.other = n * s
        self.bad: Final = s * x
        self.wrong: int = n * s
v = Label(2, 'a', 1.5)
reveal_type(v.text)
reveal_type(v.other)
""", 'main.py:6:31: error: Unsupported operand types for * ("str" and "float")  [operator]\n'
     'main.py:7:27: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
     'main.py:9:13: note: Revealed type is "str"\n'
     'main.py:10:13: note: Revealed type is "str"\n')

    def test_product_boundaries(self):
        for tail in (
            "x = 1 ** 2", "x = 2 *", "x = [1] * 2", "x = object() * 3",
            "def run(x) -> str: return 'a' * x",
            "class C:\n    def __init__(self, n: int):\n        n = 2\n        self.x = 'a' * n",
            "class C:\n    def __init__(self, n: int):\n        self.x = n * 'a'\n        unknown()",
        ):
            with self.subTest(tail=tail):
                self.check("bad = 'a' * 1.5\n" + tail + "\n", None)

    def test_scalars(self):
        self.check("""def less(n: int, f: float) -> bool: return n < f
def run(indent: int, s: str, b: bool) -> None:
    if indent < 0:
        pass
    if (s >= "a"):
        less(-1, 2.0)
    else:
        pass
    reveal_type(b <= indent)
    reveal_type(1.0 > b)
""", 'main.py:9:17: note: Revealed type is "bool"\n'
     'main.py:10:17: note: Revealed type is "bool"\n')

    def test_both_branches_and_dedent(self):
        for right in ("0", "s"):
            operator = ('main.py:3:12: error: Unsupported operand types for < '
                        '("int" and "str")  [operator]\n' if right == "s" else "")
            self.check(HEADER + f"""    if n < {right}:
        take("bad")
    else:
        take("also bad")
    take(s)
""", operator + "".join(f"main.py:{loc}: {ARG}" for loc in ("4:14", "6:14", "7:10")))

    def test_reverse_and_ignore(self):
        self.check(HEADER + """    if s >= -2:
        pass
    reveal_type(s <= 0)
    wrong = s > n  # type: ignore[operator]
""", 'main.py:3:13: error: Unsupported operand types for >= ("str" and "int")  [operator]\n'
     'main.py:5:17: note: Revealed type is "Any"\n'
     'main.py:5:22: error: Unsupported operand types for <= ("str" and "int")  [operator]\n')

    def test_checked_exits(self):
        self.check("""from typing import Final
class Size:
    def __init__(self, width: int):
        if width < 0:
            raise ValueError("negative")
        self.width: Final = width
def fail() -> int: raise RuntimeError
def choose(n: int) -> int:
    if n < 0:
        return 0
    else:
        raise TypeError(n, "invalid")
def stop(n: int) -> int:
    if n < 0:
        raise AssertionError()
    else:
        raise Exception
""")

    def test_raise_diagnostics_and_fallthrough(self):
        self.check("""def f(n: int) -> int:
    if n < 0:
        raise ValueError("bad", missing)
    else:
        return "wrong"
def g() -> int:
    raise None
def h(x: int) -> int:
    if x < 0:
        raise x
    return "bad"
def a() -> int: raise 42
def b() -> None: raise Exception
def c() -> None: raise missing
""", '''main.py:3:33: error: Name "missing" is not defined  [name-defined]
main.py:5:16: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:7:5: error: Exception must be derived from BaseException  [misc]
main.py:10:9: error: Exception must be derived from BaseException  [misc]
main.py:11:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:12:17: error: Exception must be derived from BaseException  [misc]
main.py:14:24: error: Name "missing" is not defined  [name-defined]
''')

    def test_method_guard_fallthrough(self):
        lines = ["class Base:", "    def ready(self, n: int) -> bool: return True",
                 "class Child(Base): pass"]
        expected = []
        actions = ("return 1", "raise ValueError", "pass")
        for i, (first, second, last) in enumerate(product(actions, actions, (*actions, None))):
            lines.append(f"def choose{i}(x: Child) -> int:")
            if last is None or "pass" in (first, second, last):
                expected.append(f"main.py:{len(lines)}:1: error: Missing return statement  [return]\n")
            lines.extend(("    if x.ready(1):", f"        {first}",
                          "    elif not x.ready(2):", f"        {second}"))
            if last is not None:
                lines.extend(("    else:", f"        {last}"))
        self.check("\n".join(lines) + "\n", "".join(expected))

    def test_nested_method_returns(self):
        prefix = """class Probe:
    def ready(self, n: int) -> bool: return True
def choose(x: Probe) -> int:
    if x.ready(1):
        if x.ready(2):
            return 2
    else:
        raise ValueError
"""
        missing = "main.py:3:1: error: Missing return statement  [return]\n"
        self.check(prefix, missing)
        self.check(prefix + "    return 0\n")
        bad = prefix.replace("ready(2)", 'ready("bad")').replace("return 2", 'return "bad"')
        self.check(bad, missing + """main.py:5:20: error: Argument 1 to "ready" of "Probe" has incompatible type "str"; expected "int"  [arg-type]
main.py:6:20: error: Incompatible return value type (got "str", expected "int")  [return-value]
""")
        for tail in ("    int(1)", "    elif x.ready(3):\n        pass",
                     "def later() -> int:\n    int(1)"):
            with self.subTest(tail=tail):
                self.check(bad + tail + "\n", None)

    def test_reachability_boundaries(self):
        guard = "def f(n: int) -> int:\n    if n < 0:\n        raise ValueError\n"
        self.check(guard, "main.py:1:1: error: Missing return statement  [return]\n")
        self.check(guard + '    else:\n        return n\n    return "dead"\n', None, reference="")

    def test_uncertain_or_dead_paths_discard_errors(self):
        for source in (
            "def f() -> None: raise",
            "def f(e) -> None: raise e",
            "def f(ValueError: int) -> None: raise ValueError()",
            "ValueError = 1\ndef f() -> None: raise ValueError",
            "class ValueError: pass\ndef f() -> None: raise ValueError()",
            "def f() -> None: raise ValueError(unknown())",
            "def f() -> int:\n    raise ValueError\n    return 1",
            "def f(n: int) -> int:\n    if n < 0:\n        raise ValueError\n        pass",
            "def f(n: int) -> int:\n    if n < 0:\n        raise ValueError\n"
            "    else:\n        return n\n    return 0",
        ):
            with self.subTest(source=source):
                self.check('bad: int = "bad"\n' + source + "\n", None)

    def test_no_partial_results(self):
        prefix = HEADER + "    if n < s:\n        take(s)\n"
        for tail in (
            "    else:\n        n = 2", "    else:\n        raise ValueError(s) from None",
            "    else:\n        return unknown()", "    else:\n        pass\n    else:\n        pass",
            "    elif n > 2:\n        pass",
            "    take(s)\n    else:\n        pass", "    else:", "    else:\n        int(1)",
        ):
            with self.subTest(tail=tail):
                self.check(prefix + tail + "\n", None)
        for guard in ("n", "n < 1 < 2", "n < 1 and", "n is None", "None < n", "n <"):
            with self.subTest(guard=guard):
                self.check(HEADER + f"    if {guard}:\n        take(s)\n", None)
        for annotation in ("object", "int | str", "list[int]", "Any"):
            self.check(f"from typing import Any\ndef f(x: {annotation}) -> bool: return x < x\n", None)


if __name__ == "__main__":
    unittest.main()
