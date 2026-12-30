"""Native synchronous context managers; VERIFY_MYPY=1 replays mypy 1.20.2."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT


MANAGER = """class Session:
    def __enter__(self) -> str: return "open"
    def __exit__(self, kind: object, value: object, tb: object) -> None: pass
"""
API = MANAGER + """def start(key: int) -> Session: return Session()
def take(n: int) -> None: pass
"""
ERROR = 'error: Argument 1 to "take" has incompatible type "str"; expected "int"  [arg-type]\n'


class WithTests(unittest.TestCase):
    def project(self, source, expected, api=API, flags=(), stub=False):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "api.pyi" if stub else "api.py").write_text(api)
            Path(tmp, "main.py").write_text(source)
            Path(tmp, "empty.ini").write_text("[mypy]\n")

            def run(*args):
                result = subprocess.run(
                    [*args, *flags, "main.py"], cwd=tmp, env=ENV,
                    capture_output=True, text=True, timeout=15,
                )
                return result.returncode, result.stdout, result.stderr

            actual = run(ROOT.parent / "check", "--cli")
            if expected is None:
                self.assertEqual(actual, (3, "", "UNSUPPORTED\n"))
                return
            status = int(bool(expected))
            self.assertEqual(actual, (status, expected, "SUPPORTED\n"))
            if os.getenv("VERIFY_MYPY") == "1":
                self.assertEqual(run(MYPY, *FLAGS), (status, expected, ""))

    def test_checked_test_body(self):
        source = """import api
def test_call():
    with api.start(1) as result:
        api.take(result)
"""
        self.project(source, None)
        flags = ("--check-untyped-defs",)
        self.project(source, "main.py:4:18: " + ERROR, flags=flags)
        self.project(source.replace("take(result)", "take(1)"), "", flags=flags)

    def test_assertion_in_manager_suite(self):
        source = r'''import api
def run() -> None:
    with api.start(-1) as result:
        assert result == """open\n""", f"got {result}"
        api.take(result)
'''
        self.project(source, "main.py:5:18: " + ERROR)
        self.project(source + '        assert result == f"{result!r}"\n', "main.py:5:18: " + ERROR)
        self.project(source + '        assert result == f"{result=!r}"\n', None)

    def test_checked_header_and_nested_body(self):
        self.project(MANAGER + """from api import start, take
def run(manager: Session) -> None:
    with start("bad"):
        with manager as value:
            take(value)
""", "main.py:6:16: " + ERROR.replace('"take"', '"start"') + "main.py:8:18: " + ERROR)

    def test_enter_binding_survives_dedent(self):
        self.project("""from api import Session, take
with Session() as result:
    pass
take(result)
""", "main.py:4:6: " + ERROR)

    def test_typed_stub(self):
        stub = """class Resource:
    def __enter__(self) -> str: ...
    def __exit__(self, kind: object, value: object, tb: object) -> None: ...
def acquire() -> Resource: ...
"""
        self.project("""from api import acquire
def take(n: int) -> None: pass
with acquire() as item:
    take(item)
""", "main.py:4:10: " + ERROR, stub, stub=True)

    def test_nullable_exit_slots(self):
        stub = """class Session:
    def __enter__(self) -> str: ...
    def __exit__(self, t: type[BaseException] | None, v: BaseException | None, tb: object) -> None: ...
def take(n: int) -> None: ...
"""
        source = """from api import Session, take
with Session() as item:
    take(item)
"""
        for api in (stub, stub.replace("tb: object", "tb: object | None")):
            self.project(source, "main.py:3:10: " + ERROR, api, stub=True)
            self.project(source.replace("take(item)", "take(1)"), "", api, stub=True)
        for api in (
            stub.replace("type[BaseException]", "BaseException"),
            stub.replace("v: BaseException", "v: Exception"),
            stub.replace("tb: object", "tb: str | None"),
            stub.replace("tb: object", "tb: Missing | None"),
            stub.replace("t: type", "*, t: type"),
            stub.replace(" -> None: ...", " -> bool: ..."),
            stub.replace("type[BaseException]", "type[Exception]"),
            stub.replace("    def __enter__", "    type: str\n    def __enter__"),
            stub + "class BaseException: ...\n",
            stub + "class type: ...\n",
        ):
            with self.subTest(api=api):
                self.project("bad: str = 1\n" + source, None, api, stub=True)

    def test_manager_call_sites(self):
        source = """class Broken:
    def __enter__(self, token) -> None: pass
    def __exit__(self, kind, value) -> None: pass
