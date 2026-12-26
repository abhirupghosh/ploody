import argparse
import json
import math
import os
import platform
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import psutil

from common import ENV, FLAGS, MYPY, ROOT


def run(command, cwd, cpu, timeout=180):
    done = threading.Event()
    peak = 0
    timed_out = False

    def monitor():
        nonlocal peak, timed_out
        while not done.is_set():
            try:
                root = psutil.Process(proc.pid)
                rss = 0
                for p in root.children(recursive=True):
                    try:
                        rss += p.memory_info().rss
                    except psutil.NoSuchProcess:
                        pass
                peak = max(peak, rss)
                if time.perf_counter() - start > timeout:
                    timed_out = True
                    os.killpg(proc.pid, signal.SIGKILL)
                    return
            except (psutil.NoSuchProcess, ProcessLookupError):
                return
            done.wait(0.005)

    with (
        tempfile.NamedTemporaryFile() as metrics,
        tempfile.TemporaryFile() as out,
        tempfile.TemporaryFile() as err,
    ):
        start = time.perf_counter()
        proc = subprocess.Popen(
            [
                "/usr/bin/taskset",
                "-c",
                str(cpu),
                "/usr/bin/time",
                "-q",
                "-f",
                "%M",
                "-o",
                metrics.name,
                *command,
            ],
            cwd=cwd,
            env=ENV,
            stdout=out,
            stderr=err,
            start_new_session=True,
        )
        t = threading.Thread(target=monitor)
        t.start()
        _, status, usage = os.wait4(proc.pid, 0)
        wall = time.perf_counter() - start
        proc.returncode = os.waitstatus_to_exitcode(status)
        done.set()
        t.join()
        out.seek(0)
        err.seek(0)
        return dict(
            exit=proc.returncode,
            stdout=out.read().decode(errors="replace"),
            stderr=err.read().decode(errors="replace"),
            timeout=timed_out,
        ), dict(
            wall_s=wall,
            cpu_s=usage.ru_utime + usage.ru_stime,
            peak_rss_mib=max(peak / 1048576, int(metrics.read() or b"0") / 1024),
        )


def summary(rows):
    result = {}
    for key in sorted({r["tool"] + "." + r["phase"] for r in rows}):
        group = [r for r in rows if r["tool"] + "." + r["phase"] == key]
        stats = {"n": len(group)}
        for field in ("wall_s", "cpu_s", "peak_rss_mib"):
            values = sorted(r[field] for r in group)
            stats[field] = dict(
                median=statistics.median(values),
                p95=values[math.ceil(0.95 * len(values)) - 1],
            )
        result[key] = stats
    return result


def benchmark(cwd, binary, cpu, small=False):
    version = subprocess.check_output(
        [MYPY, "--version"], env=ENV, cwd=cwd, text=True
    ).strip()
    assert version == "mypy 1.20.2 (compiled: yes)" and sys.version_info[:2] == (3, 12)
    (cwd / "empty.ini").write_text("[mypy]\n")
    if small:
        roots = ["main.py"]
        file = cwd / "main.py"
        base = "class Animal: pass\nclass Otter(Animal): pass\nclass Rock: pass\ndef accept(x: Animal) -> None: pass\naccept(Otter())\n"
        edit = base.replace("accept(Otter())", "accept(Rock())")
    else:
        shutil.copytree(
            ROOT / "upstream/mypy",
            cwd / "mypy",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        roots = sorted(str(p.relative_to(cwd)) for p in (cwd / "mypy").glob("*.py"))
        assert (
            len(roots) == 113
            and sum((cwd / p).read_bytes().count(b"\n") for p in roots) == 101193
        )
        file = cwd / "mypy/argmap.py"
        base = file.read_text()
        assert base.splitlines()[179].strip() == "allow_unpack: bool = False,"
        edit = base.replace(
            "allow_unpack: bool = False,", 'allow_unpack: bool = "bad",', 1
        )
        assert edit.splitlines()[179].endswith('"bad",')
    stamp = int(time.time()) - 300

    def write(source):
        nonlocal stamp
        file.write_text(source)
        stamp += 2
        os.utime(file, (stamp, stamp))

    rows = []
    report = dict(
        version=version,
        python=sys.version,
        platform=platform.platform(),
        cpu=cpu,
        roots=roots,
        flags=FLAGS,
        rows=rows,
        failures=[],
        candidate=binary,
    )

    def trial(tool, phase, fresh):
        cache = cwd / (tool + "-cache")
        if fresh and cache.exists():
            shutil.rmtree(cache)
        cmd = [MYPY, *FLAGS] if tool == "mypy" else [binary, "--cli"]
        if small:
            args = (
                ["--no-incremental", "--cache-dir", "/dev/null"]
                if tool == "mypy"
                else []
            )
        else:
            args = ["--cache-dir", cache.name]
        actual, stats = run(cmd + args + roots, cwd, cpu)
        if tool == "mypy":
            assert (
                actual["exit"] in (0, 1)
                and not actual["stderr"]
                and not actual["timeout"]
            ), actual
        else:
            actual["supported"] = actual["stderr"] == "SUPPORTED\n"
            if actual["supported"]:
                actual["stderr"] = ""
        return actual, dict(tool=tool, phase=phase, **stats)

    oracle = {}
    for phase, source in [("cold", base), ("edit", edit), ("revert", base)]:
        write(source)
        oracle[phase] = trial("mypy", phase, True)[0]
    assert oracle["cold"] == oracle["revert"]
    before = oracle["cold"]["stdout"].splitlines()
    after = oracle["edit"]["stdout"].splitlines()
    extra = [s for s in after if s not in before]
    assert (
        len(extra) == 1
        and (
            ("main.py:5:" in extra[0] and "[arg-type]" in extra[0])
            if small
            else (extra[0].startswith("mypy/argmap.py:180:") and "default" in extra[0])
        )
        and [s for s in after if s != extra[0]] == before
    ), extra
    report["workload"] = "small-uncached" if small else "repository"
    report["oracle"] = oracle
    tools = ["mypy"] + (["blood"] if binary else [])

    def compare(tool, phase, fresh, measure):
        actual, row = trial(tool, phase, fresh)
        supported = actual.pop("supported", True)
        cache_ok = small or any(
            p.is_file() and p.stat().st_size
            for p in (cwd / (tool + "-cache")).rglob("*")
            if p.name not in (".gitignore", "CACHEDIR.TAG")
        )
        if not supported or not cache_ok or actual != oracle[phase]:
            if tool == "mypy":
                raise RuntimeError((phase, actual, oracle[phase]))
            report["failures"].append(
                dict(phase=phase, supported=supported, cache_ok=cache_ok, actual=actual)
            )
            tools.remove(tool)
        elif measure:
            rows.append(row)

    for i in range(10):
        for tool in tools[:: 1 if i % 2 == 0 else -1]:
            compare(tool, "cold", True, True)
    for tool in [] if small else tools[:]:
        compare(tool, "cold", True, False)
    for i in range(30):
        for phase, source in [("edit", edit), ("revert", base)]:
            write(source)
            for tool in tools[:: 1 if i % 2 == 0 else -1]:
                compare(tool, phase, False, True)
    report["summary"] = summary([r for r in rows if r["tool"] in tools])
    report["full_output_match"] = "blood" in tools
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", nargs="?", type=Path)
    parser.add_argument("--cpu", type=int, default=min(os.sched_getaffinity(0)))
    parser.add_argument("--small", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = benchmark(
            Path(tmp),
            str(args.binary.resolve()) if args.binary else None,
            args.cpu,
            args.small,
        )
        print(json.dumps(result, indent=2))
