# /// script
# requires-python = "==3.12.*"
# dependencies = [
#   "mypy==1.20.2", "mypy-extensions==1.1.0", "pathspec==1.0.0",
#   "librt==0.8.0", "typing-extensions==4.15.0", "ty==1.5.0",
#   "pyright==1.1.414", "nodeenv==1.12.0", "basedpyright==1.40.3",
#   "nodejs-wheel-binaries==24.19.0", "pyrefly==1.5.3",
# ]
# ///
"""Untimed development comparison; never install or run the project."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

from replay import ARCHIVE, HERE, REV, measure, run, sha256


MYPY = ["--config-file=", "--check-untyped-defs", "--show-column-numbers",
        "--no-error-summary", "--python-version", "3.12", "--cache-dir=/dev/null"]


def commands():
    yield "ty", ["ty", "check", "--python-version", "3.12", "--python", sys.executable]
    for name in ("pyright", "basedpyright"):
        yield name, [name, "--pythonversion", "3.12", "--pythonpath", sys.executable]
    fly = ["pyrefly", "check", "--python-version", "3.12",
           "--python-interpreter-path", sys.executable]
    yield "pyrefly", fly
    yield "pyrefly-default", [*fly, "--preset", "default"]


def compare(work, checker, reference):
    archive = work / "source.tar.gz"
    subprocess.run(["curl", "-fsSL", "--retry", "2", "-o", archive,
                    f"https://codeload.github.com/ephsharp/add-number/tar.gz/{REV}"], check=True)
    if sha256(archive.read_bytes()).hexdigest() != ARCHIVE:
        raise SystemExit("Source archive changed")
    with tarfile.open(archive) as source:
        source.extractall(work, filter="data")
    original = work / f"add-number-{REV}"
    files = sorted(reference["original"]["files"])
    scopes = {"project": files, **{path: [path] for path in files}}
    results = {"work": str(work), "daemons": {}, "states": {}}

    def experiment(edit, restore, path, before, after):
        root = shutil.copytree(original, work / edit)
        target = root / path
        saved = target.read_bytes()
        if saved.count(before) != 1:
            raise SystemExit(f"Unexpected edit site: {path}")
        daemons = results["daemons"][edit] = {}
        clients = {}
        try:
            for index, (scope, paths) in enumerate(scopes.items()):
                client = ["dmypy", "--status-file", str(work / f"{edit}-{index}.json")]
                clients[scope] = client
                daemons[scope] = {
                    "start": run(root, *client, "start", "--", *MYPY),
                    "prime": run(root, *client, "check", *paths),
                }

            def check(phase):
                state = measure(root, checker)
                if state["files"] != reference[phase]["files"]:
                    raise SystemExit(f"Unexpected manifest in {phase}")
                results["states"][phase] = state
                state["comparisons"] = {}
                for scope, paths in scopes.items():
                    probes = {}
                    state["comparisons"][scope] = probes
                    if scope != "project":
                        probes["mypy"] = run(root, sys.executable, "-I", "-m", "mypy",
                                             *MYPY, "--no-incremental", *paths)
                    probes["dmypy"] = run(root, *clients[scope], "check", *paths)
                    for name, command in commands():
                        probes[name] = run(root, *command, *paths)

            if edit == "broken":
                check("original")
            target.write_bytes(saved.replace(before, after))
            check(edit)
            target.write_bytes(saved)
            check(restore)
        finally:
            for scope, outcome in daemons.items():
                outcome["stop"] = run(root, *clients[scope], "stop")

    experiment("broken", "repaired", "tests/test_main.py",
               b"add_numbers(2, 3)", b'add_numbers("2", 3)')
    experiment("api_broken", "api_repaired", "src/add_number/main.py",
               b"def add_numbers(first: float,", b"def add_numbers(first: bool,")
    return results


def portable(data):
    return json.dumps(data, sort_keys=True).replace(data["work"], "<work>")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checker", type=Path, default=HERE.parents[1] / "check")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    for key in ("PYTHONPATH", "PYTHONHOME", "MYPYPATH"):
        os.environ.pop(key, None)
    os.environ["PYRIGHT_PYTHON_FORCE_VERSION"] = "1.1.414"
    reference = json.loads((HERE / "raw.json").read_text())
    expected = json.loads((HERE / "comparison.json").read_text())
    if args.out.exists():
        parser.error("--out must name a new file")
    with tempfile.TemporaryDirectory() as tmp:
        results = compare(Path(tmp), args.checker.resolve(), reference)
    with args.out.open("x") as out:
        json.dump(results, out, indent=2)
        out.write("\n")
    for phase, state in results["states"].items():
        if {k: state[k] for k in reference[phase]} != reference[phase]:
            raise SystemExit(f"Original replay mismatch: {phase}")
    if portable(results) != portable(expected):
        raise SystemExit(f"Comparison changed; inspect {args.out}")
    print("All five states and both daemon histories reproduced")


if __name__ == "__main__":
    main()
