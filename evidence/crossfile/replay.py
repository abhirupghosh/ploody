"""Compare complete public Python trees without running downloaded project code."""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
PROJECTS = {
    "hukkin/tomli-w": (
        "a8f80172ba16fe694e37f6e07e6352ecee384c58",
        "e09178f7ba1fa808e4d3091615ddd76cd8317fe9d8ac324d80e792f75868c7b3",
    ),
    "vkama/hello-world-python": (
        "0dfb7c5b9af72f14b3b31fe3c4591ab1cd4fcf9e",
        "dc0b6a9a2ff01ee602052fd7efea0f62fb2966b49a1bdfbc3179fdb336407d9f",
    ),
    "ephsharp/add-number": (
        "75f792effaedaa5f054a84f856755f29f3151838",
        "91a02271ab2229f5358ce44dfb3e053e17ce8f2632a31cc3335d9bff9646f442",
    ),
}
WRITER = "src/tomli_w/_writer.py"


def fetch(work, repo):
    revision, digest = PROJECTS[repo]
    archive = work / "source.tar.gz"
    subprocess.run(["curl", "-fsSL", "--retry", "2", "-o", archive,
                    f"https://codeload.github.com/{repo}/tar.gz/{revision}"], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"Archive changed: {repo}")
    with tarfile.open(archive) as source:
        source.extractall(work, filter="data")
    return work / f"{repo.split('/')[1]}-{revision}"


def manifest(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.suffix in {".py", ".pyi"} and p.is_file()}


def run(root, *args):
    p = subprocess.run(args, cwd=root, capture_output=True, text=True, timeout=60,
                       env={**os.environ, "MYPYPATH": "", "NO_COLOR": "1"})
    return dict(exit=p.returncode, stdout=p.stdout, stderr=p.stderr)


def measure(root, checker, phase):
    files = manifest(root)
    project = run(root, checker, "--cli", *files)
    probes = {f: run(root, checker, "--cli", f) for f in files}
    supported = sum(p["stderr"] == "SUPPORTED\n" and p["exit"] in (0, 1)
                    for p in probes.values())
    result = dict(files=files, project=project, individual=probes)
    summary = f"{phase}: project exit {project['exit']}; isolated {supported}/{len(files)}"
    if phase != "screen":
        oracle = run(root, sys.executable, "-I", "-m", "mypy", "--config-file=",
                     "--check-untyped-defs", "--show-column-numbers", "--no-error-summary",
                     "--python-version", "3.12", "--no-incremental", "--cache-dir=/dev/null",
                     *files)
        result["mypy"] = oracle
        summary += f"; mypy exit {oracle['exit']}, {oracle['stdout'].count(': error:')} errors"
    print(summary, file=sys.stderr)
    return result


def replay(root, checker):
    writer = root / WRITER
    original = writer.read_bytes()
    before, marker, after = original.partition(b"def dumps(")
    body, end, rest = after.partition(b"def gen_table_chunks(")
    if not marker or not end or body.count(b"indent") != 2:
        raise SystemExit("Unexpected dumps definition")
    broken = before + marker + body.replace(b"indent", b"indent_width") + end + rest
    states = {}
    for phase, content in (("clean", original), ("broken", broken), ("repaired", original)):
        writer.write_bytes(content)
        states[phase] = measure(root, checker, phase)
    clean = states["clean"]
    if clean != states["repaired"] or clean["mypy"] != dict(exit=0, stdout="", stderr=""):
        raise SystemExit(f"Expected clean reference and exact restoration: {states}")
    changed = states["broken"]
    if changed["files"] != {**clean["files"], WRITER: hashlib.sha256(broken).hexdigest()}:
        raise SystemExit("Unexpected caller or file change")
    errors = changed["mypy"]
    if errors["exit"] != 1 or not any(
        line.startswith("tests/") and 'Unexpected keyword argument "indent"' in line
        for line in errors["stdout"].splitlines()
    ):
        raise SystemExit(f"Missing cross-file regression: {errors}")
    return states


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checker", type=Path, default=HERE.parents[1] / "check")
    parser.add_argument("--dump", action="store_true", help="print evidence instead of comparing")
    args = parser.parse_args()
    checker = args.checker.resolve(strict=True)
    results = {}
    for repo, (revision, _) in PROJECTS.items():
        print(repo, file=sys.stderr)
        with tempfile.TemporaryDirectory() as tmp:
            root = fetch(Path(tmp), repo)
            states = (replay(root, checker) if repo == "hukkin/tomli-w"
                      else {"screen": measure(root, checker, "screen")})
            results[repo] = dict(revision=revision, states=states)
    actual = json.dumps(results, indent=2) + "\n"
    if args.dump:
        print(actual, end="")
    else:
        expected = (HERE / "raw-f732e8e.json").read_text()
        if actual != expected:
            print("".join(difflib.unified_diff(expected.splitlines(True), actual.splitlines(True))))
            raise SystemExit("Evidence changed; review coverage and diagnostics before updating")


if __name__ == "__main__":
    main()
