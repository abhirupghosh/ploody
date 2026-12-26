"""Offline Linux/x86-64 fixture replay. No mypy import or checkout required."""

import argparse
import gzip
import hashlib
import json
import re
import subprocess
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from oracle import ANSWER, PIN, PREFIX, SIZE

NODE_HASH = "095c2685b9e425f7a8e643289ba26eb27904545ed548b38644412be38555e429"
OUTCOMES = (
    "exact",
    "mismatch",
    "unsupported",
    "crash",
    "timeout",
    "unadapted",
    "oracle_failure",
    "skip",
    "xfail",
    "xpass",
)
LIBS = ("/lib/x86_64-linux-gnu/libc.so.6", "/lib64/ld-linux-x86-64.so.2")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(path, phase):
    data = json.loads(path.read_bytes())
    nodes = sorted([*data["rows"], *data["other"]])
    if (
        data["phase"] != phase
        or data["pin"] != PIN
        or len(data["rows"]) != SIZE
        or any(k.startswith(PREFIX) != (k in data["rows"]) for k in nodes)
        or sha(("\n".join(nodes) + "\n").encode()) != NODE_HASH
    ):
        raise ValueError("Invalid pin, phase or inventory")
    return data


def inputs(row, defaults):
    # Only adapt the single-run contract. Never approximate a configuration
    # or give credit for a final diagnostic without its other assertions.
    runs = row["runs"]
    if len(runs) != 1 or runs[0]["step"] or row["cache"] or row["deletes"]:
        return "incremental/cache"
    if any(row[k] for k in ("artifacts", "targets", "stale", "rechecked")):
        return "artifacts/internals"
    run = runs[0]
    if run["sources"] != [["__main__", "main"]]:
        return "module roots"
    opts = run["options"]
    flags = []
    if opts["warn_return_any"]:
        flags = ["--warn-return-any"]
        defaults = dict(
            defaults, warn_return_any=True, error_summary=True, python_executable=None
        )
    if opts != defaults or re.search(r"# (?:cmd\d*|flags\d+):", row["main"]):
        return "options"
    files = {"main.py": row["main"]}
    for path, text in row["files"].items():
        p = Path(path)
        if not p.is_relative_to("tmp") or p.suffix not in (".py", ".pyi"):
            return "config/non-source"
        files[path] = text
    for path, text in run.get("stubs", {}).values():
        local = re.sub(r"^.*/mypy-test-[^/]+/(?=tmp/)", "", path)
        if local in files and files[local] == text:
            continue
        if "/test-data/unit/lib-stub/" not in path:
            return "external stub"
        files["stubs/" + path.split("/test-data/unit/lib-stub/")[1]] = text
    if any(
        ".." in Path(p).parts or Path(p).is_absolute() or str(Path(p)) != p
        for p in files
    ):
        return "unsafe path"
    if any(ANSWER.search(s) for s in files.values()):
        return "residual annotation"
    return files, flags


def execute(binary, files, flags, expected, exit_code):
    if any(
        not name or Path(name).is_absolute() or ".." in Path(name).parts
        for name in files
    ):
        raise ValueError("Invalid replay path")
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            path = Path(tmp, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode())
        cmd = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session"]
        for lib in LIBS:
            cmd.extend(["--ro-bind", lib, lib])
        cmd.extend(
            [
                "--ro-bind",
                binary,
                "/check",
                "--ro-bind",
                tmp,
                "/work",
                "--chdir",
                "/work",
                "/check",
                "--fixture",
                *flags,
                "main.py",
            ]
        )
        try:
            p = subprocess.run(
                cmd,
                env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=5,
            )
        except subprocess.TimeoutExpired as e:
            return "timeout", streams(e.stdout or b"", e.stderr or b"", None)
    actual = streams(p.stdout, p.stderr, p.returncode)
    if p.stderr.startswith(b"bwrap:"):
        raise RuntimeError(actual)
    if p.returncode < 0 or p.returncode >= 128:
        return "crash", actual
    if (p.returncode, p.stdout, p.stderr) == (3, b"", b"UNSUPPORTED\n"):
        return "unsupported", actual
    ok = (
        p.stderr == b"SUPPORTED\n"
        and p.stdout == expected.encode()
        and p.returncode == exit_code
    )
    return "exact" if ok else "mismatch", actual


def streams(out, err, code):
    return dict(
        stdout=out.decode(errors="surrogateescape"),
        stderr=err.decode(errors="surrogateescape"),
        exit=code,
    )


def expectation(run):
    output = "".join(line + "\n" for line in run["expected"])
    status = (
        2
        if run.get("blocker")
        else int(any(": error:" in line for line in run["expected"]))
    )
    return dict(stdout=output, stderr="SUPPORTED\n", exit=status)