class Empty: pass
with Broken(), Empty():
    pass
"""
        self.project(source, """main.py:5:6: error: Too few arguments for "__enter__" of "Broken"  [call-arg]
main.py:5:6: error: Too many arguments for "__exit__" of "Broken"  [call-arg]
main.py:5:16: error: "Empty" has no attribute "__enter__"  [attr-defined]
main.py:5:16: error: "Empty" has no attribute "__exit__"  [attr-defined]
""")
        self.project(source.replace("Broken(), Empty()", "Broken() as invalid"), None)
        self.project(source.replace("kind, value", "kind, value, tb, extra")
                     .replace("self, token", "self").replace(", Empty()", ""),
                     'main.py:5:6: error: Too few arguments for "__exit__" of "Broken"  [call-arg]\n')

    def test_duplicate_hooks_keep_first_column_per_line(self):
        source = """class CM:
    def __enter__(self, n: int) -> str: return 'ok'
    def __exit__(self, k, v, t) -> None: pass
with CM(), CM():
    pass
class Other: pass
with CM(), Other(), CM(), Other():
    pass
with Other(), CM():
    pass
"""
        self.project(source, """main.py:4:6: error: Too few arguments for "__enter__" of "CM"  [call-arg]
main.py:7:6: error: Too few arguments for "__enter__" of "CM"  [call-arg]
main.py:7:12: error: "Other" has no attribute "__enter__"  [attr-defined]
main.py:7:12: error: "Other" has no attribute "__exit__"  [attr-defined]
main.py:9:6: error: "Other" has no attribute "__enter__"  [attr-defined]
main.py:9:6: error: "Other" has no attribute "__exit__"  [attr-defined]
main.py:9:15: error: Too few arguments for "__enter__" of "CM"  [call-arg]
""")
        self.project(source + "with CM(), CM(), missing():\n    pass\n", None)

    def test_multiple_fresh_targets(self):
        source = """from api import take
class Resource:
    def __enter__(self) -> str: return "ready"
    def __exit__(self, kind, value, tb) -> None: pass
with Resource() as a, Resource() as b:
    take(a)
take(b)
"""
        self.project(source, "main.py:6:10: " + ERROR + "main.py:7:6: " + ERROR)
        self.project(source.replace("take(a)", "take(1)").replace("take(b)", "take(2)"), "")
        self.project(source.replace("as b", "as a"), None)
        self.project(source.replace("-> None: pass", "-> bool: return True"), None)

    def test_no_partial_diagnostics(self):
        prefix = 'from api import Session, take\ntake("bad")\n'
        prelude = "from typing import Any\n" + prefix + "unknown: Any = 1\nresult = 1\n"
        self.project(prelude, "main.py:3:6: " + ERROR)
        for header in ("object()", "absent()", "Session(), absent()", "Session() as (a,b)",
                       "Session() as take", "Session() as result", "unknown"):
            with self.subTest(header=header):
                self.project(prelude + f"with {header}:\n    pass\n", None)
        self.project(prefix + 'with Session():\n    take("bad")\n    int(1)\n', None)
        self.project(prefix + 'with Session():\n', None)
        self.project('import absent\n' + prefix + 'with absent.start():\n    pass\n', None)

    def test_exception_class_arguments(self):
        api = API.replace("key: int", "key: object")
        source = """from api import start, take
def run():
    with start(RuntimeError) as item:
        take(item)
    with start(key=IndexError):
        take(1)
"""
        flags = ("--check-untyped-defs",)
        self.project(source, "main.py:4:14: " + ERROR, api, flags)
        self.project(source, None, API, flags)
        self.project(source + "        int(1)\n", None, api, flags)
        self.project(source + "    IndexError = 1\n", None, api, flags)
        self.project("from api import take\nRuntimeError = 'bad'\ntake(RuntimeError)\n",
                     "main.py:3:6: " + ERROR)

    def test_protocol_required(self):
        for api in (
            "class Session: pass\n",
            MANAGER.split("    def __exit__")[0],
            MANAGER.replace("self) -> str", "self, n: int) -> str"),
            MANAGER.replace("tb: object", "tb: int"),
            MANAGER.replace("tb: object", "*, tb: object"),
            MANAGER.replace("None: pass", "bool: return True"),
            "from typing import Any\n" + MANAGER.replace("-> str", "-> Any"),
        ):
            with self.subTest(api=api):
                self.project("from api import Session\nwith Session():\n    pass\n", None, api)


if __name__ == "__main__":
    unittest.main()
