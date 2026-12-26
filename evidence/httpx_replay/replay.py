"""One public, cross-module call-site oracle. Never import HTTPX."""
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
CHECK = Path(os.getenv("PLOODY_CHECK", HERE.parents[1] / "check")).resolve()
REV = "26d48e0634e6ee9cdc0533996db289ce4b430177"
SHA256 = "41ce356ff41e37539b2abbb6b6b13b3f5c41d2c09422112e72074d2e96816e10"
API = "httpx/_utils.py"
CALLER = "httpx/_auth.py"
LINE = 240
SIGNATURE = "def unquote(value: str) -> str:"
STATES = {
    "original": SIGNATURE,
    "broken": "def unquote(value: str, quote: str) -> str:",
    "repaired": 'def unquote(value: str, quote: str = "") -> str:',
}
ARITY = {
    "mypy": "call-arg", "dmypy": "call-arg", "ty": "missing-argument",
    "pyright": "reportCallIssue", "basedpyright": "reportCallIssue",
    "pyrefly": "missing-argument",
}
MYPY = ["--config-file=", "--no-error-summary", "--cache-dir=/dev/null"]


def fetch(work):
    archive = work / "httpx.tar.gz"
    subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "60",
                    f"https://codeload.github.com/encode/httpx/tar.gz/{REV}",
                    "-o", archive], check=True)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise ValueError("HTTPX archive checksum mismatch")
    with tarfile.open(archive) as source:
        source.extractall(work, filter="data")
    return work / f"httpx-{REV}"


def run(root, *args):
    return subprocess.run(args, cwd=root, text=True, capture_output=True, timeout=60,
                          env={**os.environ, "MYPYPATH": "", "NO_COLOR": "1"})


def diagnostics(tool, proc, root):
    if proc.returncode not in (0, 1) or (proc.stderr and tool != "pyrefly"):
        raise RuntimeError(proc)
    if tool == "dmypy":
        rows = []
        for line in proc.stdout.splitlines():
            match = re.fullmatch(r"(.+?):(\d+): (error|note|warning): (.*?)(?:  \[(\S+)\])?", line)
            if not match:
                raise ValueError(line)
            path, number, level, message, code = match.groups()
            rows.append((path, int(number), code, level, message))
    elif tool == "mypy":
        rows = [(d["file"], d["line"], d["code"], d["severity"], d["message"])
                for d in map(json.loads, proc.stdout.splitlines())]
    elif tool in ("pyright", "basedpyright"):
        rows = [(str(Path(d["file"]).relative_to(root)),
                 d["range"]["start"]["line"] + 1 if "range" in d else None,
                 d.get("rule"), d["severity"], d["message"])
                for d in json.loads(proc.stdout)["generalDiagnostics"]]
    elif tool == "pyrefly":
        rows = [(d["path"], d["line"], d["name"], d["severity"], d["description"])
                for d in json.loads(proc.stdout)["errors"]]
    else:
        rows = []
        report, = json.loads(proc.stdout)["runs"]
        for d in report["results"]:
            loc = d["locations"][0]["physicalLocation"]
            path = Path(unquote(urlsplit(loc["artifactLocation"]["uri"]).path))
            rows.append((str(path.relative_to(root)), loc["region"]["startLine"],
                         d["ruleId"], d["level"], d["message"]["text"]))
    if bool(proc.returncode) != any(row[3] == "error" for row in rows):
        raise RuntimeError(proc)
    return rows


def score(tool, phase, rows):
    if rows is None:
        return {"unsupported": True, "hits": None, "misses": None, "false_alarms": None}
    expected = phase == "broken"
    errors = [code for path, line, code, level, _ in rows
              if (path, line, level) == (CALLER, LINE, "error")]
    hits = int(expected and ARITY[tool] in errors)
    return {"unsupported": False, "hits": hits, "misses": int(expected) - hits,
            "false_alarms": len(errors) - hits}


def probe(root):
    # Keep the joint invocation distinct from per-file support probes.
    markers = {}
    for paths in ([API, CALLER], [API], [CALLER]):
        p = run(root, CHECK, "--cli", *paths)
        if (p.returncode, p.stdout, p.stderr) != (3, "", "UNSUPPORTED\n"):
            raise RuntimeError(f"Review ploody support and project adapter: {p}")
        markers[" ".join(paths)] = [p.returncode, p.stdout, p.stderr]
    return {"probes": markers, **score("ploody", None, None)}


def replay(root):
    api = root / API
    caller = root / CALLER
    original = api.read_text()
    unchanged = caller.read_bytes()
    if (original.count(SIGNATURE) != 1 or
            unchanged.splitlines()[LINE - 1].strip() != b"header_dict[key] = unquote(value)"):
        raise ValueError("HTTPX anchors changed")
    (root / "pyrefly.toml").touch()
    commands = {
        "mypy": [sys.executable, "-m", "mypy", *MYPY, "--output=json", "--no-incremental"],
        "dmypy": ["dmypy", "check"],
        "ty": ["ty", "check", "--python", sys.prefix, "--output-format", "sarif"],
        "pyright": ["pyright", "--pythonpath", sys.executable, "--outputjson"],
        "basedpyright": ["basedpyright", "--pythonpath", sys.executable, "--outputjson"],
        "pyrefly": ["pyrefly", "check", "-c", "pyrefly.toml", "--output-format", "json",
                    "--python-interpreter-path", sys.executable],
    }
    revision = run(CHECK.parent, "git", "rev-parse", "HEAD")
    revision.check_returncode()
    results = {"httpx": REV, "ploody_checkout": revision.stdout.strip(), "caller_sha256": hashlib.sha256(unchanged).hexdigest(),
               "python": sys.version.split()[0],
               "versions": {name: run(root, name, "--version").stdout.strip()
                            for name in commands if name != "dmypy"}}
    raw = {}
    initial = {}
    run(root, "dmypy", "start", "--", *MYPY).check_returncode()
    try:
        for phase, signature in STATES.items():
            if phase != "original":
                api.write_text(original.replace(SIGNATURE, signature))
            state = {"ploody": probe(root)}
            raw[phase] = {}
            for tool, command in commands.items():
                proc = run(root, *command, API, CALLER)
                rows = diagnostics(tool, proc, root)
                raw[phase][tool] = [proc.returncode, proc.stdout.replace(str(root), "/HTTPX"),
                                    proc.stderr.replace(str(root), "/HTTPX")]
                locations = {(p, n, code, level) for p, n, code, level, _ in rows}
                initial.setdefault(tool, locations)
                state[tool] = {
                    "exit": proc.returncode, "findings": len(rows),
                    "added": sorted(locations - initial[tool], key=str),
                    "removed": sorted(initial[tool] - locations, key=str),
                    **score(tool, phase, rows),
                }
            if caller.read_bytes() != unchanged:
                raise ValueError("caller changed")
            results[phase] = state
    finally:
        run(root, "dmypy", "stop").check_returncode()
    return results, raw


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        report, raw = replay(fetch(Path(tmp)))
    print(json.dumps(report, indent=2))
    if os.getenv("HTTPX_RAW"):
        Path(os.environ["HTTPX_RAW"]).write_text(json.dumps(raw, indent=2) + "\n")
    baseline = json.loads((HERE / "results.json").read_text())
    for phase in STATES:
        for tool in ARITY:
            for field in ("hits", "misses", "false_alarms"):
                if report[phase][tool][field] != baseline[phase][tool][field]:
                    raise SystemExit(f"{phase}: {tool} {field} changed")
