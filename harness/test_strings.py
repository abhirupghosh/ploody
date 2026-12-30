"""String diagnostics and fail-closed controls; VERIFY_MYPY=1 adds mypy 1.20.2."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT


class Strings(unittest.TestCase):
    def test_literal_format_calls(self):
        self.check("""def display(n: int, caption: str) -> str:
    return '{{{caption!r}}}: {0:04x} / {0:{width}}'.format(n, caption=caption, width=3)
reveal_type('{}'.format('text'))
'{:>8.2f}'.format(1)
'{0!s:d}'.format(3)
'{:{width:x}}'.format(7, width='wide')
'{:Z}'.format('abc')
'{:d}'.format('abc')  # type: ignore[str-format]
""", '''main.py:3:13: note: Revealed type is "str"
main.py:5:1: error: Incompatible types in string interpolation (expression has type "str", placeholder has type "int")  [str-format]
main.py:6:1: error: Incompatible types in string interpolation (expression has type "str", placeholder has type "int")  [str-format]
main.py:7:1: error: Unsupported format character "Z"  [str-format]
''')
        self.check("""'{0} {}'.format(2)
'{!q}'.format(3)
'{:{:{}}}'.format(1, 2, 3)
'{!}}'.format(1)
'{{{'.format()
'{{}}'.format(8)
""", '''main.py:1:1: error: Cannot combine automatic field numbering and manual field specification  [str-format]
main.py:2:1: error: Invalid conversion type "q", must be one of "r", "s" or "a"  [str-format]
main.py:3:1: error: Formatting nesting must be at most two levels deep  [str-format]
main.py:4:1: error: Invalid conversion specifier in format string: unexpected }  [str-format]
main.py:5:1: error: Invalid conversion specifier in format string: unmatched {  [str-format]
main.py:6:1: error: Not all arguments converted during string formatting  [str-format]
''')
        for call in ("'{0[1]}'.format('abc')", "'{}'.format(*(1,))", "'{:c}'.format(65)"):
            with self.subTest(call=call):
                self.check("'{}'.format()\n" + call + "\n",
                           'main.py:1:1: error: Cannot find replacement for positional format specifier 0  [str-format]\n',
                           unsupported=True)

    def test_percent_statements(self):
        self.check("""values = 5, 2
