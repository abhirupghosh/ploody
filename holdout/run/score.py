"""Offline reducer. Raw streams remain authoritative, including for non-answers."""

import collections
import difflib
import json
import re
import statistics
import sys
from pathlib import Path

from plan import STATES, dump

MY = {"ploody", "probe", "mypy", "dmypy"}
DIAG = re.compile(r"^(.+?\.pyi?):(\d+)(?::(\d+))?: (error|warning|note): (.+)$")
IMPORT = re.compile(
    r"import-(?:not-found|untyped)|missing-import|unresolved-import|reportMissing(?:Imports|ModuleSource|TypeStubs)|cannot find (?:implementation|module)",
    re.I,
)


def native(tool, out, err, code):
    if tool == "ty":
        if err:
            return False
        findings = re.findall(r"^(error|warning|info)\[", out, re.M)
        total = re.search(r"^Found (\d+) diagnostics?\n?\Z", out, re.M)
        return (out == "All checks passed!\n" and code == 0) or (
            total
            and int(total[1]) == len(findings) > 0
            and code == int("error" in findings)
        )
    if tool == "pyrefly":
        summary = re.fullmatch(
            r" INFO (\d+) errors?\n(?:No `pyrefly.toml` found — using preset `basic`\.\nRun `pyrefly init` to continue setting up Pyrefly\.\nDocs: https://pyrefly.org/en/docs/installation/\n)?",
            err,
        )
        count = len(re.findall("^ERROR ", out, re.M))
        return (
            summary
            and count == int(summary[1])
            and code == int(count > 0)
            and (not out or out.startswith(("ERROR ", "WARN ", "INFO ")))
        )
    summary = re.search(
        r"^(\d+) errors?, (\d+) warnings?, (\d+) (?:informations?|notes?)\n?\Z",
        out,
        re.M,
    )
    counts = [
        len(re.findall(r"^  .+:\d+:\d+ - " + s + ":", out, re.M))
        for s in ("error", "warning", "(?:information|note)")
    ]
    return (
        not err
        and summary
        and counts == list(map(int, summary.groups()))
        and code == int(counts[0] > 0)
        and (sum(counts) or summary.start() == 0)
    )


def classify(slot, r):
    tool = slot["tool"]
    answer = dict(
        exit=r.get("exit"), lines=[], lifecycle=[], unresolved_import_signals=[]
    )

    def finish(status):
        return dict(answer, status=status)

    if "blocked" in r:
        return finish("not run")
    if "setup" in r:
        return finish("setup/CLI error")
    out, err = [
        r[k].replace("\r\n", "\n").replace("\r", "\n").replace(slot["cwd"] + "/", "")
        for k in ("stdout", "stderr")
    ]
    text = out + err
    answer["unresolved_import_signals"] = [
        x for x in text.splitlines() if IMPORT.search(x)
    ]
    code = r["exit"]
    if r["timeout"]:
        return finish("timeout")
    if code < 0 or re.search(
        r"Daemon crashed!|Traceback \(most recent call last\)|INTERNAL ERROR|panicked at",
        text,
    ):
        return finish("crash")
    if code == 3 and tool in ("ploody", "probe"):
        return finish(
            "unsupported" if err == "UNSUPPORTED\n" and not out else "malformed"
        )
    if code not in (0, 1) or re.search(
        r"^usage:|unrecognized arguments|error while loading shared libraries|GLIBC_.*not found",
        text,
        re.M | re.I,
    ):
        return finish("setup/CLI error")
    if r.get("invalid_daemon"):
        return finish("invalid daemon")
    if re.search(
        r"skipping analyzing|analysis (?:skipped|incomplete)|files? (?:were )?skipped|diagnostics? (?:omitted|truncated)|too many errors",
        text,
        re.I,
    ):
        return finish("partial/skipped")
    if tool in MY:
        if tool in ("ploody", "probe"):
            if err != "SUPPORTED\n":
                return finish("malformed")
        elif err:
            return finish("malformed")
        by_file = collections.defaultdict(list)
        errors = 0
        for line in out.split("\n")[:-1] if out.endswith("\n") else out.splitlines():
            if tool == "dmypy" and line == "Daemon started":
                answer["lifecycle"].append(line)
                continue
            match = DIAG.fullmatch(line)
            if not match or (not match[3] and match[4] != "note"):
                return finish("malformed")
            by_file[match[1]].append(line)
            errors += match[4] == "error"
        if tool == "dmypy" and (
            not r.get("daemon")
            or len(answer["lifecycle"]) != int(slot["mode"] == "prime")
        ):
            return finish("invalid daemon")
        if code != int(errors > 0):
            return finish("malformed")
        answer["lines"] = [line for p in sorted(by_file) for line in by_file[p]]
        answer["confirmed"] = sorted(by_file)
        diagnostics = bool(by_file)
    else:
        if not native(tool, out, err, code):
            return finish("malformed")
        answer["lines"] = out.splitlines() + err.splitlines()
        answer["confirmed"] = sorted(
            set(re.findall(r"^(?:  | --> )(.+?\.pyi?):\d+:\d+", out, re.M))
        )
        diagnostics = bool(
            code
            or re.search(
                r"[1-9]\d* (?:warnings?|informations?|notes?|diagnostics?)|^WARN ",
                out,
                re.M,
            )
        )
    return finish("completed with diagnostics" if diagnostics else "completed clean")


