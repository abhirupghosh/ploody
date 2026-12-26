# /// script
# requires-python = "==3.12.*"
# dependencies = [
#   "pyright==1.1.414", "nodeenv==1.12.0", "typing-extensions==4.16.0",
#   "basedpyright==1.40.3", "nodejs-wheel-binaries==24.19.0", "pyrefly==1.5.3",
# ]
# ///
"""Emit the packaging #853 comparison as JSON; never execute packaging."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

from challenge import DIGESTS, PACKAGE, ROOT, fetch, run


def commands():
    for name in ("pyright", "basedpyright"):
        yield name, [name, "--pythonversion", "3.12", "--pythonpath", sys.executable,
                     "--outputjson", PACKAGE]
    fly = ["pyrefly", "check", "--python-version", "3.12", "--summary",
           "--python-interpreter-path", sys.executable, "--output-format", "json"]
    yield "pyrefly", [*fly, PACKAGE]
    yield "pyrefly-default", [*fly, "--preset", "default", PACKAGE]


def result(work, name, status, stdout, stderr):
    if status not in (0, 1):
        raise ValueError(f"{name} failed ({status}): {stderr}")
    data = json.loads(stdout)
    errors = []
    if name.startswith("pyrefly"):
        count = re.search(r"\b(\d+) modules? \(", stderr)
        if not count:
            raise ValueError(f"No module count: {stderr}")
        files = int(count[1])
        for d in data["errors"]:
            if d["severity"] == "error":
                errors.append((d["path"], d["line"], d["column"], d["name"], d["description"]))
        warnings = sum(d["severity"] == "warn" for d in data["errors"])
    else:
        summary = data["summary"]
        files = summary["filesAnalyzed"]
        warnings = summary["warningCount"]
        for d in data["generalDiagnostics"]:
            if d["severity"] == "error":
                path = Path(d["file"]).relative_to(work).as_posix()
                start = d["range"]["start"]
                errors.append((path, start["line"] + 1, start["character"] + 1,
                               d["rule"], d["message"]))
        if len(errors) != summary["errorCount"]:
            raise ValueError(f"{name}: inconsistent error count")
    if files != 16 or status != int(bool(errors)):
        raise ValueError(f"{name}: {files} files, {len(errors)} errors, exit {status}: {stderr}")
    return {"exit": status, "files": files, "warnings": warnings, "error_count": len(errors),
            "errors": [f"{p}:{line}:{col}: [{rule}] {msg}"
                       for p, line, col, rule, msg in sorted(errors)]}


def replay(work, refs, raw_dir=None):
    parent, patch = [fetch(work, ref, digest)
                     for ref, digest in zip(refs, DIGESTS, strict=True)]
    shutil.copytree(parent, work / PACKAGE)
    paths = sorted(p.relative_to(parent) for p in parent.rglob("*.py"))
    if len(paths) != 16 or paths != sorted(p.relative_to(patch) for p in patch.rglob("*.py")):
        raise ValueError("Unexpected Python source set")
    changed = [p for p in paths if (parent / p).read_bytes() != (patch / p).read_bytes()]
    if changed != [Path("metadata.py"), Path("tags.py"), Path("version.py")]:
        raise ValueError(f"Unexpected patch: {changed}")
    runs = {}
    for phase, source in (("parent", parent), ("patch", patch), ("revert", parent)):
        for path in changed:
            shutil.copyfile(source / path, work / PACKAGE / path)
        runs[phase] = {}
        for name, args in commands():
            status, stdout, stderr = run(work, *args)
            if raw_dir:
                record = {"argv": list(map(str, args)), "exit": status,
                          "stdout": stdout, "stderr": stderr}
                (raw_dir / f"{phase}-{name}.json").write_text(json.dumps(record, indent=2))
            runs[phase][name] = result(work, name, status, stdout, stderr)
    if runs["revert"] != runs["parent"]:
        raise ValueError("Revert did not reproduce parent diagnostics")
    return {"refs": refs, "runs": runs}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, help="new directory for unmodified CLI output")
    args = parser.parse_args()
    if args.raw_dir:
        args.raw_dir.mkdir()
    refs = json.loads((ROOT / "evidence/raw.json").read_text())["refs"]
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(replay(Path(tmp).resolve(), refs, args.raw_dir), indent=2, ensure_ascii=False))