'%+0*.*g %%' % (*values, 7.1)
'%.f' % (3.0)
'%s' % b's'  # type: ignore[str-bytes-safe]
b'%c' % b'y'
'%*.*g' % (2.0, 4.0, 'q')
'%(n)f' % {'n': 'oops'}
b'%c' % b'zz'
'%w' % 'y'
'%s %s' % 5
'%(id)d' % {'other': 3}
'%(name)*s' % 4
b'%s' % 'x'
""", """main.py:6:11: error: * wants int  [str-format]
main.py:6:11: error: Incompatible types in string interpolation (expression has type "str", placeholder has type "int | float | SupportsFloat")  [str-format]
main.py:7:11: error: Incompatible types in string interpolation (expression has type "str", placeholder with key 'n' has type "int | float | SupportsFloat")  [str-format]
main.py:8:9: error: "%c" requires an integer in range(256) or a single byte  [str-format]
main.py:9:8: error: Unsupported format character "w"  [str-format]
main.py:10:11: error: Not enough arguments for format string  [str-format]
main.py:11:12: error: Key "id" not found in mapping  [str-format]
main.py:12:1: error: String interpolation contains both stars and mapping keys  [str-format]
main.py:13:9: error: On Python 3 b'%s' requires bytes, not string  [str-format]
""")

    def test_percent_atomic_refusal(self):
        prefix = "'%c' % 'bad'\n"
        error = 'main.py:1:8: error: "%c" requires int or char  [str-format]\n'
        self.check(prefix, error)
        for suffix in ("'%s' % ['x']", "'%s' % ('x' + 'y')", "'%s' % 'x' + 'y'",
                       "'%(x)s' % {**{'x': 2}}", "'%s' % (1, *[2])"):
            with self.subTest(suffix=suffix):
                self.check(prefix + suffix + "\n", error, unsupported=True)

    def test_converted_fields(self):
        self.check('''def display(s: str, pos: int) -> str:
    reveal_type(f"{s[pos]!r}")
    return f"{s!s} {pos!a} {missing!r} {s[unknown]!r}"
''', '''main.py:2:17: note: Revealed type is "str"
main.py:3:28: error: Name "missing" is not defined  [name-defined]
main.py:3:43: error: Name "unknown" is not defined  [name-defined]
''')
        self.check('def f(s: str, pos: str) -> str:\n    return f"{s[pos]!r}"\n',
                   'main.py:2:17: error: Invalid index type "str" for "str"; expected type '
                   '"SupportsIndex | slice[SupportsIndex | None, SupportsIndex | None, SupportsIndex | None]"  [index]\n')
        self.check('reveal_type(1)\ndef f(s: str, pos: int) -> str: return f"{s[pos+1]!r}"\n',
                   'main.py:1:13: note: Revealed type is "Literal[1]?"\n', unsupported=True)

    def check(self, source, expected="", unsupported=False, site=None, oracle_code=None):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "main.py").write_text(source)
            status = int(": error:" in expected)

            def run(*args):
                p = subprocess.run([*args, "main.py"], cwd=tmp, env=ENV,
                                   text=True, capture_output=True, timeout=15)
                return p.returncode, p.stdout, p.stderr

            native = (ROOT.parent / "check", "--cli")
            if unsupported:
                self.assertEqual(run(*native), (3, "", "UNSUPPORTED\n"))
                if site:
                    self.assertEqual(run(*native, "--explain-unsupported"),
                                     (3, "", f"UNSUPPORTED\nmain.py:{site}\n"))
                    return  # Malformed source: no mypy parity claim.
            else:
                self.assertEqual(run(*native), (status, expected, "SUPPORTED\n"))
            if os.getenv("VERIFY_MYPY") == "1":
                Path(tmp, "empty.ini").write_text("[mypy]\n")
                result = run(MYPY, *FLAGS)
                if oracle_code:
                    self.assertEqual((result[0], result[2]), (1, ""))
                    self.assertIn(f"[{oracle_code}]", result[1])
                else:
                    self.assertEqual(result, (status, expected, ""))

    def test_print_options(self):
        self.check('''def emit(text: str, end: str | None, flag: bool) -> None:
    print()
    print(end=end, flush=flag)
    print(text, 2, True, None, sep=None, end="", file=None, flush=False)
    print(
        f"{text:>10}", "done", sep=":", flush=True,
    )
''')
        self.check('''def format_number(n: int) -> str:
    return "num"
print("value", format_number("oops"), end="", flush=True)
''', '''main.py:3:30: error: Argument 1 to "format_number" has incompatible type "str"; expected "int"  [arg-type]
''')

    def test_shadowed_print(self):
        self.check('''def print(value: int, end: int) -> str:
    return "ok"
reveal_type(print(1, end=2))
print(1, end="x")
''', '''main.py:3:13: note: Revealed type is "str"
main.py:4:14: error: Argument "end" to "print" has incompatible type "str"; expected "int"  [arg-type]
''')

    def test_print_overload_errors(self):
        for call, types in [
            ("print(flush=1)", 'type "int"'),
            ('print("x", end=2)', 'types "str", "int"'),
            ("print(1, 2, sep=False)", 'types "int", "int", "bool"'),
            ("print(unknown=True)", 'type "bool"'),
        ]:
            with self.subTest(call=call):
                self.check(call + "\n", f'''main.py:1:1: error: No overload variant of "print" matches argument {types}  [call-overload]
main.py:1:1: note: Possible overload variants:
main.py:1:1: note:     def print(*values: object, sep: str | None = ..., end: str | None = ..., file: SupportsWrite[str] | None = ..., flush: Literal[False] = ...) -> None
main.py:1:1: note:     def print(*values: object, sep: str | None = ..., end: str | None = ..., file: _SupportsWriteAndFlush[str] | None = ..., flush: bool) -> None
''')

    def test_print_refuses_atomically(self):
        prefix = "reveal_type(1)\n"
        note = 'main.py:1:13: note: Revealed type is "Literal[1]?"\n'
        self.check(prefix + 'print(*[1], end="")\n', note, unsupported=True)
        for call, code in [
            ('print(1, file="bad")', "call-overload"),
            ('print(end="", end="")', "call-overload"),
            ('print(**{"end": ""})', "call-overload"),
            ('def f(print: int) -> None:\n    print(end="")', "operator"),
        ]:
            with self.subTest(call=call):
                self.check(prefix + call + "\n", unsupported=True, oracle_code=code)

    def test_ord_hex(self):
        self.check('''def f(s: str, b: bytes, n: int) -> str:
    reveal_type(ord(b))
    reveal_type(hex(True))
    reveal_type(hex(ord(s)))
    hex(s)
    return hex(ord(n))
''', 'main.py:2:17: note: Revealed type is "int"\n'
            'main.py:3:17: note: Revealed type is "str"\n'
            'main.py:4:17: note: Revealed type is "str"\n'
            'main.py:5:9: error: Argument 1 to "hex" has incompatible type "str"; expected "SupportsIndex"  [arg-type]\n'
            'main.py:6:20: error: Argument 1 to "ord" has incompatible type "int"; expected "str | bytes | bytearray"  [arg-type]\n')
        self.check('''from typing import Callable
def f(ord: Callable[[int], str], hex: Callable[[str], bool]) -> bool:
    return hex(ord(1))
''')
        self.check('''def ord(n: int) -> str:
    return "a"
def hex(s: str) -> bool:
    return True
x: bool = hex(ord(1))
''')
        self.check('reveal_type(ord("x"))\nord(bytearray())\n',
                   'main.py:1:13: note: Revealed type is "int"\n', unsupported=True)
        for expr in ('ord()', 'hex(1, 2)', 'ord(c="a")', 'hex(number=1)'):
            with self.subTest(expr=expr):
                self.check(f'reveal_type(hex(ord("x")))\nord(1)\n{expr}\n',
                           unsupported=True, oracle_code="call-arg")

    def test_substring_joins(self):
        self.check('''def pick(s: str, t: str, n: int) -> str:
    reveal_type(t in s and not ("a" in t or "x" not in s))
    reveal_type(s if t not in s else n)
    reveal_type("yes" if t in s or s in t else "no")
    if t not in s and not s in t:
        return s
    return s if t in s else n
''', 'main.py:2:17: note: Revealed type is "bool"\n'
            'main.py:3:17: note: Revealed type is "str | int"\n'
            'main.py:4:17: note: Revealed type is "Literal[\'yes\']? | Literal[\'no\']?"\n'
            'main.py:7:12: error: Incompatible return value type (got "str | int", expected "str")  [return-value]\n')

    def test_substring_errors(self):
        self.check('''def bad(s: str, n: int) -> str:
    reveal_type(n not in s)
    reveal_type(not n in s)
    return 1 if n in s or s not in n else s
''', 'main.py:2:17: error: Unsupported operand types for in ("int" and "str")  [operator]\n'
            'main.py:2:17: note: Revealed type is "bool"\n'
            'main.py:3:17: note: Revealed type is "bool"\n'
            'main.py:3:21: error: Unsupported operand types for in ("int" and "str")  [operator]\n'
            'main.py:4:12: error: Incompatible return value type (got "int | str", expected "str")  [return-value]\n'
            'main.py:4:17: error: Unsupported operand types for in ("int" and "str")  [operator]\n'
            'main.py:4:27: error: Unsupported right operand type for in ("int")  [operator]\n')

    def test_substring_branch_sites(self):
        self.check('''def f(s: str, n: int) -> str:
    if n in s and s not in n:
        return 4
    return s.lower(1) if not ("a" in s or s not in "xyz") else s.upper(2)
''', 'main.py:2:8: error: Unsupported operand types for in ("int" and "str")  [operator]\n'
            'main.py:2:19: error: Unsupported right operand type for in ("int")  [operator]\n'
            'main.py:3:16: error: Incompatible return value type (got "int", expected "str")  [return-value]\n'
            'main.py:4:12: error: Too many arguments for "lower" of "str"  [call-arg]\n'
            'main.py:4:64: error: Too many arguments for "upper" of "str"  [call-arg]\n')

    def test_substring_refusal(self):
        for expr in ('s in [s]', 's in s in s', 's in s or s'):
            with self.subTest(expr=expr):
                self.check(f'def f(s: str) -> None:\n    reveal_type(s in s)\n    {expr}\n',
                           'main.py:2:17: note: Revealed type is "bool"\n', unsupported=True)

    def test_guarded_replacement(self):
        self.check('''def normalize(text: str, *, enabled: bool) -> str:
    change = enabled and ":" in text
    if change:
        prefix = "new"
        text = text.replace(":", "-",)
    else:
        prefix = "old"
    reveal_type(change)
    return prefix + text
''', 'main.py:8:17: note: Revealed type is "bool"\n')

    def test_replacement_types(self):
        self.check('''def edit(s: str, n: int, flag: bool) -> str:
    change = flag and n in s
    reveal_type(s.replace(1, n))
    return s.replace(n, "z")
''', 'main.py:2:23: error: Unsupported operand types for in ("int" and "str")  [operator]\n'
            'main.py:3:17: note: Revealed type is "str"\n'
            'main.py:3:27: error: Argument 1 to "replace" of "str" has incompatible type "int"; expected "str"  [arg-type]\n'
            'main.py:3:30: error: Argument 2 to "replace" of "str" has incompatible type "int"; expected "str"  [arg-type]\n'
            'main.py:4:22: error: Argument 1 to "replace" of "str" has incompatible type "int"; expected "str"  [arg-type]\n')

    def test_replacement_atomic_refusal(self):
        prefix = "def f(s: str, flag: bool) -> None:\n    bad: int = s\n"
        error = 'main.py:2:16: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
        self.check(prefix, error)
        for tail in ('if flag:\n        s = s.replace("x", "y", 2)',
                     'if flag:\n        s = "other"',
                     'out = s.replace(*("x", "y"))',
                     'out = flag and s', 'out = flag and flag',
                     'out = flag if flag and "x" in s else s'):
            with self.subTest(tail=tail):
                self.check(prefix + "    " + tail + "\n", error, unsupported=True)

    def test_rjust_chain(self):
        self.check('''def render(s: str, n: int, fill: str) -> str:
    reveal_type(s.upper()[2:])
    reveal_type(s.rjust(n))
    reveal_type("abc".rjust(True, fill).lower()[1:])
    return "prefix" + s.upper()[2:].rjust(4, "0")
''', ''.join(f'main.py:{line}:17: note: Revealed type is "str"\n' for line in range(2, 5)))

    def test_rjust_errors(self):
        self.check('''def bad(s: str, n: int) -> int:
    s.rjust()
    s.rjust(s, n, s)
    return s[2:].rjust(n, s)
''', 'main.py:2:5: error: Too few arguments for "rjust" of "str"  [call-arg]\n'
            'main.py:3:5: error: Too many arguments for "rjust" of "str"  [call-arg]\n'
            'main.py:3:13: error: Argument 1 to "rjust" of "str" has incompatible type "str"; expected "SupportsIndex"  [arg-type]\n'
            'main.py:3:16: error: Argument 2 to "rjust" of "str" has incompatible type "int"; expected "str"  [arg-type]\n'
            'main.py:4:12: error: Incompatible return value type (got "str", expected "int")  [return-value]\n')

    def test_rjust_receiver(self):
        self.check('''class Label:
    def rjust(self, s: str) -> int: return 1
def f(label: Label) -> int:
    return label.rjust("ok")
''')
        self.check('def f(b: bytes) -> bytes: return b.rjust(3)\n', unsupported=True)
        self.check('def f(s: str) -> str: return s.rjust(width=3)\n',
                   unsupported=True, oracle_code="call-arg")

    def test_rjust_atomic_refusal(self):
        prefix = '''class Width:
    pass
def f(s: str, w: Width) -> None:
    reveal_type(s[2:].rjust(4))
    s.rjust("bad")
'''
        expected = ('main.py:4:17: note: Revealed type is "str"\n'
                    'main.py:5:13: error: Argument 1 to "rjust" of "str" has incompatible type "str"; expected "SupportsIndex"  [arg-type]\n')
        self.check(prefix, expected)
        self.check(prefix + '    s.rjust(w)\n', expected +
                   'main.py:6:13: error: Argument 1 to "rjust" of "str" has incompatible type "Width"; expected "SupportsIndex"  [arg-type]\n',
                   unsupported=True)

    def test_case_chain(self):
        self.check('''def fold(s: str) -> str:
    reveal_type("MiX".lower())
    reveal_type((s + "X").upper()[1:].casefold())
    return s.title().swapcase().capitalize()
''', 'main.py:2:17: note: Revealed type is "str"\n'
            'main.py:3:17: note: Revealed type is "str"\n')
        self.check('''def normalize(obj: object) -> str:
    text = str(obj).lower()
    return text
''')

    def test_case_arguments_and_result(self):
        self.check('''def bad(s: str) -> int:
    reveal_type(s.lower(1, 2).upper())
    s.title(locale="de")
    return s.casefold().swapcase(1)
''', 'main.py:2:17: error: Too many arguments for "lower" of "str"  [call-arg]\n'
            'main.py:2:17: note: Revealed type is "str"\n'
            'main.py:3:5: error: Unexpected keyword argument "locale" for "title" of "str"  [call-arg]\n'
            'main.py:4:12: error: Too many arguments for "swapcase" of "str"  [call-arg]\n'
            'main.py:4:12: error: Incompatible return value type (got "str", expected "int")  [return-value]\n')

    def test_case_receiver(self):
        self.check('''class Label:
    def lower(self, count: int) -> int: return count
def f(label: Label) -> int:
    reveal_type(label.lower(1))
    return label.lower("bad")
''', 'main.py:4:17: note: Revealed type is "int"\n'
            'main.py:5:24: error: Argument 1 to "lower" of "Label" has incompatible type "str"; expected "int"  [arg-type]\n')
        self.check('def f(b: bytes) -> bytes: return b.lower()\n', unsupported=True)
        self.check('def f(n: int) -> str: return n.lower()\n',
                   unsupported=True, oracle_code="attr-defined")

    def test_case_atomic_refusal(self):
        prefix = 's = "X"\nreveal_type(s.lower())\nx: int = s.upper()\n'
        expected = ('main.py:2:13: note: Revealed type is "str"\n'
                    'main.py:3:10: error: Incompatible types in assignment '
                    '(expression has type "str", variable has type "int")  [assignment]\n')
        self.check(prefix, expected)
        self.check(prefix + 's.casefold().strip()\n', expected, unsupported=True)

    def test_string_reads(self):
        self.check('''def pick(s: str, n: int, end: int | None, flag: bool) -> str:
    s[0]
    s[1:end]
    reveal_type(s[n])
    reveal_type(s[-1])
    reveal_type(s[flag])
    reveal_type(s[::-1][:])
    reveal_type(s[None:end:n])
    reveal_type("abc"[1:])
    return (s + "!")[n + 1:]

reveal_type(pick("abc", 1, None, False)[0])
''', ''.join(f'main.py:{line}:17: note: Revealed type is "str"\n' for line in range(4, 10))
            + 'main.py:12:13: note: Revealed type is "str"\n')

    def test_string_index_locations(self):
        def index(site, actual):
            return (f'main.py:{site}: error: Invalid index type "{actual}" for "str"; '
                    'expected type "SupportsIndex | slice[SupportsIndex | None, '
                    'SupportsIndex | None, SupportsIndex | None]"  [index]\n')

        def bound(site):
            return f'main.py:{site}: error: Slice index must be an integer, SupportsIndex or None  [misc]\n'

        self.check('''def bad(s: str, key: str, n: int | None) -> int:
    s[key]
    s[None]
    s[n]
    reveal_type(s[1.5])
    s[key:2]
    s[:key]
    s[1:2:key]
    s[
        1:
        key:
        3.0
    ]
    s[s[key]]
    s[key:key:key]
    return s[0]
''', index("2:7", "str") + index("3:7", "None") + index("4:7", "int | None")
            + 'main.py:5:17: note: Revealed type is "str"\n' + index("5:19", "float")
            + bound("6:7") + index("6:7", "slice[str, int, None]")
            + index("7:7", "slice[None, str, None]") + bound("7:8")
            + index("8:7", "slice[int, int, str]") + bound("8:11")
            + index("10:9", "slice[int, str, float]") + bound("11:9") + bound("12:9")
            + index("14:7", "str") + bound("15:7") + index("15:7", "slice[str, str, str]")
            + 'main.py:16:12: error: Incompatible return value type (got "str", expected "int")  [return-value]\n')

    def test_string_subscript_atomic_fallback(self):
        prefix = 's = "hi"\nreveal_type(s[0])\n'
        for tail, col in [("s[]", 7), ("s[1:2:3:4]", 12)]:
            with self.subTest(tail=tail):
                self.check(prefix + "x = " + tail, unsupported=True,
                           site=f"3:{col}: unsupported expression")
        self.check(prefix + "s[0, 1]", unsupported=True, oracle_code="index")
        self.check(prefix + 's[0] = "x"', unsupported=True, oracle_code="index")

    def test_tomli_w_shapes(self):
        self.check(r'''
escapes: dict[str, str] = {
    "\u0008": "\\b", "\u000A": "\\n", "\u000C": "\\f",
    "\u000D": "\\r", "\u0022": '\\"', "\u005C": "\\\\",
}
result: str = '"""\n'
def message() -> str:
    return """line
# type: ignore ] )
end"""
reveal_type(result)
reveal_type(message())
''', 'main.py:11:13: note: Revealed type is "str"\n'
     'main.py:12:13: note: Revealed type is "str"\n')

    def test_tuple_format_fields(self):
        self.check('''from typing import Any
