"""Supplement only. Exercise startup + the supported subset, not repository performance."""
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BINARY = Path(__file__).resolve().with_name("check")
MYPY = Path(sys.argv[1]).resolve()
CPU = min(os.sched_getaffinity(0))
os.sched_setaffinity(0, {CPU})
version = subprocess.check_output([MYPY, "--version"], text=True).strip()
assert "1.20.2 (compiled: yes)" in version, version

base = """class Item: pass
class Book(Item): pass
class Shelf: pass
def take(book: Book) -> Item:
    return book
"""
base += "".join(f"v{i}: Item = take(Book())\n" for i in range(1000))
edit = base.replace("v500: Item = take(Book())", "v500: Item = take(Shelf())")
expected = 'main.py:506:19: error: Argument 1 to "take" has incompatible type "Shelf"; expected "Book"  [arg-type]\n'
commands = {
    "mypy": [MYPY, "--config-file", "empty.ini", "--python-version", "3.12",
             "--show-column-numbers", "--no-error-summary", "--no-color-output"],
    "blood": [BINARY, "--cli"],
}
rows = []

def run(tool, phase, trial, cache, bad):
    cmd = ["/usr/bin/time", "-q", "-o", "rss", "-f", "%M",
           *commands[tool], "--cache-dir", cache, "main.py"]
    start = time.perf_counter_ns()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    elapsed = (time.perf_counter_ns() - start) / 1e6
    assert proc.returncode == int(bad), proc
    assert proc.stderr == ("SUPPORTED\n" if tool == "blood" else ""), proc
    assert proc.stdout == (expected if bad else ""), proc
    rows.append(dict(tool=tool, phase=phase, trial=trial, ms=round(elapsed, 3),
                     peak_kib=int(Path("rss").read_text())))

def pair(phase, trial, bad=False, fresh=False):
    Path("main.py").write_text(edit if bad else base)
    for tool in (list(commands) if trial % 2 == 0 else list(reversed(commands))):
        cache = tool + ("-cold" if fresh else "-warm")
        if fresh and Path(cache).exists():
            shutil.rmtree(cache)
        run(tool, phase, trial, cache, bad)

with tempfile.TemporaryDirectory() as work:
    os.chdir(work)
    Path("empty.ini").write_text("[mypy]\n")
    for n in range(10):
        pair("cold", n, fresh=True)
    pair("prime", 0)
    for n in range(30):
        pair("edit", n, bad=True)
        pair("revert", n)
    pair("verify_edit", 0, bad=True, fresh=True)
    pair("verify_revert", 1, fresh=True)

summary = []
for phase in ("cold", "edit", "revert"):
    for tool in commands:
        result = dict(phase=phase, tool=tool)
        for metric in ("ms", "peak_kib"):
            data = sorted(r[metric] for r in rows if r["tool"] == tool and r["phase"] == phase)
            result[metric] = dict(median=round(statistics.median(data), 3),
                                  p95=data[(95 * len(data) - 1) // 100])
        summary.append(result)
print(json.dumps(dict(cpu=CPU, platform=platform.platform(), version=version,
                      summary=summary, samples=rows), indent=2))
