"""Supplied header resolution is independent of semantic support."""
from hashlib import sha256
from importlib.metadata import version
from itertools import permutations
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from common import ENV, FLAGS, MYPY, ROOT

CHECK = ROOT.parent / "check"
COMPARE = os.environ.get("VERIFY_MYPY") == "1"
WRITER = os.environ.get("TOMLI_W_ROOT")
ROOT_FAILURE = "unsupported typing declaration"
REFUSAL = (3, "", "UNSUPPORTED\n")


class InterfaceGraph(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        self.lib = self.cwd / "interfaces"
        self.lib.mkdir()
        (self.cwd / "empty.ini").write_text("[mypy]\n")
        (self.cwd / "early.py").write_text("wrong: str = 1\n")

    def run_tool(self, *args, cwd=None, env=ENV):
        run = subprocess.run(args, text=True, capture_output=True, timeout=30, cwd=cwd or self.cwd, env=env)
        return run.returncode, run.stdout, run.stderr

    def native(self, *paths, roots=("interfaces",), query=None, platform=None):
        options = [opt for root in roots for opt in ("--dependency-root", root)]
        if platform:
            options.extend(["--platform", platform])
        if query:
            options.extend(["--explain-interface", query])
        return self.run_tool(CHECK, "--cli", *options, *paths)

    def ring(self, count):
        # One explicit star; all remaining edges are nominal back references.
        for i in range(count):
            j = (i + 1) % count
            member = "*" if not i else f"Node{j}"
            (self.lib / f"part{i}.pyi").write_text(
                f"import sys\nif sys.version_info >= (3, 13):\n    from missing import Future\n"
                f"else:\n    from part{j} import {member}\n"
                f'__all__ = ["Node{i}"]\nclass Node{i}:\n    peer: Node{j}\n'
            )

    def test_orders(self):
        for count in (2, 3, 7):
            self.ring(count)
            for first, second in permutations((0, count - 1)):
                with self.subTest(count=count, first=first):
                    source = "".join(f"from part{i} import Node{i}\n" for i in (first, second))
                    (self.cwd / "client.py").write_text(source + "x: Node0\nreveal_type(x.peer)\ny: Node0 = x.peer\n")
                    expected = ('client.py:4:13: note: Revealed type is "part1.Node1"\n'
                                'client.py:5:12: error: Incompatible types in assignment '
                                '(expression has type "Node1", variable has type "Node0")  [assignment]\n')
                    self.assertEqual(self.native("client.py"), (1, expected, "SUPPORTED\n"))
                    if COMPARE:
                        self.assertEqual(version("mypy"), "1.20.2")
                        self.assertEqual(self.run_tool(MYPY, *FLAGS, "--no-incremental", "--cache-dir=/dev/null",
                                                       "client.py", env=dict(ENV, MYPYPATH="interfaces")),
                                         (1, expected, ""))

    def test_mutate_restore(self):
        self.ring(4)
        (self.cwd / "client.py").write_text("from part0 import Node0\nx: Node0\n")
        (self.cwd / "other.py").write_text("from part3 import Node3\ny: Node3\n")
        peer = self.lib / "part1.pyi"
        original = peer.read_text()
        for change in (original.replace("Node2", "Gone", 1),
                       original.replace("sys.version_info", "unknown"),
                       original + "def unrelated() -> Missing: ...\n",
                       original.replace("peer: Node2", "peer: Missing"),
                       original.replace('["Node1"]', '["Absent"]'),
                       original.replace("import Node2", "import *"),
                       original + "class Node1: ...\n"):
            peer.write_text(change)
            for roots in permutations(("client.py", "other.py")):
                self.assertEqual(self.native("early.py", *roots), REFUSAL, change)
            peer.write_text(original)
            self.assertEqual(self.native("client.py", "other.py"), (0, "", "SUPPORTED\n"))

    def test_missing_peer(self):
        self.ring(5)
        for i in range(5):
            entry = (i + 1) % 5
            (self.cwd / "client.py").write_text(f"from part{entry} import Node{entry}\nx: Node{entry}\n")
            peer = self.lib / f"part{i}.pyi"
            source = peer.read_text()
            peer.unlink()
            for order in permutations(("early.py", "client.py")):
                self.assertEqual(self.native(*order), REFUSAL)
            peer.write_text(source)
            self.assertEqual(self.native("client.py"), (0, "", "SUPPORTED\n"))

    def test_static_exports_do_not_exempt_other_lists(self):
        (self.lib / "builtins.pyi").write_text("class object: ...\n")
        (self.cwd / "client.py").write_text("from api import version\ns: str = version()\n")
        api = self.lib / "api.pyi"
        for guard in ("", "import sys\nif sys.version_info >= (3, 12):\n    "):
            base = guard + '__all__ = ["version"]\ndef version() -> str: ...\n'
            api.write_text(base)
            self.assertEqual(self.native("client.py"), (0, "", "SUPPORTED\n"))
            for extra in ("items: list[int]", "def items() -> list[str]: ...", "items = [1]"):
                api.write_text(base + extra + "\n")
                self.assertEqual(self.native("early.py", "client.py"), REFUSAL)

    def test_origins(self):
        self.ring(3)
        (self.cwd / "client.py").write_text("from part0 import Node0\n")
        other = self.cwd / "other"
        other.mkdir()
        for folder in (other, self.cwd, self.lib / "part1"):
            folder.mkdir(exist_ok=True)
            shadow = folder / ("__init__.pyi" if folder.name == "part1" else "part1.pyi")
            shutil.copyfile(self.lib / "part1.pyi", shadow)
            for roots in permutations(("other", "interfaces")):
                self.assertEqual(self.native("early.py", "client.py", roots=roots), REFUSAL)
            shadow.unlink()

    def test_alias_through_star(self):
        self.ring(2)
        api = self.lib / "part0.pyi"
        api.write_text("from typing import TypeAlias\n" + api.read_text() +
                       "Alias: TypeAlias = Next\nNext: TypeAlias = Node1\n")
        (self.cwd / "client.py").write_text("from part0 import Alias\nx: Alias\nreveal_type(x)\n")
        expected = 'client.py:3:13: note: Revealed type is "part1.Node1"\n'
        self.assertEqual(self.native("client.py"), (0, expected, "SUPPORTED\n"))
        if COMPARE:
            self.assertEqual(self.run_tool(MYPY, *FLAGS, "--no-incremental", "--cache-dir=/dev/null",
                                           "client.py", env=dict(ENV, MYPYPATH="interfaces")),
                             (0, expected, ""))
        api.write_text(api.read_text().replace("= Node1", "= Alias"))
        self.assertEqual(self.native("early.py", "client.py"), REFUSAL)
        self.assertIn("unresolved interface identity", self.native("client.py", query="part0:Alias")[2])

    def test_active_header_without_semantics(self):
        self.ring(3)
        (self.cwd / "client.py").write_text("from bridge import Selected\n")
        bridge = self.lib / "bridge.pyi"
        bridge.write_text("""import sys
if sys.platform == "win32":
    from absent import Selected as Selected
elif sys.version_info >= (3, 12) and sys.platform == "linux":
    from part2 import Node2 as Selected
else:
    class Selected: ...
def unrelated() -> Unknown: ...
""")
        self.assertEqual(self.native("early.py", "client.py"), REFUSAL)
        self.assertIn("bridge:Selected -> part2:Node2", self.native("client.py", query="bridge:Selected", platform="linux")[2])
        self.assertIn("bridge:Selected -> external:absent:Selected",
                      self.native("client.py", query="bridge:Selected", platform="win32")[2])
        self.assertIn("platform guard requires --platform", self.native("client.py", query="bridge:Selected")[2])
        bridge.write_text(bridge.read_text().replace("3, 12", "3, 13"))
        self.assertIn("bridge:Selected -> bridge:Selected", self.native("client.py", query="bridge:Selected", platform="linux")[2])

    def test_chain(self):
        (self.cwd / "client.py").write_text("from alpha import Leaf\nx: Leaf\nreveal_type(x)\n")
        (self.lib / "alpha.pyi").write_text("from beta import Leaf as Leaf\nclass Anchor: ...\n")
        (self.lib / "beta.pyi").write_text("from gamma import Leaf as Leaf\n")
        peer = self.lib / "gamma.pyi"
        peer.write_text("from alpha import Anchor\nclass Leaf:\n    parent: Anchor\n")
        self.assertEqual(self.native("client.py"), (0, 'client.py:3:13: note: Revealed type is "gamma.Leaf"\n', "SUPPORTED\n"))
        peer.write_text("from alpha import Leaf as Leaf\n")
        self.assertEqual(self.native("early.py", "client.py"), REFUSAL)
        self.assertIn("unresolved interface identity", self.native("client.py", query="alpha:Leaf")[2])

    @unittest.skipUnless(COMPARE, "requires mypy 1.20.2 and its complete stdlib")
    def test_whole_library_clients(self):
        import mypy

        self.assertEqual(version("mypy"), "1.20.2")
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        # Each probe is a fresh client of the intact wheel, not a claim
        # that the resolver reached a particular provider's body.
        ordinary = ("from ensurepip import version", "from this import d")
        blocked = ("from typing import Final", "from abc import ABC", "from builtins import int",
                   "from _typeshed import SupportsKeysAndGetItem", "from collections import OrderedDict",
                   "from collections.abc import Mapping", "import sys", "from decimal import Decimal",
                   "from datetime import date")
        for statement in ordinary + blocked:
            with self.subTest(statement=statement):
                (self.cwd / "client.py").write_text(statement + "\n")
                expected = (0, "", "SUPPORTED\n") if statement in ordinary else REFUSAL
                self.assertEqual(self.native("client.py", roots=(stdlib,), platform="linux"), expected)
                self.assertEqual(self.run_tool(MYPY, *FLAGS, "--platform", "linux", "--no-incremental",
                                               "--cache-dir=/dev/null", "client.py"), (0, "", ""))

    @unittest.skipUnless(COMPARE, "needs pinned mypy typeshed")
    def test_unconditional_builtin_contract(self):
        import mypy
        self.assertEqual(version("mypy"), "1.20.2")
        stdlib = Path(mypy.__file__).parent / "typeshed/stdlib"
        (self.cwd / "client.py").write_text("import sys\n")

        def probe(root, expected):
            for paths in permutations(("client.py", "early.py")):
                self.assertEqual(self.native(*paths, roots=(root,), platform="linux"), REFUSAL)
                code, out, err = self.native(*paths, roots=(root,), platform="linux", query="builtins:tuple")
                self.assertEqual((code, out), (3, ""))
                self.assertIn(expected, err)
                self.assertIn("builtins:tuple -> builtins:tuple", err)

        # The local sys walk passes; shared typing validation still fails.
        next_failure = ROOT_FAILURE
        probe(stdlib, next_failure)
        root = shutil.copytree(stdlib, self.cwd / "copy")
        operators = root / "builtins.pyi"
        source = operators.read_text()
        operators.write_text(source.replace("_T_co", "_Renamed").replace("value: tuple[", "item: tuple["))
        probe(root, next_failure)
        before, string = source.split("class str(Sequence[str]):", 1)
        method = "def __ne__(self, value: object, /) -> bool"
        self.assertIn(method, string)
        for altered in (method.replace("object", "int"), method.replace("bool", "int")):
            operators.write_text(before + "class str(Sequence[str]):" + string.replace(method, altered, 1))
            probe(root, "unproven unconditional builtin version operators")
        operators.write_text(source)
        for module, old, new, stage in (
            ("typing", "class _Generic:", "class _Generic:\n    def __lt__(self, other: object) -> int: ...",
             "mixin dependencies"),
            ("typing", "Generic: type[_Generic]", "Generic: type[object]", "mixin dependencies"),
            ("typing", "def type_check_only(func_or_cls: _FT) -> _FT",
             "def type_check_only(func_or_cls: _FT) -> Any", "mixin dependencies"),
            ("_typeshed/__init__", "class structseq(Generic[_T_co]):",
             "class structseq(Generic[_T_co]):\n    def __ge__(self, other: object) -> bool: ...", "mixin dependencies"),
            ("_typeshed/__init__", "    n_unnamed_fields: Final[int]",
             "    n_unnamed_fields: Final[str]", "mixin dependencies"),
            ("_typeshed/__init__", "Self as _Self", "Any as _Self", "metadata"),
            ("typing", "    Self: _SpecialForm", '    if sys.platform == "linux":\n        Self: _SpecialForm', "metadata"),
        ):
            with self.subTest(module=module, mutation=old):
                path = root / f"{module}.pyi"
                original = path.read_text()
                self.assertIn(old, original)
                path.write_text(original.replace(old, new, 1))
                try:
                    probe(root, f"unproven version {stage}")
                finally:
                    path.write_text(original)
        for module, old, new in (
            ("builtins", "class bool(int):", "class bool(str):"),
            ("builtins", "class tuple(Sequence[_T_co]):", "class tuple(Sequence[int]):"),
            ("builtins", 'TypeVar("_T_co", covariant=True)', 'TypeVar("_T_co", covariant=False)'),
            ("builtins", "__le__(self, value: tuple[_T_co, ...], /) -> bool",
             "__le__(self, value: tuple[_T_co, ...], /) -> int"),
            ("builtins", "def __gt__(self, value: int, /)", "def __gt__(self, value: str, /)"),
            ("builtins", "def __lt__(self, value: str, /)",
             "if sys.version_info >= (3, 12):\n        def __lt__(self, value: str, /)"),
            ("builtins", "fget: Callable[[Any], Any] | None = None", "fget: int = 0"),
            ("typing", "class Sequence(Reversible[_T_co],", "class Sequence(Reversible[int],"),
            ("typing", "def __covariant__(self) -> bool", "def __covariant__(self) -> int"),
            ("typing_extensions", "def disjoint_base(cls: _TC) -> _TC", "def disjoint_base(cls: _TC) -> Any"),
            ("typing", "class Any: ...", "class Any: ...\nbool: int"),
            ("_collections_abc", "    Callable as Callable,", ""),
        ):
            with self.subTest(module=module, mutation=old):
                path = root / f"{module}.pyi"
                original = path.read_text()
                self.assertIn(old, original)
                changed = original.replace(old, new, 1)
                if module == "_collections_abc":
                    changed += "\nif sys.version_info >= (3, 12):\n    from typing import Callable as Callable\n"
                path.write_text(changed)
                try:
                    probe(root, "unproven unconditional builtin version operators")
                finally:
                    path.write_text(original)

    @unittest.skipUnless(COMPARE and WRITER, "requires pinned Tomli-W checkout and mypy")
    def test_writer(self):
        import mypy
        self.assertEqual(version("mypy"), "1.20.2")
        typeshed = Path(mypy.__file__).parent / "typeshed"
        stdlib = typeshed / "stdlib"
        writer = "src/tomli_w/_writer.py"
        self.assertEqual(sha256((Path(WRITER) / writer).read_bytes()).hexdigest(),
                         "76c89f152db161fd62efa9a64727f3f72d76e710bb67f1d0f38e592a126c617b")

        def probe(root, *options, target="linux", source=writer):
            return self.run_tool(CHECK, "--cli", "--check-untyped-defs", "--source-root", "src",
                                 "--dependency-root", root, "--platform", target, *options, source, cwd=WRITER)

        # Oracle only: provider validation does not implement consumer indexing.
        (self.cwd / "view.py").write_text(
            "import sys\nv = sys.getwindowsversion()\nreveal_type(v[4])\n"
            "reveal_type(v.platform_version)\nreveal_type(v.service_pack_major)\nv[5]\n")
        self.assertEqual(self.run_tool(
            MYPY, *FLAGS, "--platform", "win32", "--custom-typeshed-dir", typeshed,
            "--no-incremental", "--cache-dir=/dev/null", "view.py"), (1,
            'view.py:3:13: note: Revealed type is "str"\n'
            'view.py:4:13: note: Revealed type is "tuple[int, int, int]"\n'
            'view.py:5:13: note: Revealed type is "int"\n'
            'view.py:6:1: error: Tuple index out of range  [misc]\n', ""))
        failures = dict.fromkeys(("linux", "win32"), f"543:1: {ROOT_FAILURE}")
        for target, failure in failures.items():
            cases = [(writer, "")]
            for filename, module in (("caller.py", "tomli_w"), ("client.py", "tomli_w._writer")):
                caller = self.cwd / filename
                error = (f'{caller}:2:37: error: Argument "indent" to "dumps" has incompatible type "str"; '
                         'expected "int"  [arg-type]\n')
                cases.extend([(caller, "", module, "4"), (caller, error, module, '"bad"')])
            for source, expected, *call in cases:
                if call:
                    module, indent = call
                    source.write_text(f'from {module} import dumps\n'
                                      f'value: str = dumps({{"a": 1}}, indent={indent})\n')
                self.assertEqual(self.run_tool(
                    MYPY, "--python-version", "3.12", "--platform", target, "--check-untyped-defs",
                    "--no-incremental", "--cache-dir=/dev/null", "--custom-typeshed-dir", typeshed,
                    "--no-warn-unused-configs", "--no-error-summary", "--show-column-numbers", source,
                    cwd=WRITER, env=dict(ENV, MYPYPATH="src")), (int(bool(expected)), expected, ""))
                self.assertEqual(probe(stdlib, target=target, source=source), REFUSAL)
                self.assertEqual(probe(stdlib, "--explain-unsupported", target=target, source=source),
                                 (3, "", f"UNSUPPORTED\n{stdlib}/typing.pyi:{failure}\n"))
        for slot, origin in (("typing:Match", "re:Match"), ("typing:Pattern", "re:Pattern"),
                             ("_decimal:Decimal", "decimal:Decimal"), ("decimal:MAX_PREC", "_decimal:MAX_PREC"),
                             ("collections.abc:Mapping", "typing:Mapping"), ("typing_extensions:Self", "typing:Self"),
                             ("typing_extensions:Concatenate", "typing:Concatenate"),
                             ("typing_extensions:ParamSpecArgs", "typing:ParamSpecArgs"),
                             ("typing_extensions:ParamSpecKwargs", "typing:ParamSpecKwargs"),
                             ("typing:ParamSpec", "typing:ParamSpec"),
                             ("typing:_ParamSpec", "typing_extensions:ParamSpec"),
                             ("typing_extensions:NewType", "typing:NewType"),
                             ("typing:List", "typing:List"),
                             ("typing:Generic", "typing:Generic"),
                             ("typing:_Generic", "typing:_Generic"),
                             ("typing:_ProtocolMeta", "typing:_ProtocolMeta"),
                             ("typing:ABCMeta", "abc:ABCMeta"),
                             ("builtins:classmethod", "builtins:classmethod"),
                             ("typing:TypeVarTuple", "typing:TypeVarTuple"),
                             ("typing_extensions:TypeVarTuple", "typing_extensions:TypeVarTuple"),
                             ("typing_extensions:cast", "typing:cast"),
                             ("typing_extensions:_TypedDict", "typing_extensions:_TypedDict"),
                             ("typing_extensions:TypedDict", "typing:TypedDict"),
                             ("typing_extensions:Mapping", "typing:Mapping"),
                             ("typing_extensions:abc", "module:abc"),
                             ("typing_extensions:AnnotationForm", "typing:Any"),
                             ("typing_extensions:dict_keys", "_collections_abc:dict_keys"),
                             ("typing_extensions:no_type_check_decorator", "typing:no_type_check_decorator"),
                             ("typing_extensions:LiteralString", "typing:LiteralString"),
                             ("typing_extensions:no_type_check", "typing:no_type_check"),
                             ("typing_extensions:overload", "typing:overload"),
                             ("typing:override", "typing:override"),
                             ("typing_extensions:Buffer", "_collections_abc:Buffer"),
                             ("typing_extensions:CapsuleType", "typing_extensions:CapsuleType"),
                             ("typing_extensions:deprecated", "typing_extensions:deprecated")):
            code, out, err = probe(stdlib, "--explain-interface", slot)
            self.assertEqual((code, out), (3, ""))
            self.assertIn("typing_extensions.pyi:295:21: unsupported typing import", err)
            self.assertIn(f"[supplied roots: {ROOT_FAILURE} at row 543]", err)
            self.assertIn(f"[63 interfaces, {slot} -> {origin}]", err)
            if slot in ("typing_extensions:Concatenate", "typing_extensions:ParamSpecArgs"):
                self.assertEqual("special form provider; local contract only" in err, origin == "typing:Concatenate")
        changed = shutil.copytree(stdlib, self.cwd / "copy")
        # An unbound annotation cannot establish a platform fact.
        system = changed / "sys/__init__.pyi"
        original = system.read_text()
        renamed = original.replace("_flags", "_Settings").replace("_UninstantiableStructseq", "_Mixin")
        renamed = renamed.replace("_ThreadInfoName", "_Backend").replace("_ThreadInfoLock", "_Lock")
        renamed = renamed.replace("_WinVersion", "_Release").replace("platform_version", "coordinates")
        renamed = renamed.replace("_AsyncgenHook", "_Notify").replace("_asyncgen_hooks", "_callbacks")
        system.write_text(renamed)
        for target in ("linux", "win32"):
            self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                             (3, "", f"UNSUPPORTED\n{changed}/typing.pyi:{failures[target]}\n"))
        system.write_text(renamed.replace("def coordinates(self) -> tuple[int, int, int]",
                                          "def coordinates(self) -> tuple[int, Missing, int]"))
        self.assertEqual(probe(changed, "--explain-unsupported", target="win32"),
                         (3, "", f"UNSUPPORTED\n{system}:401:1: unsupported sys record _Release\n"))
        self.assertEqual(probe(changed, "--explain-unsupported", target="linux"),
                         (3, "", f"UNSUPPORTED\n{changed}/typing.pyi:{failures['linux']}\n"))
        for old, new, failure in (
            ("AsyncGenerator[Any, Any]", "AsyncGenerator[Any]", "464:1: unsupported sys record alias _Notify"),
            ("Callable, Sequence", "Callable as Other, Sequence", "464:1: unsupported sys record alias _Notify"),
            ("-> _Notify:", "-> Any:", "469:1: unsupported sys record _callbacks"),
        ):
            for target in failures:
                with self.subTest(mutation=new, target=target):
                    self.assertIn(old, renamed)
                    system.write_text(renamed.replace(old, new))
                    self.assertEqual(probe(changed, target=target), REFUSAL)
                    self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                                     (3, "", f"UNSUPPORTED\n{system}:{failure}\n"))
        system.write_text(renamed.replace("def lock(self) -> _Lock", "def lock(self) -> _Backend"))
        for target in failures:
            self.assertEqual(probe(changed, target=target), REFUSAL)
            self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                             (3, "", f"UNSUPPORTED\n{system}:311:1: unsupported sys record _thread_info\n"))
        system.write_text(renamed.replace("def safe_path(self) -> bool", "def safe_path(self) -> str"))
        for target in ("linux", "win32"):
            self.assertEqual(probe(changed, target=target), REFUSAL)
            self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                             (3, "", f"UNSUPPORTED\n{system}:104:1: unsupported sys record _Settings\n"))
        system.write_text(original.replace("platform: LiteralString", "platform: Unknown"))
        code, out, err = probe(changed, "--explain-interface", "typing_extensions:cast")
        self.assertEqual((code, out), (3, ""))
        self.assertIn("[supplied roots: unsupported sys.platform declaration at row 48]", err)
        # Changing just the release getter breaks the local shape again,
        # before checking the mixin dependencies.
        system.write_text(original.replace("def releaselevel(self) -> _ReleaseLevel:",
                                           "def releaselevel(self) -> str:"))
        code, out, err = probe(changed, "--explain-interface", "typing_extensions:cast")
        self.assertEqual((code, out), (3, ""))
        self.assertIn("[supplied roots: unsupported sys.version_info declaration at row 343]", err)
        system.write_text(original)

        # A renamed private union still reaches the next field. A bad
        # operand is rejected even though the consuming signature is later.
        renamed_alias = original.replace("_ExitCode", "_Status")
        for target in failures:
            for value, stop in (("bytes | None", "typing.pyi:543:1: unsupported typing declaration"),
                                ("str | Undefined | None", "sys/__init__.pyi:14:1: unsupported sys alias _Status")):
                system.write_text(renamed_alias.replace("_Status: TypeAlias = str | int | None",
                                                        f"_Status: TypeAlias = {value}"))
                self.assertEqual(probe(changed, target=target), REFUSAL)
                self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                                 (3, "", f"UNSUPPORTED\n{changed}/{stop}\n"))
        system.write_text(original)

        # Split just this forwarding edge on a copy, not on the writer replay.
        direct = original.replace("from typing_extensions import LiteralString, TypeAlias, deprecated",
                                  "from typing import LiteralString\nfrom typing_extensions import TypeAlias, deprecated")
        system.write_text(direct)
        for target in failures:
            self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                             (3, "", f"UNSUPPORTED\n{changed}/typing.pyi:{failures[target]}\n"))
        system.write_text(original)
        extension = changed / "typing_extensions.pyi"
        provider = extension.read_text()
        signature = "def __call__(self, arg: _T, /) -> _T:"
        self.assertIn(signature, provider)
        extension.write_text(provider.replace(signature, signature.replace("-> _T", "-> int")))
        for target in failures:
            self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                             (3, "", f"UNSUPPORTED\n{system}:9:1: unproved sys decorator typing_extensions:deprecated\n"))
        extension.write_text(provider)

        def private(root, visibility="hidden"):
            code, out, err = probe(root, "--explain-interface", "typing_extensions:_Alias")
            self.assertEqual((code, out), (3, ""))
            self.assertIn("typing_extensions:_Alias -> typing:_Alias", err)
            if visibility:
                self.assertIn("typing_extensions.pyi:295:21:", err)
                self.assertIn(f"[{visibility} type-only class; local contract only]", err)
            else:
                self.assertIn("typing_extensions.pyi:61:11:", err)
                self.assertNotIn("local contract", err)

        private(stdlib)
        typing = changed / "typing.pyi"
        source = typing.read_text()
        # The metatype bound is also a bootstrap dependency. Its failure
        # precedes declaration validation, even with a solved class identity.
        typing.write_text(source.replace("bound=type[object]", "bound=type[str]", 1))
        for target in failures:
            self.assertEqual(probe(changed, target=target), REFUSAL)
            code, out, err = probe(changed, "--explain-interface", "typing:NewType", target=target)
            self.assertEqual((code, out), (3, ""))
            self.assertIn("[supplied roots: unproven unconditional builtin version operators]", err)
        typing.write_text(source)
        prefix, marker, body = source.partition("class _Generic:")
        self.assertTrue(marker)
        for old, new, row in (("@classmethod", "@staticmethod", 446),
                              ("tuple[TypeVar | ParamSpec", "tuple[TypeVar | Any", 446),
                              ("-> _Final:", "-> Any:", 446),
                              ("**kwargs: Any", "**kwargs: object", 460),
                              ("runtime_checkable(cls:", "runtime_checkable(other:", 466)):
            self.assertIn(old, body.split("class SupportsInt")[0])
            typing.write_text(prefix + marker + body.replace(old, new, 1))
            for target in failures:
                self.assertEqual(probe(changed, target=target), REFUSAL)
                self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                                 (3, "", f"UNSUPPORTED\n{typing}:{row}:1: {ROOT_FAILURE}\n"))
            typing.write_text(source)
            self.assertEqual(probe(changed, "--explain-unsupported"),
                             (3, "", f"UNSUPPORTED\n{typing}:543:1: {ROOT_FAILURE}\n"))
        prefix, marker, body = source.partition("class NewType:")
        self.assertTrue(marker)
        for old, new, row in (("@staticmethod", "@classmethod", 379),
                              ("x: _T, /) -> _T", "x: _T, /) -> Any", 379),
                              ("type | NewType", "type | object", 379),
                              ("List = _Alias()", "List = _Alias(1)", 430),
                              ('TypeVar("AnyStr", str, bytes)', 'TypeVar("AnyStr", str, str)', 444)):
            self.assertIn(old, body.split("class _Generic:")[0])
            typing.write_text(prefix + marker + body.replace(old, new, 1))
            for target in failures:
                self.assertEqual(probe(changed, target=target), REFUSAL)
                self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                                 (3, "", f"UNSUPPORTED\n{typing}:{row}:1: {ROOT_FAILURE}\n"))
        typing.write_text(source)
        prefix, marker, body = source.partition("class ParamSpecArgs:")
        self.assertTrue(marker)
        for old, new in (("origin: ParamSpec", "origin: Any"),
                         ("ClassVar[None]", "ClassVar[bool]"),
                         ("kwargs(self) -> ParamSpecKwargs", "kwargs(self) -> ParamSpecArgs")):
            self.assertIn(old, body.split("class NewType:")[0])
            typing.write_text(prefix + marker + body.replace(old, new, 1))
            for target in failures:
                self.assertEqual(probe(changed, target=target), REFUSAL)
                self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                                 (3, "", f"UNSUPPORTED\n{typing}:280:1: {ROOT_FAILURE}\n"))
        typing.write_text(source)
        prefix, marker, body = source.partition("class TypeVarTuple:")
        self.assertTrue(marker)
        for old, new in (("def __new__(cls, name: str) -> Self", "def __new__(cls, name: str) -> Any"),
                         ("arg: Never, /) -> Never", "arg: Any, /) -> Never"),
                         ("alias: Any, args: Any, /", "alias: Any, args: Any")):
            self.assertIn(old, body.split("class ParamSpecArgs:")[0])
            typing.write_text(prefix + marker + body.replace(old, new, 1))
            for target in failures:
                self.assertEqual(probe(changed, target=target), REFUSAL)
                self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                                 (3, "", f"UNSUPPORTED\n{typing}:257:1: {ROOT_FAILURE}\n"))
        typing.write_text(source)
        for target in failures:
            self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                             (3, "", f"UNSUPPORTED\n{typing}:{failures[target]}\n"))
        for old, new in (("def __bound__(self) -> Any | None", "def __bound__(self) -> Any"),
                         ("def __typing_subst__(self, arg: Any, /)", "def __typing_subst__(self, arg: Any)"),
                         ("elif sys.version_info >= (3, 12):", "elif sys.version_info >= (3, 14):")):
            self.assertIn(old, source)
            typing.write_text(source.replace(old, new, 1))
            for target in failures:
                self.assertEqual(probe(changed, target=target), REFUSAL)
                self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                                 (3, "", f"UNSUPPORTED\n{changed}/typing_extensions.pyi:63:10: unsupported typing import\n"))
        typing.write_text(source)
        for target in failures:
            self.assertEqual(probe(changed, "--explain-unsupported", target=target),
                             (3, "", f"UNSUPPORTED\n{typing}:{failures[target]}\n"))
        for old, new in (("def overload(func: _F) -> _F", "def overload(func: _F) -> Any"),
                         ("Callable: _SpecialForm", "Callable: object"),
                         ('_F = TypeVar("_F", bound=Callable[..., Any])', '_F = TypeVar("_F", bound=Callable[..., int])'),
                         ("def no_type_check(arg: _F) -> _F", "def no_type_check(arg: _F) -> _T"),
                         ("def override(method: _F, /)", "def override(method: _F)"),
                         ("def cast(typ: type[_T], val: Any) -> _T", "def cast(typ: type[_T], val: Any) -> Any"),
                         ("def cast(typ: str,", "def cast(typ: bytes,"),
                         ("def cast(typ: object,", "def cast(typ: str,")):
            with self.subTest(change=old):
                self.assertIn(old, source)
                typing.write_text(source.replace(old, new, 1))
                self.assertEqual(probe(changed), REFUSAL)
                code, out, err = probe(changed, "--explain-interface", "typing_extensions:cast")
                self.assertEqual((code, out), (3, ""))
                self.assertIn("typing_extensions.pyi:63:10: unsupported typing import", err)
        typing.write_text(source)

        def operator(root, proved):
            self.assertEqual(probe(root), REFUSAL)
            code, out, err = probe(root, "--explain-interface", "typing_extensions:_SpecialForm")
            self.assertEqual((code, out), (3, ""))
            self.assertIn("typing_extensions:_SpecialForm -> typing:_SpecialForm", err)
            self.assertEqual("hidden type-only class; local contract only" in err, proved)
            position = "295:21" if proved else "62:17"
            self.assertIn(f"typing_extensions.pyi:{position}:", err)

        operator(stdlib, True)
        for old, new in (
            ('__slots__ = ("__weakref__",)', '__slots__ = ("_changed",)'),
            ("def final(f: _T) -> _T", "def final(f: _T) -> Any"),
            ('_T = TypeVar("_T")', '_T = TypeVar("_T", bound=int)'),
            ("@final\nclass _SpecialForm", "class _SpecialForm"),
            ("class _SpecialForm(_Final)", "class _SpecialForm(_Missing)"),
            ("parameters: Any) -> object", "parameters: Any) -> Any"),
            ("def __or__(self, other: Any) -> _SpecialForm", "def __or__(self, other: int) -> _SpecialForm"),
            ("def __ror__(self, other: Any) -> _SpecialForm: ...", ""),
            ('"_name", "__doc__", "_getitem"', '"_name", "__doc__", "_name"'),
        ):
            with self.subTest(change=old):
                self.assertIn(old, source)
                typing.write_text(source.replace(old, new, 1))
                operator(changed, False)
        typing.write_text(source)
        operator(changed, True)
        typing.write_text(source.replace("Concatenate: _SpecialForm", "Concatenate: _Final"))
        self.assertEqual(probe(changed), REFUSAL)
        code, out, err = probe(changed, "--explain-interface", "typing_extensions:Concatenate")
        self.assertEqual((code, out), (3, ""))
        self.assertIn("typing_extensions.pyi:295:21: unsupported typing import", err)
        self.assertNotIn("special form provider", err)
        typing.write_text(source)
        for old, new in (("typeargs: Any) -> Any", "typeargs: Any) -> bytes"),
                         ("@type_check_only\nclass _Alias", "@final\nclass _Alias"),
                         ("func_or_cls: _FT) -> _FT", "func_or_cls: _FT) -> Any"),
                         ("bound=Callable[..., Any] | type", "bound=type")):
            self.assertIn(old, source)
            typing.write_text(source.replace(old, new))
            self.assertEqual(probe(changed), REFUSAL)
            private(changed, None)
        typing.unlink()
        self.assertEqual(probe(changed), REFUSAL)
        typing.write_text(source)
        private(changed)
        extension = changed / "typing_extensions.pyi"
        original = extension.read_text()
        extension.write_text(original.replace("globalns: dict[str, Any]", "globalns: dict[str]", 1))
        self.assertEqual(probe(changed), REFUSAL)
        code, out, err = probe(changed, "--explain-interface", "typing_extensions:AnnotationForm")
        self.assertEqual((code, out), (3, ""))
        self.assertIn("typing_extensions.pyi:273:", err)
        self.assertIn(f"[supplied roots: {ROOT_FAILURE} at row 543]", err)
        for old, new in (("Mapping[str, object], metaclass=abc.ABCMeta", "Mapping[int, object], metaclass=abc.ABCMeta"),
                         ("def copy(self) -> Self", "def copy(self) -> Any"),
                         ("    Mapping as Mapping,", "    Sequence as Mapping,"),
                         ("def __delitem__(self, k: Never)", "def __delitem__(self, k: str)")):
            with self.subTest(change=old):
                self.assertIn(old, original)
                extension.write_text(original.replace(old, new, 1))
                self.assertEqual(probe(changed), REFUSAL)
                code, out, err = probe(changed, "--explain-interface", "typing_extensions:_TypedDict")
                self.assertEqual((code, out), (3, ""))
                self.assertIn("typing_extensions.pyi:233:25:", err)
                self.assertIn(f"[supplied roots: {ROOT_FAILURE} at row 543]", err)
        extension.write_text(original.replace("    _Alias,", "    _Alias as _Alias,"))
        private(changed, "exported")
        extension.write_text(original)
        peer = changed / "_decimal.pyi"
        original = peer.read_text()
        peer.write_text(original.replace("Decimal as Decimal", "Missing as Decimal"))
        self.assertEqual(probe(changed), REFUSAL)
        self.assertIn("unresolved interface identity", probe(changed, "--explain-interface", "_decimal:Decimal")[2])
        peer.write_text(original)
        self.assertIn("_decimal:Decimal -> decimal:Decimal", probe(changed, "--explain-interface", "_decimal:Decimal")[2])


if __name__ == "__main__":
    unittest.main()