def render(s: str, dims: tuple[int, str], sizes: tuple[int, ...], loose: tuple[Any, ...]) -> str:
    reveal_type(f"{s:>{dims[0]}} {dims[1]:>{sizes[12]}}")
    return f"{s:{loose[1]-len(s)}.3g}"
def bad(s: str, dims: tuple[int, str], n: int) -> str:
    a = f"{s:>{dims[2]}}"
    b = f"{s:{dims[1]-len(n)}.3g}"
    c = f"{dims[5]:>{dims[3]}}"
    return f"{s:{dims[4]-len(s)}.3g}"
''', '''main.py:3:17: note: Revealed type is "str"
main.py:6:15: error: Tuple index out of range  [misc]
main.py:7:14: error: Unsupported operand types for - ("str" and "int")  [operator]
main.py:7:27: error: Argument 1 to "len" has incompatible type "int"; expected "Sized"  [arg-type]
main.py:8:11: error: Tuple index out of range  [misc]
main.py:9:18: error: Tuple index out of range  [misc]
''')
        self.check('''def table(labels: tuple[str, str], widths: tuple[int, int]) -> str:
    return f"{labels[0]:>{widths[0]}} | {labels[1]:>{widths[1]}}"
''')
        self.check('''def show(widths: tuple[int, bytes], s: str) -> str:
    reveal_type(f"{s:>{widths[0]}}")
    return f"{s:>{widths[1]}}"
