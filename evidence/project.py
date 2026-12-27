"""Linux project benchmark. Only publish samples after the entire replay passes."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from challenge import DIGESTS, PACKAGE, ROOT, fetch, grouped, run

BIN = Path(sys.executable).parent
CHECK = ROOT / "check"
FLAGS = ["--config-file=", "--show-column-numbers", "--no-error-summary",
         "--python-version", "3.12"]
TY = [BIN / "ty", "check", "--python-version", "3.12", "--python", sys.executable,
      "--no-respect-ignore-files", "--output-format", "concise", PACKAGE]
PHASES = {"cold": 0, "edit": 1, "revert": 0}


def verify(result, fresh, label):
    if grouped(result) != grouped(fresh):
        raise RuntimeError(f"{label} differs from fresh diagnostics: {result}")


def semantic_overlap(result, patched):
    # Reviewed issue anchors for these snapshots, not a general rule translation.
    anchors = {("_manylinux.py", 188, "unresolved-import"): "missing _manylinux"}
    if not patched:
        anchors.update({
            ("metadata.py", 225, "invalid-assignment"): "payload str assignment",
            ("metadata.py", 230, "invalid-assignment"): "payload bytes assignment",
        })
    common, other = [], []
    for line in result[1].splitlines():
        if re.fullmatch(r"Found \d+ diagnostics?", line):
            continue
        match = re.fullmatch(r"src/packaging/([^:]+):(\d+):\d+: error\[([^]]+)\] .+", line)
        if not match:
            raise ValueError(line)
        file, row, rule = match.groups()
        issue = anchors.pop((file, int(row), rule), None)
        if issue:
            common.append(issue)
        else:
            other.append([file, int(row), rule])
    missing = list(anchors.values())
    if not patched:
        missing.extend(["ExceptionGroup redefinition", "get_payload overload"])
    return {"shared": common, "only_ty": other, "only_mypy": missing}


def sources(work, baseline):
    states = []
    for rev, digest in zip(baseline["refs"], DIGESTS, strict=True):
        root = fetch(work, rev, digest)
        states.append({PACKAGE / p.relative_to(root): p.read_bytes()
                       for p in root.rglob("*") if p.is_file()})
    before, after = states
    if before.keys() != after.keys():
        raise ValueError("Unexpected additions or deletions")
    changed = sorted(str(p) for p in before if before[p] != after[p])
    files = sorted(p for p in before if p.suffix == ".py")
    if changed != baseline["changed"] or len(files) != 16:
        raise ValueError("Unexpected project scope")
    return states, files


def write(work, state, phase):
    for name, data in state.items():
        path = work / name
        if not path.exists() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            # mypy compares integer-second mtimes; never reuse a previous edit's.
            stamp = 1700000000 + list(PHASES).index(phase)
            os.utime(path, (stamp, stamp))


def fresh_checks(work, states, files, baseline, checker=CHECK, *, include_probes=False):
    checks = {}
    for phase, index in PHASES.items():
        write(work, states[index], phase)
        oracle = run(work, BIN / "mypy", *FLAGS, "--no-incremental",
                     "--cache-dir=/dev/null", PACKAGE)
        verify(oracle, baseline["oracle"][index], phase)
        ty = run(work, *TY)
        if ty[0] != 1 or ty[2]:
            raise RuntimeError(ty)
        probes = {str(p): run(work, checker, "--cli", p) for p in files}
        project = run(work, checker, "--cli", *files)
        supported = []
        for name, result in probes.items():
            if result[2] == "SUPPORTED\n" and result[0] in (0, 1):
                supported.append(name)
            elif result != [3, "", "UNSUPPORTED\n"]:
                raise RuntimeError(result)
        if project != [3, "", "UNSUPPORTED\n"]:
            raise RuntimeError("Project support changed; review before timing ploody")
        checks[phase] = dict(mypy=oracle, ty=ty, overlap=semantic_overlap(ty, index),
                             ploody=project, supported=supported)
        if include_probes:
            checks[phase]["probes"] = probes
            if supported:
                checks[phase]["isolated_mypy"] = {
                    name: run(work, BIN / "mypy", *FLAGS, "--no-incremental",
                              "--cache-dir=/dev/null", name)
                    for name in supported
                }
    if checks["cold"] != checks["revert"]:
        raise RuntimeError("Fresh results changed after revert")
    return checks


def server_usage(pid):
    proc = Path("/proc") / str(pid)
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    ticks = int(fields[11]) + int(fields[12])
    hwm = next(line for line in (proc / "status").read_text().splitlines()
               if line.startswith("VmHWM:"))
    return ticks * 1000 / os.sysconf("SC_CLK_TCK"), int(hwm.split()[1])


def measure(work, command, fresh, server=None, cold=False):
    previous = server_usage(server.pid)[0] if server and not cold else 0
    start = time.perf_counter_ns()
    if cold:
        # The foreground daemon is owned and reaped by this trial.
        server.start()
    result = run(work, "/usr/bin/time", "-q", "-o", "usage", "-f", "%U %S %M", *command)
    wall = (time.perf_counter_ns() - start) / 1e6
    verify(result, fresh, command[0])
    user, system, rss = (work / "usage").read_text().split()
    cpu = (float(user) + float(system)) * 1000
    metrics = {"wall_ms": round(wall, 3), "peak_kib": int(rss)}
    if server:
        total, peak = server_usage(server.pid)
        cpu += total - previous
        metrics["client_peak_kib"] = metrics["peak_kib"]
        metrics["peak_kib"] = peak
    metrics["cpu_ms"] = round(cpu, 3)
    return metrics


class Daemon:
    def __init__(self, work):
        self.work = work
        self.proc = None

    @property
    def pid(self):
        return self.proc.pid

    def start(self):
        self.proc = subprocess.Popen(
            [BIN / "dmypy", "daemon", "--", *FLAGS, "--cache-dir", "server-cache"],
            cwd=self.work)
        deadline = time.monotonic() + 30
        status = self.work / ".dmypy.json"
        while not status.exists() or not status.read_bytes().endswith(b"\n"):
            if self.proc.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("dmypy failed to start")
            time.sleep(0.001)

    def stop(self):
        if self.proc is not None:
            try:
                if self.proc.poll() is None and (self.work / ".dmypy.json").exists():
                    run(self.work, BIN / "dmypy", "stop")
            finally:
                if self.proc.poll() is None:
                    self.proc.terminate()
                self.proc.wait(timeout=10)


def trial(work, states, files, checks, reverse):
    server = Daemon(work)
    commands = {
        "mypy": [BIN / "mypy", *FLAGS, "--cache-dir", "cli-cache", PACKAGE],
        "dmypy": [BIN / "dmypy", "check", PACKAGE],
    }
    pairs = {}
    try:
        for phase, index in PHASES.items():
            write(work, states[index], phase)
            fresh = checks[phase]
            pair = {}
            for name in sorted(commands, reverse=reverse):
                daemon = server if name == "dmypy" else None
                pair[name] = measure(work, commands[name], fresh["mypy"], daemon,
                                     daemon is not None and phase == "cold")
            verify(run(work, *TY), fresh["ty"], "ty")
            verify(run(work, CHECK, "--cli", *files), fresh["ploody"], "ploody")
            pairs[phase] = pair
    finally:
        server.stop()
    return pairs


def summary(trials):
    def percentiles(values):
        ordered = sorted(values)
        return [ordered[math.ceil(len(ordered) * p) - 1] for p in (0.5, 0.95)]

    return {
        phase: {name: {key: percentiles(t[phase][name][key] for t in trials)
                       for key in sample}
                for name, sample in pair.items()}
        for phase, pair in trials[0].items()
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=30)
    parser.add_argument("--diagnostics-only", type=Path, metavar="CHECKOUT",
                        help="probe a built ploody checkout without timing any checker")
    args = parser.parse_args()
    if args.pairs < 1 or sys.version_info[:2] != (3, 12):
        parser.error("Requires positive pair count and Python 3.12")
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
    baseline = json.loads((ROOT / "evidence/raw.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for key in list(os.environ):
            if key.startswith(("TY_", "MYPY_", "PYTHONPATH", "VIRTUAL_ENV")):
                del os.environ[key]
        os.environ.update(HOME=tmp, XDG_CONFIG_HOME=tmp, MYPYPATH="", NO_COLOR="1",
                          LC_ALL="C", PYTHONNOUSERSITE="1")
        versions = {tool: subprocess.check_output([BIN / tool, "--version"], text=True).strip()
                    for tool in ("mypy", "dmypy", "ty")}
        if versions["mypy"] != "mypy 1.20.2 (compiled: yes)" or versions["ty"] != "ty 0.0.32":
            raise RuntimeError(versions)
        states, files = sources(work, baseline)
        if args.diagnostics_only:
            tree = args.diagnostics_only.resolve()
            checker = tree / "check"
            revision = subprocess.check_output(
                ["git", "-C", tree, "rev-parse", "HEAD"], text=True).strip()
            checks = fresh_checks(work, states, files, baseline, checker, include_probes=True)
            print(json.dumps(dict(revision=revision, versions=versions,
                                  python=sys.version.split()[0], refs=baseline["refs"],
                                  binary=hashlib.sha256(checker.read_bytes()).hexdigest(),
                                  files=list(map(str, files)), checks=checks), indent=2))
            return
        checks = fresh_checks(work, states, files, baseline)
        trials = []
        for i in range(args.pairs):
            with tempfile.TemporaryDirectory(dir=work) as folder:
                trials.append(trial(Path(folder), states, files, checks, i % 2))
        print(json.dumps(dict(versions=versions, python=sys.version.split()[0],
                              cpu=list(os.sched_getaffinity(0)), refs=baseline["refs"],
                              binary=hashlib.sha256(CHECK.read_bytes()).hexdigest(),
                              files=list(map(str, files)), checks=checks,
                              median_p95=summary(trials), pairs=trials), indent=2))


if __name__ == "__main__":
    main()