def ok(a):
    return a["status"].startswith("completed")


def signature(a):
    return a["status"], a["exit"], tuple(a["lines"])


def stable(group):
    return (
        len(group) == 10
        and all(ok(a) for a in group)
        and len({signature(a) for a in group}) == 1
    )


def difference(left, right):
    matcher = difflib.SequenceMatcher(None, left, right, autojunk=False)
    return [
        dict(at=[i, k], missing=left[i:j], extra=right[k:end])
        for op, i, j, k, end in matcher.get_opcodes()
        if op != "equal"
    ]


def report(plan, raw):
    answers = []
    groups = collections.defaultdict(list)
    sequences = collections.defaultdict(dict)
    for slot in plan["slots"]:
        i = slot["order"]
        r = raw[i] if i < len(raw) else dict(blocked="no observation: interrupted")
        if r.get("order", i) != i:
            raise ValueError("out-of-order log")
        key = (
            slot["command"]
            if slot["mode"] == "probe"
            else "prime"
            if slot["mode"] == "prime"
            else slot["tool"]
        )
        a = classify(slot, r)
        a.update(order=i, reason=r.get("blocked", r.get("setup")), ns=r.get("ns"))
        answers.append(a)
        groups[key, slot["state"]].append(a)
        sequences[key, slot["cycle"]][slot["state"]] = a
    summary = {}
    reference = {}
    for state in STATES:
        group = groups["mypy", state]
        reference[state] = group[0] if stable(group) else None
    for (key, state), group in groups.items():
        entry = dict(
            outcomes=dict(collections.Counter(a["status"] for a in group)),
            completed=sum(map(ok, group)),
            inconsistent=len({signature(a) for a in group}) > 1,
        )
        if stable(group) and "/" not in key:
            samples = [a["ns"] for a in group]
            entry["wall_ns"] = [min(samples), statistics.median(samples), max(samples)]
        summary.setdefault(key, {})[state] = entry
    census = {}
    for (key, cycle), states in sequences.items():
        probe = "/" in key
        for state, a in states.items():
            ref = reference[state]
            if probe:
                count = census.setdefault(str(cycle), {}).setdefault(
                    state, dict(supported=0, matches=0 if ref else None, out_of=16)
                )
                count["supported"] += ok(a)
            if not ref or (not probe and key not in ("ploody", "dmypy")):
                continue
            lines = ref["lines"]
            expected = ref["exit"]
            if probe:
                lines = [x for x in lines if x.startswith(key + ":")]
                expected = int(any(DIAG.fullmatch(x)[4] == "error" for x in lines))
            a["match"] = ok(a) and a["exit"] == expected and a["lines"] == lines
            if ok(a) and not a["match"]:
                a["expected_exit"] = expected
                a["diff"] = difference(lines, a["lines"])
            if probe:
                count["matches"] += a["match"]
            else:
                entry = summary[key][state]
                entry["matches_out_of_10"] = (
                    entry.get("matches_out_of_10", 0) + a["match"]
                )
        if key == "prime":
            continue
        for before, after in (("A", "B"), ("B", "A'"), ("A", "A'")):
            x, y = states[before], states[after]
            delta = dict(
                outcomes=[x["status"], y["status"]], exits=[x["exit"], y["exit"]]
            )
            if ok(x) and ok(y):
                delta["changes"] = difference(x["lines"], y["lines"])
                if "match" in x and "match" in y:

                    def expected_lines(s):
                        return [
                            line
                            for line in reference[s]["lines"]
                            if not probe or line.startswith(key + ":")
                        ]

                    delta["unexpected"] = delta["changes"] != difference(
                        expected_lines(before), expected_lines(after)
                    )
            y.setdefault("from", {})[before] = delta
    return dict(
        reference={s: bool(a) for s, a in reference.items()},
        summary=summary,
        census=census,
        coverage="Requested paths in argv; confirmed lists only paths with parsed findings. Other file and import coverage unknown. Native streams require manual review.",
        answers=answers,
    )


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    plan = json.loads((directory / "plan.json").read_text())
    raw = [
        json.loads(line) for line in (directory / "raw.jsonl").read_text().splitlines()
    ]
    print(dump(report(plan, raw)), end="")