''', oracle_code="str-bytes-safe", unsupported=True)

    def test_format_fields(self):
        self.check(r'''
def show(name: str, widths: list[int], elapsed: float) -> str:
    suffix = " s"
    header = f"{name:>{widths[0]}} | {name}"
    value = f"{elapsed:{widths[1]-len(suffix)}.3g}{suffix}"
    percent = f"{elapsed:.2%}"
    return F"""\
[table]
{{ {name} = 0 }}
{header:>{widths[0]}} {value} {percent}
"""
names: list[str] = ["a"]
width = 8
text: str = f"{names[0]:>{width}}"
reveal_type(text)
''', 'main.py:15:13: note: Revealed type is "str"\n')

    def test_field_locations_and_types(self):
        self.check('''n = 1
s = "text"
xs: list[int] = [1]
bad: int = f"""é{missing}
{{raw}} {missing} {n:>{width}}
{s:>{unknown[0]}}"""
a = f"{n:>{n[0]}}"
b = f"{n:{xs[1]-len(n)}.3g}"
c = f"{n:{s[0]-len(absent)}.3g}"
d = f"{n:{bad_width[1]-len(s)}.3g}"
e = f"{outer:>{inner}}"
reveal_type(f"""{n}
{s}""")
''', '''main.py:4:12: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:4:18: error: Name "missing" is not defined  [name-defined]
main.py:5:9: error: Name "missing" is not defined  [name-defined]
main.py:5:23: error: Name "width" is not defined  [name-defined]
main.py:6:6: error: Name "unknown" is not defined  [name-defined]
main.py:7:11: error: Value of type "int" is not indexable  [index]
main.py:8:21: error: Argument 1 to "len" has incompatible type "int"; expected "Sized"  [arg-type]
main.py:9:10: error: Unsupported operand types for - ("str" and "int")  [operator]
main.py:9:20: error: Name "absent" is not defined  [name-defined]
main.py:10:11: error: Name "bad_width" is not defined  [name-defined]
main.py:11:7: error: Name "outer" is not defined  [name-defined]
main.py:11:15: error: Name "inner" is not defined  [name-defined]
main.py:12:13: note: Revealed type is "str"
''')

    def test_resolved_field_calls(self):
        functions = '''def format_key_part(k: str) -> str: return k
