"""Replay the source change without touching a checkout or running upstream code."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path("src/packaging")
DIGESTS = [
    "e03c31f5658518b11c44005dbe584727d5199dccc2f7b7e862cd480ed05069f2",
    "81b3eef35cc4d3430d360e36aae35e4b176a8ec31a57ea671ac921dc440105ff",
]


def fetch(work, rev, digest):
    archive = work / f"{rev}.tar.gz"
    subprocess.run(["curl", "-fsSL", "--retry", "2",
                    f"https://codeload.github.com/pypa/packaging/tar.gz/{rev}",
                    "-o", archive], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise SystemExit(f"Unexpected packaging archive: {rev}")
    with tarfile.open(archive) as source:
        source.extractall(work, filter="data")
    return work / f"packaging-{rev}" / PACKAGE


def run(work, *args):
    proc = subprocess.run(args, cwd=work, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "MYPYPATH": "", "NO_COLOR": "1"})
    return [proc.returncode, proc.stdout, proc.stderr]


def grouped(result):
    code, stdout, stderr = result
    groups = {}
    for line in stdout.splitlines(keepends=True):
        groups.setdefault(line.split(":", 1)[0], []).append(line)
    return code, groups, stderr


def main():
    baseline = json.loads((ROOT / "evidence/raw.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        states = [fetch(work, rev, digest)
                  for rev, digest in zip(baseline["refs"], DIGESTS, strict=True)]
        (work / PACKAGE).mkdir(parents=True)
        for phase, i in [("parent", 0), ("patch", 1), ("revert", 0)]:
            for source in states[i].rglob("*"):
                if source.is_file():
                    target = work / PACKAGE / source.relative_to(states[i])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if not target.exists() or target.read_bytes() != source.read_bytes():
                        target.write_bytes(source.read_bytes())
            oracle = run(work, sys.executable, "-m", "mypy", "--config-file=",
                         "--show-column-numbers", "--no-error-summary", "--python-version",
                         "3.12", "--no-incremental", "--cache-dir=/dev/null", PACKAGE)
            if grouped(oracle) != grouped(baseline["oracle"][i]):
                raise SystemExit(f"{phase}: mypy diagnostics changed: {oracle}")
            files = sorted(p.relative_to(work) for p in (work / PACKAGE).rglob("*.py"))
            probes = {str(p): run(work, ROOT / "check", "--cli", p) for p in files}
            probes["all"] = run(work, ROOT / "check", "--cli", *files)
            supported = sum(probes[str(p)][2] == "SUPPORTED\n" for p in files)
            print(f"{phase}: mypy {oracle[1].count(': error:')} errors; "
                  f"ploody {supported}/{len(files)} files")
            if probes != baseline["blood"][i]:
                raise SystemExit(f"{phase}: ploody differs from pilot; review probes: {probes}")


if __name__ == "__main__":
    main()
