"""Offline checks; set VERIFY_MYPY=1 with mypy 1.20.2 to replay the oracle."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT

CHECK = ("--check-untyped-defs",)
API = "def take(n: int) -> None: pass\n"
ERROR = 'error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]\n'


class UntypedBodies(unittest.TestCase):
    def test_return_filters_in_provider(self):
        api = """from typing import Any
def take(x: Any) -> int:
    return x  # type: ignore[no-any-return]
"""
        flags = ("--warn-return-any",)
        self.project("take(1)", flags, "", dependency=api)
        self.project("take(1)", flags,
                     'api.py:3:5: error: Returning Any from function declared to return "int"  [no-any-return]\n'
                     'api.py:3:5: note: Error code "no-any-return" not covered by "type: ignore" comment\n',
                     dependency=api.replace("no-any-return", "return-value"))
        self.project("take(1)", flags,
                     'api.py:3:12: error: Incompatible return value type (got "str", expected "int")  [return-value]\n'
                     'api.py:3:12: note: Error code "return-value" not covered by "type: ignore" comment\n',
                     dependency=api.replace("return x", 'return "wrong"'))
        self.project("take(1)", flags, None,
                     dependency=api.replace("return x", "reveal_type(x)\n    return int(1)"))

    def project(self, source, flags, expected, *, dependency=API, reference=None):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "api.py").write_text(dependency)
            Path(tmp, "main.py").write_text("from api import take\n" + source)

            def run(*args):
                result = subprocess.run(
                    [*args, *flags, "main.py"], cwd=tmp, env=ENV,
                    capture_output=True, text=True, timeout=15,
                )
                return result.returncode, result.stdout, result.stderr

            actual = run(ROOT.parent / "check", "--cli")
            if expected is None:
                self.assertEqual(actual, (3, "", "UNSUPPORTED\n"))
            else:
                self.assertEqual(actual, (int(": error:" in expected), expected, "SUPPORTED\n"))
                reference = expected
            if os.getenv("VERIFY_MYPY") == "1" and reference is not None:
                Path(tmp, "empty.ini").write_text("[mypy]\n")
                self.assertEqual(run(MYPY, *FLAGS), (int(": error:" in reference), reference, ""))

    def test_checked_reveal_ignores(self):
        start = "def f():\n    x: int = 1\n    reveal_type(x)  # type: ignore"
        for suffix in ("", "[misc]", "[assignment, misc]"):
            with self.subTest(suffix=suffix):
                self.project(start + suffix + "\n", CHECK, "")
        self.project(
            start + "[assignment]\n    take('bad')\n", CHECK,
            'main.py:4:17: note: Revealed type is "int"\n'
            'main.py:4:17: note: Error code "misc" not covered by "type: ignore" comment\n'
            "main.py:5:10: " + ERROR,
        )
        self.project(
            start + "\n    reveal_type(missing)  # type: ignore[name-defined]\n", CHECK,
            'main.py:5:17: note: Revealed type is "Any"\n'
            'main.py:5:17: note: Error code "misc" not covered by "type: ignore" comment\n',
        )
        self.project(
            "def f():\n    x: int = 1\n    reveal_type(reveal_type(x))  # type: ignore[assignment]\n",
            CHECK,
            'main.py:4:17: note: Revealed type is "int"\n'
            'main.py:4:17: note: Error code "misc" not covered by "type: ignore" comment\n',
        )
        self.project(start + "\n    int(1)\n", CHECK, None, reference="")

    def test_implicit_method_override(self):
        source = """class Base:
    def apply(this, value: int) -> None: pass
class Derived(Base):
    def apply(this, action, data):
        action()