def format_literal(v: int, ctx: str) -> str: return ctx
'''
        self.check(functions + r'''def render(k: str, v: int, ctx: str) -> str:
    return f"{format_key_part(k)} = {format_literal(v, ctx)}\n"
reveal_type(render("key", 1, "ctx"))
''', 'main.py:5:13: note: Revealed type is "str"\n')
        self.check(functions + '''k = 1
v = "v"
ctx = 1
a = f"{format_key_part(k)} = {format_literal(v, ctx)}"
b = f"{format_literal(v)}"
c = f"{format_literal(missing, v)}"
d = f"{format_key_part(k, v)}"
e = f"{k:>{format_key_part(k)}}"
''', '''main.py:6:24: error: Argument 1 to "format_key_part" has incompatible type "int"; expected "str"  [arg-type]
main.py:6:46: error: Argument 1 to "format_literal" has incompatible type "str"; expected "int"  [arg-type]
main.py:6:49: error: Argument 2 to "format_literal" has incompatible type "int"; expected "str"  [arg-type]
main.py:7:7: error: Missing positional argument "ctx" in call to "format_literal"  [call-arg]
main.py:7:23: error: Argument 1 to "format_literal" has incompatible type "str"; expected "int"  [arg-type]
main.py:8:23: error: Name "missing" is not defined  [name-defined]
main.py:9:7: error: Too many arguments for "format_key_part"  [call-arg]
main.py:9:24: error: Argument 1 to "format_key_part" has incompatible type "int"; expected "str"  [arg-type]
main.py:10:28: error: Argument 1 to "format_key_part" has incompatible type "int"; expected "str"  [arg-type]
''')

    def test_type_metadata(self):
        self.check('''def show(obj: object) -> str:
    return f"Object of type '{type(obj).__qualname__}' is not TOML serializable"
