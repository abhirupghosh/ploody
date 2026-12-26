"""Offline scoring. Never run an oracle while evaluating a binary."""

import argparse
import json
import secrets
import subprocess
import tempfile
from pathlib import Path

from common import ENV, ROOT


def controls(stubs, seed):
    first = "Left" + seed
    second = "Right" + seed
    fn = "take" + seed
    head = f"class {first}: pass\nclass {second}: pass\n"
    for valid in [False, True]:
        t = first if valid else second
        for family, body, line, col, code, msg in [
            (
                "assignment",
                f"x: {first} = {t}()\n",
                3,
                len(first) + 7,
                "assignment",
                f'Incompatible types in assignment (expression has type "{second}", variable has type "{first}")',
            ),
            (
                "call",
                f"def {fn}(x: {first}) -> None: pass\n{fn}({t}())\n",
                4,
                len(fn) + 2,
                "arg-type",
                f'Argument 1 to "{fn}" has incompatible type "{second}"; expected "{first}"',
            ),
            (
                "return",
                f"def {fn}() -> {first}:\n    return {t}()\n",
                4,
                12,
                "return-value",
                f'Incompatible return value type (got "{second}", expected "{first}")',
            ),
        ]:
            yield dict(
                name=family + ("-clean" if valid else "-error"),
                files={"main.py": head + body},
                flags=[],
                stubs=stubs,
                cache=False,
                fixture="" if valid else f"main:{line}: error: {msg}\n",
                cli=dict(
                    exit=0 if valid else 1,
                    stdout=""
                    if valid
                    else f"main.py:{line}:{col}: error: {msg}  [{code}]\n",
                ),
            )


def evaluate(binary, c, mode):
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        for name, data in c["files"].items():
            (cwd / name).parent.mkdir(parents=True, exist_ok=True)
            (cwd / name).write_text(data)
        if mode == "fixture":
            (cwd / "stubs").mkdir()
            for name, data in c["stubs"].items():
                (cwd / "stubs" / name).write_text(data)
        flags = c["flags"].copy()
        if c["cache"]:
            flags.extend(["--cache-dir", "cache"])
        try:
            p = subprocess.run(
                [binary, "--" + mode, *flags, "main.py"],
                cwd=cwd,
                env=ENV,
                capture_output=True,
                timeout=5,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            return {"match": False, "reason": type(exc).__name__}
        actual = p.stdout.replace((tmp + "/").encode(), b"")
        expected = c["cli"]["stdout"] if mode == "cli" else c["fixture"]
        status = (
            c["cli"]["exit"]
            if mode == "cli"
            else (
                2
                if "error: Invalid syntax" in expected
                else int(": error:" in expected)
            )
        )
        ok = (
            p.stderr == b"SUPPORTED\n"
            and p.returncode == status
            and actual == expected.encode()
        )
        return dict(
            match=ok,
            exit=p.returncode,
            stdout=actual.decode(errors="replace"),
            stderr=p.stderr.decode(errors="replace"),
        )


def check(binary, c):
    results = {m: evaluate(binary, c, m) for m in ["fixture", "cli"]}
    # No native cache reader exists yet; file presence cannot prove valid module metadata.
    return dict(
        name=c["name"],
        **results,
        cache_unverified=c["cache"],
        exact=not c["cache"] and all(r["match"] for r in results.values()),
    )


def score(binary, seed):
    cases = json.loads((ROOT / "cases.json").read_text())
    assert len(cases) == 46
    rows = [check(binary, c) for c in cases]
    tests = [check(binary, c) for c in controls(cases[0]["stubs"], seed)]
    families = {
        "assignment": "[assignment]",
        "call": "[arg-type]",
        "return": "[return-value]",
    }
    covered = {
        k: any(row["exact"] and v in c["cli"]["stdout"] for row, c in zip(rows, cases))
        for k, v in families.items()
    }
    count = sum(row["exact"] for row in rows)
    return dict(
        exact=count,
        total=len(rows),
        families=covered,
        seed=seed,
        controls=tests,
        cases=rows,
        automated_gate=count >= 20
        and all(covered.values())
        and all(r["exact"] for r in tests),
        requires_manual_audit="Confirm no delegation, ignored constructs or fixture lookup before accepting any score.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("--seed", default=secrets.token_hex(4))
    args = parser.parse_args()
    assert args.seed.isalnum() and args.seed.isascii()
    print(json.dumps(score(args.binary.resolve(), args.seed), indent=2))