"""
        expected = (
            'main.py:5:5: error: Signature of "apply" incompatible with supertype "Base"  [override]\n'
            'main.py:5:5: note:      Superclass:\n'
            'main.py:5:5: note:          def apply(this, value: int) -> None\n'
            'main.py:5:5: note:      Subclass:\n'
            'main.py:5:5: note:          def apply(this, action: Any, data: Any) -> Any\n'
        )
        self.project(source, (), "")
        self.project(source, CHECK, expected)
        typed = source.replace("data):", "data) -> None:")
        notes = expected.replace("-> Any", "-> None")
        self.project(typed, (), notes)
        self.project(typed.replace("action()", "int(1)"), (), None, reference=notes)
        self.project(typed.replace(", data)", ", data = 0)"), (), None, reference="")

    def test_implicit_returns(self):
        source = "def stop(): return\nclass Job:\n    def run(this, value): return\n"
        self.project(source, (), "")
        self.project(source, CHECK, None, reference="")
        self.project("def stop(): return\n", CHECK, "")
        base = "class Base:\n    def work(self, x): return\nclass A(Base):\n"
        typed = "    def work(self, x: int) -> str: return 1\n"
        error = 'main.py:5:43: error: Incompatible return value type (got "int", expected "str")  [return-value]\n'
        for flags in ((), CHECK):
            self.project(base + typed, flags, error)
        self.project(base + "    def work(this, y, z): return 'ok'\n", (), "")

    def test_implicit_return_refusals_are_atomic(self):
        start = "take('bad')\nclass Job:\n    def run(self):\n        "
        for body in ("return missing", "return missing()", "return f'{missing}'",
                     "return 1 + missing", "return\n        missing()", "return\nJob().run()"):
            with self.subTest(body=body):
                self.project(start + body + "\n", (), None)

    def test_implicit_override_call_inside_overload(self):
        source = """from typing import overload
@overload
def f(x: int) -> int: ...
@overload
def f(x: str) -> str: ...
def f(x: object) -> object: return x
class A:
    def run(self, x: int) -> None: pass
class B(A):
    def run(self, x, y): pass