def label(x: int | None) -> str:
    return type(x).__name__
x = "text"
name: str = type(x).__module__
reveal_type(type(1).__qualname__)
reveal_type(type(None).__module__)
reveal_type(f"{type(x).__name__:>{type(x).__qualname__}}")
''', ''.join(f'main.py:{row}:13: note: Revealed type is "str"\n' for row in (7, 8, 9)))

    def test_type_operands_and_results(self):
        self.check('''def typed(n: int) -> int: return n
def wrong(n: int) -> int:
    return type(n).__name__
x = "text"
a: int = type(x).__module__
b = typed(type(x).__name__)
c = type(typed(x)).__name__
d = type(absent).__qualname__
e = f"""é
{type(missing).__qualname__}"""
''', '''main.py:3:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:5:10: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:6:11: error: Argument 1 to "typed" has incompatible type "str"; expected "int"  [arg-type]
main.py:7:16: error: Argument 1 to "typed" has incompatible type "str"; expected "int"  [arg-type]
main.py:8:10: error: Name "absent" is not defined  [name-defined]
main.py:10:7: error: Name "missing" is not defined  [name-defined]
''')

    def test_type_metadata_fails_closed(self):
        self.check("n = 1\nx = type(object=n).__name__\n",
                   unsupported=True, oracle_code="call-overload")
        self.check("def nothing() -> None: pass\nx = type(nothing()).__name__\n",
                   unsupported=True, oracle_code="func-returns-value")
        for expr, code in [
            ("type(n).bogus", "attr-defined"),
            ("type().__name__", "call-overload"),
            ("type(n, n).__name__", "call-overload"),
        ]:
            for value in (expr, 'f"{' + expr + '}"'):
                with self.subTest(value=value):
                    self.check(f"n = 1\nx = {value}\n", unsupported=True, oracle_code=code)
        for value in ("type(n).__qualname__", 'f"{type(n).__qualname__}"'):
            for prefix, code in [
                ("type = 1\nx = ", "operator"),
                ("def type(x: int) -> str: return ''\nx = ", "attr-defined"),
                ("def f(type: int) -> str: return ", "operator"),
            ]:
                with self.subTest(value=value, prefix=prefix):
                    self.check(f"n = 1\n{prefix}{value}\n", unsupported=True, oracle_code=code)
        self.check("n = 1\ndef f() -> str:\n    x = type(n).__name__\n"
                   "    type = 1\n    return x\n", unsupported=True, oracle_code="used-before-def")
        self.check("def type(x: int) -> str: return ''\nn = 1\n"
                   "s: str = type(n)\nt = f'{type(n)}'\n")

    def test_metadata_publication(self):
        prefix = 'n = 1\nreveal_type(type(n).__name__)\nx = f"{type(missing).__qualname__}"\n'
        expected = ('main.py:2:13: note: Revealed type is "str"\n'
                    'main.py:3:13: error: Name "missing" is not defined  [name-defined]\n')
        self.check(prefix, expected)
        self.check(prefix + "int(1)\n", expected, unsupported=True)

    def test_instance_members(self):
        self.check('''class Card:
    def __init__(self, name: str) -> None:
        local = name
        self.caption: str = local
        self.size: int = 10
        self.text: str = f"{self.caption:>{self.size}}"
