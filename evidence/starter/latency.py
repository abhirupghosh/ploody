"""Paired fresh-process timings for two ploody binaries on the starter replay."""
import argparse
from hashlib import sha256
import json
import os
import subprocess
from pathlib import Path
import sys
import tempfile
from time import perf_counter_ns

if __package__:
    from . import replay
else:
    import replay


def compare(root, binaries, states, cycles):
    samples = {phase: [] for phase in states}
    env = {**os.environ, "MYPYPATH": "", "NO_COLOR": "1"}

    def pair(phase, cycle):
        expected = states[phase]
        files = replay.manifest(root)
        if files != expected["files"]:
            raise SystemExit(f"{phase}: input changed")
        times = {}
        order = list(binaries)
        if cycle % 2:
            order.reverse()
        for name in order:
            cmd = (binaries[name], "--cli", *files)
            start = perf_counter_ns()
            proc = subprocess.run(cmd, cwd=root, capture_output=True, timeout=60, env=env)
            times[name] = perf_counter_ns() - start
            result = dict(exit=proc.returncode, stdout=proc.stdout.decode(), stderr=proc.stderr.decode())
            if result != expected["project"] or replay.manifest(root) != files:
                raise SystemExit(f"{phase} cycle {cycle}, {name}: mismatch: {result}")
        samples[phase].append(times)

    for cycle in range(cycles):
        pair("original", cycle)
        for broken, repaired, path, before, after in replay.EDITS:
            target = root / path
            saved = target.read_bytes()
            target.write_bytes(saved.replace(before, after))
            pair(broken, cycle)
            target.write_bytes(saved)
            pair(repaired, cycle)
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--cycles", type=int, default=200)
    args = parser.parse_args()
    if args.cycles < 2 or args.cycles % 2:
        parser.error("use a positive even cycle count to balance run order")
    if sys.version_info[:2] != (3, 12) or replay.version("mypy") != "1.20.2":
        parser.error("requires Python 3.12 and mypy 1.20.2")
    binaries = dict(base=args.base.resolve(), candidate=args.candidate.resolve())
    digests = {name: sha256(path.read_bytes()).hexdigest() for name, path in binaries.items()}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        states = replay.replay(work, binaries["candidate"])
        if states != json.loads((replay.HERE / "raw.json").read_text()):
            raise SystemExit("Starter observations changed")
        replay.verify_projects(states)
        samples = compare(work / f"add-number-{replay.REV}", binaries, states, args.cycles)
    summary = {}
    for phase, pairs in samples.items():
        summary[phase] = {}
        for name in binaries:
            times = sorted(pair[name] for pair in pairs)
            summary[phase][name] = dict(p50=times[len(times) // 2 - 1],
                                        p95=times[(95 * len(times) - 1) // 100])
        summary[phase]["candidate_wins"] = sum(p["candidate"] < p["base"] for p in pairs)
    print(json.dumps(dict(sha256=digests, summary_ns=summary, samples_ns=samples), indent=2))


if __name__ == "__main__":
    main()