b = B()
reveal_type(f(b.run(1)))
"""
        call = (
            'main.py:13:13: note: Revealed type is "int"\n'
            'main.py:13:15: error: Missing positional argument "y" in call to "run"{owner}  [call-arg]\n'
        )
        for flags in ((), CHECK):
            for param, typ in (("x", "Any"), ("x: int", "int")):
                override = (
                    'main.py:11:5: error: Signature of "run" incompatible with supertype "A"  [override]\n'
                    'main.py:11:5: note:      Superclass:\n'
                    'main.py:11:5: note:          def run(self, x: int) -> None\n'
                    'main.py:11:5: note:      Subclass:\n'
                    f'main.py:11:5: note:          def run(self, x: {typ}, y: Any) -> Any\n'
                )
                with self.subTest(flags=flags, param=param):
                    ref = override + call if flags or typ == "int" else call
                    owner = ' of "B"' if typ == "int" else ""
                    self.project(source.replace("x, y", f"{param}, y"), flags, None,
                                 reference=ref.format(owner=owner))

    def test_implicit_superclass_signature(self):
        self.project(
            "class Store:\n    def put(self, key, data): pass\n"
            "class Cache(Store):\n    def put(self, key: str) -> None: pass\n",
            (),
            'main.py:5:5: error: Signature of "put" incompatible with supertype "Store"  [override]\n'
            'main.py:5:5: note:      Superclass:\n'
            'main.py:5:5: note:          def put(self, key: Any, data: Any) -> Any\n'
            'main.py:5:5: note:      Subclass:\n'
            'main.py:5:5: note:          def put(self, key: str) -> None\n',
        )

    def test_assertion_shapes(self):
        # A module value substitutes for pytest's context manager result.
        source = (
            "import api as exc_info\n"
            "def test_call():\n"
            "    assert str(exc_info.value) == 'expected'\n"
            "    assert (\n        str(take(1))\n        == '1'\n    )\n"
            "    assert (take(1)) == take(n=1), str(take(2))\n"
        )
        api = "value: str = 'expected'\ndef take(n: int) -> int: return n\n"
        self.project(source, CHECK, "", dependency=api)
        self.project(source, (), None, dependency=api, reference="")
        self.project(source.replace("test_call():", "test_call() -> None:"), (), "", dependency=api)
        self.project(
            source.replace("test_call()", "test_call(exc_info: int)"), CHECK, None, dependency=api,
            reference='main.py:4:16: error: "int" has no attribute "value"  [attr-defined]\n',
        )

    def test_assertion_diagnostics(self):
        api = "def take(n: int) -> int: return n\n"
        self.project(
            "def test_call():\n"
            "    assert (\n"
            "        str(take('left'))\n"
            "        == str(take('right'))\n"
            "    ), str(take('message'))\n"
            "    take('after')\n"
            "    assert take('ignored') == 1  # type: ignore[arg-type]\n",
            CHECK, "".join(f"main.py:{pos}: " + ERROR for pos in ("4:18", "5:21", "6:17", "7:10")),
            dependency=api,
        )
        self.project(
            "def test_call() -> None:\n    assert take('bad')\n",
            (), "main.py:3:17: " + ERROR, dependency="def take(n: int) -> bool: return True\n",
        )

    def test_assertion_boundaries(self):
        for condition in (
            "x", "x == 1", "x is not None", "isinstance(x, int)", "False",
            "take(1) == 1 == 2", "take(1) = = 1", "take(1) == 1 and False",
            "take('bad') == unknown()", "take('bad') == 1, unknown()",
            "take(1) == 1, 2, 3", "(take(1) == 1, 'tuple')", "str(1, 2) == '1'",
            "take(1) == 1  # type: int", "take(1) == 1 extra",
        ):
            with self.subTest(condition=condition):
                self.project(
                    f"def test_call(x: int | None):\n    take('bad')\n    assert {condition}\n",
                    CHECK, None, dependency="def take(n: int) -> int: return n\n",
                )
        for condition in ("take(1)", "str(take(1)) == 'x'", "1 == 1, take(1)"):
            self.project(f"def test_call():\n    assert {condition}\n", CHECK, None)
        self.project(
            "def test_call(x: int | None):\n    assert x is not None\n    take(x)\n",
            CHECK, None, reference="",
        )

    def test_unchecked_local_notes(self):
        note = ("note: By default the bodies of untyped functions are not checked, "
                "consider using --check-untyped-defs  [annotation-unchecked]\n")
        self.project(
            "def f():\n    x: int = 'bad'\n    y = 0  # type: str\n    z: bool\n    reveal_type(x)\n",
            (),
            f"main.py:3:5: {note}main.py:4:5: {note}main.py:5:5: {note}"
            'main.py:6:17: note: Revealed type is "Any"\n'
            "main.py:6:17: note: 'reveal_type' always outputs 'Any' in unchecked functions\n",
        )

    def test_unchecked_direct_call_modes(self):
        start = "from typing import Any\ndef send(n: int) -> None: pass\n"
        for signature, flags in (("(x)", ()), ("(x)", CHECK), ("(x: Any)", ()), ("(x) -> Any", ())):
            with self.subTest(signature=signature, flags=flags):
                checked = flags or "Any" in signature
                self.project(
                    start + f"def f{signature}:\n    send('bad')\n    return 1\n", flags,
                    "main.py:5:10: " + ERROR.replace("take", "send") if checked else "",
                )

    def test_unchecked_scope_and_atomic_refusals(self):
        start = "def send(n: int) -> None: pass\n"
        for params, tail in (
            ("send", "send(1)"), ("int", "y: int"), ("reveal_type", "reveal_type(x)"),
            ("", "send(1)\n    send = 0"), ("", "y: int\n    int = 0"),
            ("", "x: int"), ("", "y: Missing"), ("", "x = 2"),
            ("", "reveal_type(y)\n    y = 1"), ("", "unknown()"),
            ("", "send(1) + 3"), ("", "send(f'{unknown}')"),
            ("", "y: int  # type: ignore"), ("", "return 1\n    unknown()"),
        ):
            with self.subTest(params=params, tail=tail):
                self.project(start + f"def f({params}):\n    x: str = 1\n    {tail}\n", (), None)

    def test_mode_matrix(self):
        for params in ("", "x", "x: int", "x, y: str"):
            for flags in ((), CHECK):
                for arg in ("1", "'bad'"):
                    with self.subTest(params=params, flags=flags, arg=arg):
                        source = f"def test_call({params}):\n    take({arg})\n"
                        if flags or ":" in params:
                            error = "main.py:3:10: " + ERROR if arg != "1" else ""
                            self.project(source, flags, error)
                        else:
                            # mypy skips the call; we decline to certify the body.
                            self.project(source, flags, None, reference="")

    def test_dependency_and_return_expression(self):
        dependency = API + "def helper():\n    return take('bad')\n"
        self.project("take(1)\n", CHECK, "api.py:3:17: " + ERROR, dependency=dependency)

    def test_keyword_rename_after_module_docstring_and_future(self):
        source = (
            "def test_call():\n"
            '    """Check the\n    public API."""\n'
            "    take(\n        1,\n        width=2,\n    )\n"
        )
        error = (
            'main.py:5:5: error: Unexpected keyword argument "width" for "take"  [call-arg]\n'
            'main.py:5:5: note: "take" defined in "api"\n'
        )
        for name, expected in (("width", ""), ("size", error)):
            dependency = (
                '"""Library\ninterface."""\n'
                "from __future__ import annotations\n"
                f"def take(n: int, /, *, {name}: int = 1) -> None: pass\n"
            )
            self.project(source, CHECK, expected, dependency=dependency)
            self.project(source, (), None, dependency=dependency, reference="")

    def test_signed_argument_locations(self):
        self.project(
            "def test_call():\n"
            "    take(-1)\n"
            "    take(n=+2)\n"
            "    take(-2.5)\n"
            "    take(n=+ 1.5)\n"
            "    take(n=-\n"
            "         3.5)\n"
            "    take(n=-4.5)  # type: ignore[arg-type]\n",
            CHECK,
            'main.py:5:10: error: Argument 1 to "take" has incompatible type "float"; expected "int"  [arg-type]\n'
            'main.py:6:12: error: Argument "n" to "take" has incompatible type "float"; expected "int"  [arg-type]\n'
            'main.py:7:12: error: Argument "n" to "take" has incompatible type "float"; expected "int"  [arg-type]\n',
        )

    def test_signed_reveals(self):
        self.project(
            "reveal_type(-1)\nreveal_type(+2)\nreveal_type(-0)\nreveal_type(-1.5)\n",
            CHECK,
            'main.py:2:13: note: Revealed type is "Literal[-1]?"\n'
            'main.py:3:13: note: Revealed type is "Literal[2]?"\n'
            'main.py:4:13: note: Revealed type is "Literal[0]?"\n'
            'main.py:5:13: note: Revealed type is "float"\n',
        )

    def test_signed_argument_boundaries(self):
        self.project(
            "n = 1\ntake(-n)\ntake(+True)\ntake(--1)\ntake(-(1))\ntake(1-2)\ntake(1--2)\n",
            CHECK, "",
        )
        for arg in ("1-", "-1()", "-01", "-1e2", "-"):
            with self.subTest(arg=arg):
                self.project(
                    f"n = 1\ntake(-1.5)\ntake({arg})\n", CHECK, None,
                )

    def test_dynamic_result_and_local_inference(self):
        self.project(
            "def helper():\n    return 'bad'\n"
            "def test_local():\n    take(helper())\n    value = 'bad'\n    take(value)\n",
            (*CHECK, "--warn-return-any"), "main.py:7:10: " + ERROR,
        )

    def test_unsupported_after_error_discards_output(self):
        for flags in ((), CHECK):
            for tail in ("take([])", "int(1)", "pass extra"):
                with self.subTest(flags=flags, tail=tail):
                    self.project(
                        f"take('bad')\ndef test_call():\n    take('bad')\n    {tail}\n",
                        flags, None,
                    )


if __name__ == "__main__":
    unittest.main()