def render(card: Card) -> str:
    return card.text
value: str = render(Card("hello"))
''')
        self.check('''class Label:
    title: str
    def __init__(this, width: int) -> None:
        this.width = width
        this.title = "title"
        this.code: int = "bad"

class Child(Label): pass
def take(n: int) -> None: pass
def render(label: Child) -> int:
    reveal_type(label.title)
    reveal_type(label.width)
    take(label.title)
    return label.title
item = Child(4)
out: int = f"{item.title:>{item.width}}"
''', ('main.py:6:26: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'
      'main.py:11:17: note: Revealed type is "str"\n'
      'main.py:12:17: note: Revealed type is "int"\n'
      'main.py:13:10: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]\n'
      'main.py:14:12: error: Incompatible return value type (got "str", expected "int")  [return-value]\n'
      'main.py:16:12: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]\n'))
        self.check('''class Label:
    title: str
def show(label: Label, text: str) -> str:
    return f"{text:>{label.title-len(text)}}"
''', 'main.py:4:21: error: Unsupported operand types for - ("str" and "int")  [operator]\n')

    def test_unresolved_instance_members_are_atomic(self):
        prefix = 'class Tag:\n    name: str\nt = Tag()\nreveal_type(t.name)\nbad: int = t.name\n'
        for read in ("t.missing", 'f"{t.missing}"', 'f"{t:>{t.missing}}"'):
            with self.subTest(read=read):
                self.check(prefix + "x = " + read, unsupported=True, oracle_code="attr-defined")
        read = '\nt = Tag()\nx = f"{t.name}"'
        self.check("class Tag:\n    name: str\n    name: int" + read, unsupported=True, oracle_code="no-redef")
        self.check("class Base:\n    name: str\nclass Tag(Base):\n    name: int" + read,
                   'main.py:4:5: error: Incompatible types in assignment (expression has type "int", '
                   'base class "Base" defined the type as "str")  [assignment]\n')
        for read in ("t.name", 'f"{t.name}"'):
            self.check('from typing import Any\ndef show(t: Any) -> str: return ' + read, unsupported=True)
        self.check('reveal_type(1)\nx = f"""first\n{n:>{n.x}}"""', unsupported=True, oracle_code="name-defined")
        self.check('''class Rebound:
    def __init__(self, source: object) -> None:
        source = 1
        self.field = source
