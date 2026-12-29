"""Native stub components. VERIFY_MYPY=1 also checks the pinned cold oracle."""
from importlib.metadata import version
from itertools import permutations, product
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from common import ENV, FLAGS, MYPY, ROOT


PAIR = {
    "a.pyi": """from b import B as Other
def make(x: Other) -> A: ...
class A:
    peer: Other
""",
    "b.pyi": """from a import A
class B:
    peer: "A"
def give() -> B: ...
""",
}
CALLERS = {
    "main.py": """from a import make
from b import give
reveal_type(make(give()))
item = give()
reveal_type(item.peer)
x: int = give()
""",
    "other.py": "from b import give\nreveal_type(give())\n",
}
MAIN = """main.py:3:13: note: Revealed type is "a.A"
main.py:5:13: note: Revealed type is "a.A"
main.py:6:10: error: Incompatible types in assignment (expression has type "B", variable has type "int")  [assignment]
"""
OTHER = 'other.py:2:13: note: Revealed type is "b.B"\n'


class StubCycles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.write({"empty.ini": "[mypy]\n"})

    def write(self, files):
        for path, text in files.items():
            dest = self.root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text)

    def run_tool(self, *cmd):
        p = subprocess.run(cmd, cwd=self.root, env=ENV, text=True, capture_output=True, timeout=15)
        return p.returncode, p.stdout, p.stderr

    def check(self, roots, expected="", *, compare=True, invalid=False):
        actual = self.run_tool(ROOT.parent / "check", "--cli", *roots)
        status = int(": error:" in (expected or ""))
        self.assertEqual(actual, (3, "", "UNSUPPORTED\n") if expected is None else
                         (status, expected, "SUPPORTED\n"), roots)
        if compare and os.getenv("VERIFY_MYPY") == "1":
            self.assertEqual(version("mypy"), "1.20.2")
            oracle = self.run_tool(MYPY, *FLAGS, "--no-incremental", "--cache-dir=/dev/null", *roots)
            if invalid:
                self.assertEqual((oracle[0], oracle[2]), (1, ""), oracle)
                self.assertIn(": error:", oracle[1])
            else:
                self.assertEqual(oracle, (status, expected, ""))

    def test_suppressed_overload_still_checks_the_whole_component(self):
        group = """from typing import overload
@overload
def choose(x: int) -> A: ...
@overload
def choose(x: bool) -> A: ...  # type: ignore[misc]
"""
        self.write({**PAIR, "main.py": "from a import choose\nitem = choose(True)\nreveal_type(item.peer)\n",
                    "early.py": 'value = 1\nreveal_type(value)\n'})
        for code in ("misc", "override,misc", "overload-cannot-match"):
            self.write({"a.pyi": PAIR["a.pyi"] + group.replace("[misc]", f"[{code}]")})
            self.check(["main.py"], 'main.py:3:13: note: Revealed type is "b.B"\n')
        for bad in (group.replace("[misc]", "[override]"), group.replace("[misc]", "[overload-overlap]"),
                    group.replace("  # type: ignore[misc]", "").replace("@overload\ndef choose(x: bool)",
                        "@overload  # type: ignore[misc]\ndef choose(x: bool)"),
                    group.replace("bool) -> A", "bool) -> Missing")):
            self.write({"a.pyi": PAIR["a.pyi"] + bad})
            self.check(["early.py", "main.py"], None, invalid=True)
        self.write({"a.pyi": PAIR["a.pyi"] + group,
                    "b.pyi": PAIR["b.pyi"] + "def unused() -> Unknown: ...  # type: ignore[misc]\n"})
        self.check(["early.py", "main.py"], None, invalid=True)

    def test_depth_and_pending_limits(self):
        for chain in (True, False):
            for count in (64, 65):
                with self.subTest(chain=chain, count=count):
                    for i in range(count):
                        if chain:
                            deps = [i + 1] if i + 1 < count else []
                        else:
                            deps = [0] if i else range(1, count)
                        imports = "".join(f"import m{j}\n" for j in deps)
                        self.write({f"m{i}.pyi": imports + "class X: ...\n"})
                    self.check(["m0.pyi"], "" if count == 64 else None, compare=False)

    def test_divmod_component_and_shadowing(self):
        self.write({"a.pyi": """from b import B
class A:
    def __divmod__(self, n: int) -> tuple[A, B]: ...
    def __rdivmod__(self, n: int) -> tuple[B, A]: ...
""", "b.pyi": """from a import A
from typing import TextIO
class B:
    def stream(self) -> TextIO: ...
def divmod(x: A, y: int) -> str: ...
""", "main.py": """from a import A
def f(x: A) -> None:
    reveal_type(divmod(x, 1))
    reveal_type(divmod(1, x))
"""})
        self.check(["main.py"], """main.py:3:17: note: Revealed type is "tuple[a.A, b.B]"
main.py:4:17: note: Revealed type is "tuple[b.B, a.A]"
""")
        self.write({"main.py": """from a import A
from b import divmod
def f(x: A) -> None:
    reveal_type(divmod(x, 1))
"""})
        self.check(["main.py"], 'main.py:4:17: note: Revealed type is "str"\n')
        self.write({"main.py": """from a import A
bad: int = "x"
def f(x: A, divmod: int) -> None:
    reveal_type(divmod(x, 1))
"""})
        self.check(["main.py"], None, invalid=True)

    def test_anystr_reexport_and_dynamic_arguments(self):
        peer = """from typing import AnyStr as AnyStr, Any as Any
from b import B
def choose(a: AnyStr, b: AnyStr) -> AnyStr: ...
"""
        self.write({"a.pyi": peer, "b.pyi": """from a import AnyStr as AnyStr, Any as Any, choose as choose
class B: ...
def identity(x: AnyStr) -> AnyStr: ...
""", "main.py": """from b import Any, AnyStr as S, choose, identity
def same(x: S) -> S: return x
def f(x: Any) -> None:
    reveal_type(choose(x, b"a"))
    reveal_type(choose("a", x))
reveal_type(same(b"a"))
reveal_type(identity("a"))
reveal_type(choose("a", b"b"))
"""})
        for roots in (["main.py"], ["a.pyi", "main.py"]):
            self.write({"a.pyi": peer})
            self.check(roots, """main.py:4:17: note: Revealed type is "Any"
main.py:5:17: note: Revealed type is "Any"
main.py:6:13: note: Revealed type is "bytes"
main.py:7:13: note: Revealed type is "str"
main.py:8:13: error: Value of type variable "AnyStr" of "choose" cannot be "Sequence[object]"  [type-var]
main.py:8:13: note: Revealed type is "typing.Sequence[object]"
""")
            self.write({"a.pyi": peer.replace("AnyStr as AnyStr", "AnyStr")})
            self.check(roots, None, compare=False)

    def test_typing_reexports_preserve_static_checks(self):
        self.write({"a.pyi": """from typing import Any as Any, Mapping as Mapping, List as List
from b import B
def dynamic(x: B) -> Any: ...
""", "b.pyi": """from a import Any as Any, Mapping as Mapping, List as List
class B: ...
def read(x: Mapping[str, Any]) -> Any: ...
""", "main.py": """from b import Any, List, Mapping, read
def f(x: Mapping[str, Any]) -> int:
    reveal_type(read(x))
    return read(x)
wrong: List[int] = ["s"]
"""})
        for roots in (["main.py"], ["a.pyi", "main.py"]):
            self.check(roots, """main.py:3:17: note: Revealed type is "Any"
main.py:5:21: error: List item 0 has incompatible type "str"; expected "int"  [list-item]
""")
        self.write({"main.py": """from b import Any
class X:
    Any: int
    def f(self, x: Any) -> int: return x
"""})
        self.check(["main.py"], None, invalid=True)

    def test_abstract_set_and_stream_aliases(self):
        peer = """from typing import TextIO as TextIO
from a import AbstractSet as S
def take(x: S[float], y: TextIO) -> None: ...
"""
        self.write({"a.pyi": """from typing import AbstractSet as AbstractSet
from b import TextIO
def keys() -> AbstractSet[int]: ...
def stream() -> TextIO: ...
""", "b.pyi": peer, "main.py": """from a import keys, stream, AbstractSet as View
from b import take, TextIO as Writer
take(keys(), stream())
def emit(x: View[bool], s: Writer) -> None:
    take(x, s)
    s.write("ok")
bad: View[bool] = keys()
"""})
        for roots in (["main.py"], ["b.pyi", "main.py"]):
            self.write({"b.pyi": peer})
            self.check(roots, 'main.py:7:19: error: Incompatible types in assignment (expression has type "AbstractSet[int]", variable has type "AbstractSet[bool]")  [assignment]\n')
            self.write({"b.pyi": peer + "def unused() -> S[Missing]: ...\n"})
            self.check(roots, None, compare=False)
        self.write({"b.pyi": peer, "main.py": """from a import AbstractSet as View
from b import TextIO as View
"""})
        self.check(["main.py"], None, invalid=True)

    def test_stream_reexports_in_component(self):
        peer = """from typing import BinaryIO as BinaryIO, IO
from a import TextIO
def take(x: IO[str], y: IO[bytes]) -> None: ...
def named() -> TextIO: ...
"""
        self.write({"a.pyi": """from typing import TextIO as TextIO
from b import BinaryIO
def text() -> TextIO: ...
def raw() -> BinaryIO: ...
""", "b.pyi": peer, "main.py": """from a import text, raw, TextIO
from b import take
x: TextIO = text()
take(x, raw())
reveal_type(x)
reveal_type(raw())
"""})
        for roots in (["main.py"], ["b.pyi", "main.py"]):
            self.write({"b.pyi": peer})
            self.check(roots, """main.py:5:13: note: Revealed type is "typing.TextIO"
main.py:6:13: note: Revealed type is "typing.BinaryIO"
""")
            for invalid in ("class TextIO: ...", "def unused() -> TextIO[int]: ..."):
                self.write({"b.pyi": peer + invalid + "\n"})
                self.check(roots, None, compare=False)

    def test_protocol_component(self):
        self.write({"a.pyi": """from typing import Protocol
from b import B
class P(Protocol):
    def read(self, n: int) -> int: ...
def make() -> B: ...
""", "main.py": """from a import make, P
p: P = make()
reveal_type(p.read(1))
"""})
        reveal = 'main.py:3:13: note: Revealed type is "int"\n'
        mismatch = """main.py:2:8: error: Incompatible types in assignment (expression has type "B", variable has type "P")  [assignment]
main.py:2:8: note: Following member(s) of "B" have conflicts:
main.py:2:8: note:     Expected:
main.py:2:8: note:         def read(self, n: int) -> int
main.py:2:8: note:     Got:
main.py:2:8: note:         def read(self, n: bool) -> int
"""
        for param, expected in (("n: object", reveal), ("n: bool", mismatch + reveal), ("*n: int", None)):
            self.write({"b.pyi": f"""from a import P
class B:
    def read(self, {param}) -> int: ...
def take(x: P) -> None: ...
"""})
            for roots in (["main.py"], ["b.pyi", "main.py"]):
                self.check(roots, expected, compare=expected is not None)

    def test_root_orders_and_identity(self):
        self.write(PAIR | CALLERS)
        self.check(["main.py", "other.py"], OTHER + MAIN)
        self.check(["other.py", "main.py"], MAIN + OTHER)
        for roots in permutations(PAIR):
            self.check([*roots, "main.py"], MAIN)

    def test_relative_initializer_reference(self):
        self.write({"pkg/__init__.pyi": "from .leaf import B as B\nclass A:\n    peer: B\n",
                    "pkg/leaf.pyi": "from . import A\nclass B:\n    peer: A\n",
                    "main.py": "from pkg import B\nx = B()\nreveal_type(x.peer)\n"})
        for roots in (["main.py"], ["pkg/leaf.pyi", "main.py"]):
            self.check(roots, 'main.py:3:13: note: Revealed type is "pkg.A"\n')

    def test_module_alias_and_reexport(self):
        self.write({"a.pyi": "import b as mod\nclass A: ...\ndef make() -> mod.B: ...\n",
                    "b.pyi": "import a as mod\nclass B:\n    peer: mod.A\n",
                    "api.pyi": "from a import make as make\n",
                    "main.py": "from api import make\nx = make()\nreveal_type(x.peer)\n"})
        self.check(["main.py"], 'main.py:3:13: note: Revealed type is "a.A"\n')

    def test_mutual_type_aliases_with_nominal_anchors(self):
        self.write({"a.pyi": """from typing import TypeAlias
from b import B, BA
class A: ...
AA: TypeAlias = Later
Later: TypeAlias = B
def make(x: BA) -> AA: ...
""", "b.pyi": """from typing import TypeAlias
from a import A, AA
class B: ...
BA: TypeAlias = A
def give(x: AA) -> BA: ...
""", "main.py": "from a import make, A\nreveal_type(make(A()))\n"})
        for roots in permutations(PAIR):
            self.check([*roots, "main.py"], 'main.py:2:13: note: Revealed type is "b.B"\n')

    def test_base_dependency_and_version_selection(self):
        self.write({"a.pyi": "from b import B\nclass A(B): ...\n",
                    "b.pyi": """import sys
from a import A
class B: ...
if sys.version_info >= (3, 13):
    def invalid() -> Missing: ...
else:
    def make() -> A: ...
""", "main.py": "from b import B, make\nx: B = make()\n"})
        for roots in permutations(PAIR):
            self.check([*roots, "main.py"])

    def test_crossed_inheritance_is_not_a_base_cycle(self):
        self.write({"a.pyi": "from b import B\nclass A: ...\nclass ChildA(B): ...\n",
                    "b.pyi": "from a import A\nclass B: ...\nclass ChildB(A): ...\n",
                    "main.py": "from a import A, ChildA\nfrom b import B, ChildB\nx: A = ChildB()\ny: B = ChildA()\n"})
        for roots in permutations(PAIR):
            self.check([*roots, "main.py"])

    def test_base_graphs_inside_one_component(self):
        # All 27 single-parent choices (including object, excluding self)
        # in a complete import graph. A valid hierarchy admits a total order.
        nodes = "abc"
        for parents in product(*(sorted(set(nodes) - {i}) + [None] for i in nodes)):
            valid = any(all(not parent or order.index(parent) < order.index(child)
                            for child, parent in zip(nodes, parents))
                        for order in permutations(nodes))
            files = {}
            for i, parent in zip(nodes, parents):
                imports = "".join(f"from {j} import {j.upper()}\n" for j in nodes if j != i)
                base = f"({parent.upper()})" if parent else ""
                files[i + ".pyi"] = imports + f"class {i.upper()}{base}: ...\n"
            self.write(files)
            for roots in permutations(files):
                with self.subTest(parents=parents, roots=roots):
                    self.check(roots, "" if valid else None, compare=False)

    def test_unanchored_cycles(self):
        for pattern in ("from {peer} import {base}\nclass {name}({base}): ...\n",
                        "from typing import TypeAlias\nfrom {peer} import {base}\n{name}: TypeAlias = {base}\n",
                        "from {peer} import Loop as Loop\n"):
            with self.subTest(pattern=pattern):
                self.write({"a.pyi": pattern.format(peer="b", base="B", name="A"),
                            "b.pyi": pattern.format(peer="a", base="A", name="B")})
                for roots in permutations(PAIR):
                    self.check(roots, None, invalid=True)

    def test_finality_requires_rechecking_provisional_orders(self):
        # The child may resolve before its parent exports the final marker.
        self.write({"a.pyi": "from b import B\nclass A(B): ...\n",
                    "b.pyi": "from typing import final\nfrom a import A\n@final\nclass B: ...\ndef make() -> A: ...\n",
                    "early.py": "reveal_type(1)\nx: str = 1\n"})
        for roots in permutations(PAIR):
            self.check(roots, None, invalid=True)
            self.check(["early.py", *roots], None, compare=False)

    def test_atomic_unused_failures(self):
        self.write({"early.py": "reveal_type(1)\nx: str = 1\n"})
        for bad in ("def unused() -> Missing: ...", "class Nope:\n    field: Unknown",
                    "from a import Missing", 'bad: int = "oops"', "class Bad(Unknown): ...",
                    "def unused(x: int = 's') -> None: ..."):
            with self.subTest(bad=bad):
                self.write(PAIR | {"b.pyi": PAIR["b.pyi"] + bad + "\n"})
                self.check(["a.pyi", "b.pyi"], None, invalid=True)
                self.check(["early.py", "a.pyi"], None, compare=False)
                status, out, err = self.run_tool(ROOT.parent / "check", "--cli",
                                                 "--explain-unsupported", "early.py", "b.pyi")
                self.assertEqual((status, out, err.splitlines()[0], len(err.splitlines())),
                                 (3, "", "UNSUPPORTED", 2))

    def test_source_cycles_still_decline(self):
        self.write({"a.py": "import b\n", "b.pyi": "import a\n"})
        for roots in (["a.py"], ["b.pyi"]):
            self.check(roots, None, compare=False)

    def test_all_three_vertex_graphs(self):
        # Independently compute reachability by Boolean transitive closure.
        # A bad unused declaration poisons exactly the roots reaching it.
        nodes = "abc"
        edges = list(permutations(nodes, 2))
        for mask in range(1 << len(edges)):
            graph = {edge for i, edge in enumerate(edges) if mask & (1 << i)}
            reach = graph | {(i, i) for i in nodes}
            for k in nodes:
                reach |= {(i, j) for i, j in product(nodes, repeat=2)
                          if (i, k) in reach and (k, j) in reach}
            files = {}
            for i in nodes:
                imports = "".join(f"from {j} import {j.upper()}\n" for j in nodes if (i, j) in graph)
                signatures = "".join(f"def get_{j}() -> {j.upper()}: ...\n"
                                     for j in nodes if (i, j) in graph)
                files[i + ".pyi"] = imports + signatures + f"class {i.upper()}: ...\n"
            self.write(files)
            with self.subTest(mask=mask):
                self.check(list(files), compare=False)
                for bad in nodes:
                    name = bad + ".pyi"
                    self.write({name: files[name] + "def unused() -> Missing: ...\n"})
                    for root in nodes:
                        self.check([root + ".pyi"], None if (root, bad) in reach else "", compare=False)
                    self.write({name: files[name]})


if __name__ == "__main__":
    unittest.main()