def score(binary, before, after, defaults, blobs):
    info = dict(
        upstream=before["status"],
        sanitized=after["status"],
        expected=[expectation(r) for r in before["runs"]],
    )
    if before["status"] != "passed":
        return dict(info, status=before["status"])
    fields = ("expected", "blocker", "diagnostics", "step")

    def relative(p):
        return re.sub(r"^/tmp/mypy-test-[^/]+/", "", p)

    def signature(row):
        # Configured search paths resolve under a different pytest temp
        # directory on each run. Never rewrite diagnostic bytes.
        result = []
        for run in row["runs"]:
            opts = run.get("options", {}).copy()
            if "mypy_path" in opts:
                opts["mypy_path"] = [relative(p) for p in opts["mypy_path"]]
            sources = [
                (module, relative(path)) for module, path in run.get("sources", [])
            ]
            result.append((opts, sources, [run.get(k) for k in fields]))
        return result

    if after["status"] != "passed" or signature(before) != signature(after):
        return dict(
            info,
            status="oracle_failure",
            reason="sanitization drift",
            observed=[r.get("diagnostics") for r in after["runs"]],
        )
    adapted = inputs(after, defaults)
    if isinstance(adapted, str):
        return dict(info, status="unadapted", reason=adapted)
    files, flags = adapted
    tree = {}
    for path, text in files.items():
        key = sha(text.encode())
        blobs[key] = text
        tree[path] = key
    expected = info["expected"][0]
    state, actual = execute(binary, files, flags, expected["stdout"], expected["exit"])
    return dict(
        info,
        status=state,
        actual=actual,
        flags=flags,
        inputs=tree,
    )


def controls(binary):
    # A probe may be explicitly unsupported or correctly diagnosed, never clean.
    results = {}
    for name, (code, expected) in {
        "missing_import": (
            "import missing_ploody_module\n",
            'main:1: error: Cannot find implementation or library stub for module named "missing_ploody_module"\n'
            "main:1: note: See https://mypy.readthedocs.io/en/stable/running_mypy.html#missing-imports\n",
        ),
        "silent_skip": (
            "x: int = 'wrong'\nunknown_call()\n",
            'main:1: error: Incompatible types in assignment (expression has type "str", variable has type "int")\n'
            'main:2: error: Name "unknown_call" is not defined\n',
        ),
    }.items():
        status, actual = execute(binary, {"main.py": code}, [], expected, 1)
        results[name] = dict(status=status, actual=actual, expected=expected)
        if status not in ("unsupported", "exact"):
            raise ValueError(f"Unsafe response for {name}: {actual}")
    return results


def summarize(rows):
    counts = defaultdict(Counter)
    reasons = Counter()
    for node, row in rows.items():
        feature = node.split("::")[2]
        for name in ("all", feature):
            counts[name][row["status"]] += 1
            counts[name]["total"] += 1
            if "actual" in row:
                counts[name]["executed"] += 1
        if "reason" in row:
            reasons[row["reason"]] += 1
    return {
        key: {k: c[k] for k in ("total", "executed", *OUTCOMES)}
        for key, c in counts.items()
    }, reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("binary", "original", "sanitized", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    before = load(args.original, "original")
    after = load(args.sanitized, "sanitized")
    for field in ("dependencies", "requirements", "python", "other"):
        if before[field] != after[field]:
            raise ValueError(f"Environment mismatch: {field}")
    lock = Path(__file__).with_name("linux.lock").read_bytes()
    pinned = dict(line.split()[0].split("==") for line in lock.decode().splitlines())
    if (
        before["dependencies"] != pinned
        or before["requirements"]
        != "caa4483d30433aa4c7199cb06dc0c512d6768d4f20eabebdb4c76b64e842c9b1"
    ):
        raise ValueError("Unexpected upstream dependencies")
    binary = args.binary.resolve()
    digest = sha(binary.read_bytes())
    probes = controls(binary)
    defaults = after["rows"][PREFIX + "check-basic.test::testEmptyFile"]["runs"][0][
        "options"
    ]
    if (
        defaults["native_parser"]
        or defaults["num_workers"]
        or defaults["python_version"] != [3, 9]
    ):
        raise ValueError("Unexpected fixture defaults")
    rows = {}
    blobs = {}
    for node in sorted(before["rows"]):
        rows[node] = score(
            binary, before["rows"][node], after["rows"][node], defaults, blobs
        )
    if sha(binary.read_bytes()) != digest:
        raise ValueError("Binary changed during replay")
    counts, reasons = summarize(rows)
    args.output.mkdir(parents=True, exist_ok=True)
    report = dict(rows=rows, other=after["other"], blobs=blobs)
    # Redact only the checkout prefix in unexecuted plugin expectations.
    for row in rows.values():
        if row["status"] == "unadapted":
            for expected in row["expected"]:
                expected["stdout"] = re.sub(
                    r'/[^ "]+/test-data/unit/plugins/',
                    "<mypy>/test-data/unit/plugins/",
                    expected["stdout"],
                )
    packed = gzip.compress(json.dumps(report, sort_keys=True).encode(), mtime=0)
    (args.output / "nodes.json.gz").write_bytes(packed)
    summary = dict(
        pin=PIN,
        binary=digest,
        controls=probes,
        totals=counts.pop("all"),
        upstream=Counter(r["upstream"] for r in rows.values()),
        sanitized=Counter(r["sanitized"] for r in rows.values()),
        reasons=reasons,
        features=counts,
        inventory=NODE_HASH,
        lock=sha(lock),
        nodes_sha256=sha(packed),
        other=Counter(after["other"].values()),
        python=after["python"],
        dependencies=after["dependencies"],
        requirements=after["requirements"],
    )
    (args.output / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n"
    )
    print(summary["totals"])


if __name__ == "__main__":
    main()