''', unsupported=True)
        self.check('class Bad:\n    def __init__(self) -> None:\n        self.n: int = int(1)', unsupported=True)

    def test_reject_unchecked_fields(self):
        for field in ("{n:>{}}", "{n:{n}", "{n:{n:{n}}}", "{n:unknown}", "{n:.g}",
                      "{n:>{n[01]}}", "{n:{n-len(s, n)}}", "{n:{n-other(s)}}",
                      "{n:>{n.x.y}}", "{n:>{n()()}}", "{n:>{n[i]}}", "{n:\n>2}",
                      "{f(g(n))}", "{f(n=1)}", "{f(n,,s)}", "{type(n).__name__.upper()}"):
            with self.subTest(field=field):
                self.check('reveal_type(1)\nx = f"""first\n' + field + '"""\n',
                           unsupported=True, site="3:1: unsupported f-string")

    def test_decoded_reveals(self):
        for spelling, value in [
            (r'''"\a\b\t\n\v\f\r\\\"'"''', "\a\b\t\n\v\f\r\\\"'"),
            (r"'\x00\u0022\U0000005C\x7f'", '\0"\\\x7f'),
            (r"'it\'s'", "it's"),
            ('"""a\n\\"""b"""', 'a\n"""b'),
            ("'''a\n\né'''", "a\n\né"),
            ('"""\\\n[table]\n"""', "[table]\n"),
            ("'''a\\\\\nb'''", "a\\\nb"),
            ("''''''", ""),
        ]:
            with self.subTest(spelling=spelling):
                self.check(f"reveal_type({spelling})\n",
                           f'main.py:1:13: note: Revealed type is "Literal[{value!r}]?"\n')

    def test_values_and_following_code_are_checked(self):
        self.check(
            "def take(x: int, y: str) -> None: pass\n"
            "take('''# type: ignore\né''', 1)\n"
            "def wrong() -> int:\n    return \"\\t\"\n"
            "x: int = \"\"\"a\nb\"\"\"\n"
            "y: int = '\\u000A'\n",
            'main.py:2:6: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]\n'
            'main.py:3:8: error: Argument 2 to "take" has incompatible type "int"; expected "str"  [arg-type]\n'
            'main.py:5:12: error: Incompatible return value type (got "str", expected "int")  [return-value]\n'
            + "".join(f'main.py:{row}:10: error: Incompatible types in assignment '
                      '(expression has type "str", variable has type "int")  [assignment]\n'
                      for row in (6, 8)),
        )

    def test_closing_line_ignore(self):
        self.check("x: int = '''a\nb''' # type: ignore[assignment]\n"
                   "xs: list[int] = ['''a\nb'''] # type: ignore[list-item]\n")

    def test_literal_runs(self):
        self.check(r'''"""one""" """two"""
reveal_type('a'"b" "" '\x63')
reveal_type("a"  # comment
            """é
b""" '\n')
reveal_type("a" \
            'b')
reveal_type("a" "b" + "c")
reveal_type("a" "b" * 2)
reveal_type("" "")
x: int = ("a"
          "b") # type: ignore[assignment]
xs: list[str] = ["a" "b", "c"]
ys: dict[str, str] = {"a" "b": "c" "d"}
''', r'''main.py:2:13: note: Revealed type is "Literal['abc']?"
main.py:3:13: note: Revealed type is "Literal['aé\nb\n']?"
main.py:6:13: note: Revealed type is "Literal['ab']?"
main.py:8:13: note: Revealed type is "str"
main.py:9:13: note: Revealed type is "str"
main.py:10:13: note: Revealed type is "Literal['']?"
''')

    def test_mixed_run_diagnostics(self):
        self.check(r'''def take(n: int, flag: bool) -> None: pass
def wrong() -> int:
    return "a" "b"
take("é" f"{absent}" f"{absent}", 3)
bad: int = ("a"
            f"{lost}"
            f"{lost:>{width}}")
reveal_type(f"{unknown}" "tail")
reveal_type("a" f"{bad}" "b")
def label(n: int) -> str: return "ok"
s = "oops"
text = f"{bad}" " = " f"{label(s)}" "!"
''', r'''main.py:3:12: error: Incompatible return value type (got "str", expected "int")  [return-value]
main.py:4:6: error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]
main.py:4:13: error: Name "absent" is not defined  [name-defined]
main.py:4:36: error: Argument 2 to "take" has incompatible type "int"; expected "bool"  [arg-type]
main.py:5:13: error: Incompatible types in assignment (expression has type "str", variable has type "int")  [assignment]
main.py:6:15: error: Name "lost" is not defined  [name-defined]
main.py:7:15: error: Name "lost" is not defined  [name-defined]
main.py:7:22: error: Name "width" is not defined  [name-defined]
main.py:8:13: note: Revealed type is "str"
main.py:8:15: error: Name "unknown" is not defined  [name-defined]
main.py:9:13: note: Revealed type is "str"
main.py:12:32: error: Argument 1 to "label" has incompatible type "str"; expected "int"  [arg-type]
''')

    def test_unchecked_suffix_discards_run_and_prior_output(self):
        for suffix in ('f"{n.upper()}"', 'f"{n=!r}"', 'r"raw"', 'int(1)', '\n"separate"'):
            with self.subTest(suffix=suffix):
                self.check('n = "name"\nreveal_type(n)\nx = f"{n}" "tail" ' + suffix,
                           'main.py:2:13: note: Revealed type is "str"\n', unsupported=True,
                           site="3:19: unexpected trailing tokens" if suffix == "int(1)" else None)
        self.check('reveal_type(1)\nx = "head" f"{missing}" f"{n=!r}"',
                   unsupported=True, site="2:27: unsupported f-string")

    def test_valid_but_unsupported(self):
        for literal in [r"r'\n'", "f'''{1}'''", "b'x'", "'a' r'b'", r"'\101'",
                        r"'\N{SPACE}'", r"'\u2603'", "'a\\\nb'"]:
            with self.subTest(literal=literal):
                self.check(f"reveal_type(1)\nx = {literal}\n",
                           'main.py:1:13: note: Revealed type is "Literal[1]?"\n',
                           unsupported=True)

    def test_malformed_or_unsupported_discards_output(self):
        for literal, site in [
            ("'''a\nb", "2:5: unterminated triple-quoted string"),
            ("'a", "2:7: unterminated string"),
            ("'a\\", "2:7: unsupported string escape"),
            ("'''a\nb\\x0'''", "3:2: unsupported string escape"),
            (r"'\u00X8'", "2:6: unsupported string escape"),
            (r"'\UFFFFFFFF'", "2:6: unsupported string escape"),
            (r"'\q'", "2:6: unsupported string escape"),
            ("'''a\n\0'''", "3:1: null byte"),
            ("'''a\nb''' @", "3:6: unsupported token '@'"),
        ]:
            with self.subTest(literal=literal):
                self.check(f"reveal_type(1)\nx = {literal}", unsupported=True, site=site)


if __name__ == "__main__":
    unittest.main()
