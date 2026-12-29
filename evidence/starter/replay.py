"""Development regression only. Never import or execute the downloaded project."""
import argparse
import difflib
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
REV = "75f792effaedaa5f054a84f856755f29f3151838"
ARCHIVE = "91a02271ab2229f5358ce44dfb3e053e17ce8f2632a31cc3335d9bff9646f442"

EDITS = (
    ("broken", "repaired", "tests/test_main.py",
     b"add_numbers(2, 3)", b'add_numbers("2", 3)'),
    ("api_broken", "api_repaired", "src/add_number/main.py",
     b"def add_numbers(first: float,", b"def add_numbers(first: bool,"),
)


def run(root, *cmd):
    result = subprocess.run(
        cmd, cwd=root, capture_output=True, text=True, timeout=60,
        env={**os.environ, "MYPYPATH": "", "NO_COLOR": "1"},
    )
    return dict(exit=result.returncode, stdout=result.stdout, stderr=result.stderr)


def manifest(root):
    files = {str(p.relative_to(root)): sha256(p.read_bytes()).hexdigest()
             for p in sorted(root.rglob("*")) if p.is_file() and p.suffix in {".py", ".pyi"}}
    if len(files) != 4:
        raise SystemExit(f"Unexpected manifest: {files}")
    return files


def measure(root, checker):
    files = manifest(root)

    def native(*paths):
        result = run(root, checker, "--cli", *paths)
        if result["exit"] == 3:
            result["explain"] = run(root, checker, "--cli", "--explain-unsupported", *paths)
        return result

    oracle = run(root, sys.executable, "-I", "-m", "mypy", "--config-file=",
                 "--check-untyped-defs", "--show-column-numbers", "--no-error-summary",
                 "--python-version", "3.12", "--no-incremental", "--cache-dir=/dev/null",
                 *files)
    return dict(files=files, mypy=oracle, project=native(*files),
                individual={path: native(path) for path in files})


def replay(work, checker):
    archive = work / "source.tar.gz"
    subprocess.run(["curl", "-fsSL", "--retry", "2", "-o", archive,
                    f"https://codeload.github.com/ephsharp/add-number/tar.gz/{REV}"], check=True)
    if sha256(archive.read_bytes()).hexdigest() != ARCHIVE:
        raise SystemExit("Source archive changed")
    with tarfile.open(archive) as source:
        source.extractall(work, filter="data")
    root = work / f"add-number-{REV}"
    states = {"original": measure(root, checker)}

    def experiment(phase, repair, path, before, after):
        copy = shutil.copytree(root, work / phase)
        target = copy / path
        saved = target.read_bytes()
        if saved.count(before) != 1:
            raise SystemExit(f"Unexpected edit site: {path}")
        changed = saved.replace(before, after)
        target.write_bytes(changed)
        states[phase] = measure(copy, checker)
        expected = {**states["original"]["files"], path: sha256(changed).hexdigest()}
        if states[phase]["files"] != expected or expected == states["original"]["files"]:
            raise SystemExit(f"{phase}: expected only {path} to change")
        target.write_bytes(saved)
        states[repair] = measure(copy, checker)
        if states[repair] != states["original"]:
            raise SystemExit(f"{repair}: did not restore all hashes and results")

    for edit in EDITS:
        experiment(*edit)
    oracle = states["api_broken"]["mypy"]
    if oracle["exit"] != 1 or not any(
        line.startswith("tests/test_main.py:") and 'Argument 1 to "add_numbers"' in line
        and line.endswith("[arg-type]") for line in oracle["stdout"].splitlines()
    ):
        raise SystemExit("Missing reference diagnostic in the unchanged caller")
    return states


def verify_projects(states):
    for phase, state in states.items():
        oracle = state["mypy"]
        if oracle["stderr"] or state["project"] != {**oracle, "stderr": "SUPPORTED\n"}:
            raise SystemExit(f"Project mismatch: {phase}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checker", type=Path, default=HERE.parents[1] / "check")
    parser.add_argument("--dump", action="store_true")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or version("mypy") != "1.20.2":
        raise SystemExit("Requires Python 3.12 and mypy 1.20.2")
    with tempfile.TemporaryDirectory() as tmp:
        states = replay(Path(tmp), args.checker.resolve())
    actual = json.dumps(states, indent=2) + "\n"
    if args.dump:
        print(actual, end="")
        return
    expected = (HERE / "raw.json").read_text()
    if actual != expected:
        sys.stderr.writelines(difflib.unified_diff(expected.splitlines(True), actual.splitlines(True)))
        raise SystemExit("Starter observations changed")
    verify_projects(states)
    for phase, state in states.items():
        oracle = state["mypy"]
        print(f"{phase}: exact project diagnostics, exit {oracle['exit']}")


if __name__ == "__main__":
    main()
