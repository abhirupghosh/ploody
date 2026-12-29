"""Two unchanged callers with typed substitutes. Not a Tomli-W project replay."""
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import shlex
import subprocess
import sys
import tarfile
import tempfile

from common import ENV, FLAGS, ROOT

REV = "a8f80172ba16fe694e37f6e07e6352ecee384c58"
DIGEST = "e09178f7ba1fa808e4d3091615ddd76cd8317fe9d8ac324d80e792f75868c7b3"
CALLERS = ("tests/test_invalid.py", "tests/test_style.py")
WRITER = """from typing import Any, Mapping
def dump(obj: Mapping[str, Any], fp: object) -> None: ...
def dumps(obj: Mapping[str, Any], /, *, multiline_strings: bool = False, indent: int = 4) -> str: ...
"""
STUBS = {
    "tomli.pyi": """from typing import Any
def loads(s: str) -> dict[str, Any]: ...
""",
    "datetime.pyi": """from typing import ClassVar
class timezone:
    utc: ClassVar[timezone]
class time:
    def __init__(self, hour: int, minute: int, second: int, *, tzinfo: timezone) -> None: ...
""",
    "pytest.pyi": """class Info:
    value: object
class Manager:
    def __enter__(self) -> Info: ...
    def __exit__(self, kind: object, value: object, tb: object) -> None: ...
def raises(expected: object) -> Manager: ...
""",
}


def prepare(root):
    archive = root / "source.tar.gz"
    subprocess.run(["curl", "-fsSL", "--retry", "2", "-o", archive,
                    f"https://codeload.github.com/hukkin/tomli-w/tar.gz/{REV}"], check=True)
    if sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise SystemExit("Source archive changed")
    with tarfile.open(archive) as source:
        for path in (*CALLERS, "tests/__init__.py", "src/tomli_w/__init__.py"):
            dest = root / path.removeprefix("src/")
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(source.extractfile(f"tomli-w-{REV}/{path}").read())
    for path, text in STUBS.items():
        (root / path).write_text(text)
    (root / "empty.ini").write_text("[mypy]\n")


def diagnostic(path, line):
    where = f"{path}:{line}:9"
    return (f'{where}: error: Unexpected keyword argument "indent" for "dumps"  [call-arg]\n'
            f'{where}: note: "dumps" defined in "tomli_w._writer"\n')


def probe(root):
    prepare(root)
    invalid = diagnostic(CALLERS[0], 22)
    style = diagnostic(CALLERS[1], 280) + diagnostic(CALLERS[1], 293)
    commands = {
        "native": [str(ROOT.parent / "check"), "--cli"],
        "mypy": [sys.executable, "-I", "-m", "mypy", *FLAGS, "--no-incremental",
                 "--cache-dir=/dev/null", "--no-site-packages"],
    }
    for phase in ("original", "renamed", "restored"):
        broken = phase == "renamed"
        definition = WRITER.replace("indent:", "indent_width:") if broken else WRITER
        (root / "tomli_w/_writer.pyi").write_text(definition)
        for callers, errors in ((CALLERS, style + invalid), (CALLERS[::-1], invalid + style)):
            expected = errors.encode() if broken else b""
            for name, command in commands.items():
                args = [*command, "--check-untyped-defs", *callers]
                print(phase, shlex.join(args))
                run = subprocess.run(args, cwd=root, env=ENV, capture_output=True, timeout=60)
                print(run.stdout.decode(), end="")
                stderr = b"SUPPORTED\n" if name == "native" else b""
                if (run.returncode, run.stderr, run.stdout) != (int(broken), stderr, expected):
                    raise SystemExit(f"Unexpected {name} result: {run}")
            print(phase, callers, "identical stdout")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or version("mypy") != "1.20.2":
        raise SystemExit("Use Python 3.12 and mypy 1.20.2")
    with tempfile.TemporaryDirectory() as tmp:
        probe(Path(tmp))
