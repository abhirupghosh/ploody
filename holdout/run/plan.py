"""Pure schedule, verified byte manifests and environment fingerprint."""

import hashlib
import json
import os
import platform
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prepare import WHEELS, digest  # noqa: E402

TOOLS = Path("/tmp/bench-v1")
WORK = Path("/work")
HERE = Path(__file__).resolve().parent
ROWS = ["ploody", "mypy", "ty", "pyright", "pyrefly", "basedpyright", "dmypy"]
STATES = ["A", "B", "A'"]
ENV = dict(
    PATH=f"{TOOLS}:/usr/bin:/bin",
    LANG="C.UTF-8",
    PYTHONHASHSEED="0",
    PYTHONDONTWRITEBYTECODE="1",
    PYTHONNOUSERSITE="1",
    NO_COLOR="1",
)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dump(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n"


def plan_text(plan):
    sections = []
    for key, items in plan.items():
        if key == "slots":
            value = "[\n" + ",\n".join(dump(slot).rstrip() for slot in items) + "\n]"
        else:
            value = json.dumps(items, indent=2, sort_keys=True)
        sections.append(json.dumps(key) + ": " + value)
    return "{\n" + ",\n".join(sections) + "\n}\n"


def manifest(root):
    lines = []
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            raise ValueError(f"link: {p}")
        if (
            p.is_dir()
            and p.parent == root
            and p.name in ("click", "demo")
            and len(list(root.iterdir())) == 1
        ):
            continue
        lines.append(f"{sha(p)}  {p.relative_to(root)}\n")
    return "".join(lines)


def snapshots(synthetic):
    if synthetic:
        trees = []
        for value in ("1", "'oops'"):
            files = {"demo/py.typed": b"", "demo/__init__.py": b""}
            for i in range(15):
                files[f"demo/unit{i:02}.py"] = (
                    f"x: int = {value if i < 13 else 0}\n".encode()
                )
            trees.append(files)
    else:
        trees = []
        for version, (_, _, expected) in WHEELS.items():
            root = Path("/inputs") / version
            if digest(manifest(root).encode()) != expected:
                raise ValueError("input manifest mismatch")
            trees.append(
                {
                    str(p.relative_to(root)): p.read_bytes()
                    for p in sorted(root.rglob("*"))
                    if p.is_file()
                }
            )
    a, b = trees
    if a.keys() != b.keys() or sum(a[k] != b[k] for k in a) != 13:
        raise ValueError("unexpected edit")
    return dict(zip(STATES, [a, b, a]))


def commands(files, cycle):
    py = str(TOOLS / "py/bin/python")
    my = [
        "--python-version",
        "3.12",
        "--python-executable",
        py,
        "--show-column-numbers",
        "--show-error-codes",
        "--no-error-summary",
        "--no-pretty",
        "--no-color-output",
        *files,
    ]
    right = ["--pythonpath", py, "--pythonversion", "3.12", *files]
    status = str(WORK / f"{cycle}-dmypy/status.json")
    return {
        "ploody": [str(TOOLS / "ploody-linux-x86_64/ploody"), "--cli", *files],
        "mypy": [str(TOOLS / "mypy/bin/mypy"), *my],
        "ty": [
            str(TOOLS / "ty/bin/ty"),
            "check",
            "--python",
            py,
            "--python-version",
            "3.12",
            *files,
        ],
        "pyright": [str(TOOLS / "pyright/node_modules/.bin/pyright"), *right],
        "pyrefly": [
            str(TOOLS / "pyrefly/bin/pyrefly"),
            "check",
            "--python-interpreter-path",
            py,
            "--python-version",
            "3.12",
            *files,
        ],
        "basedpyright": [
            str(TOOLS / "basedpyright/node_modules/.bin/basedpyright"),
            *right,
        ],
        "dmypy": [
            str(TOOLS / "mypy/bin/dmypy"),
            "--status-file",
            status,
            "run",
            "--",
            *my,
        ],
    }


def schedule(trees, cycles=10):
    files = sorted(p for p in trees["A"] if p.endswith(".py"))
    if len(files) != 16:
        raise ValueError("wrong file count")
    hashes = {
        s: digest("".join(f"{digest(tree[k])}  {k}\n" for k in sorted(tree)).encode())
        for s, tree in trees.items()
    }
    slots = []
    argv = {}
    for census in (False, True):
        for cycle in range(cycles):
            i = cycle % len(ROWS)
            rows = ["probe"] if census else ROWS[i:] + ROWS[:i]
            cmds = commands(files, cycle)
            for tool in rows:
                base = WORK / f"{cycle}-{tool}"
                states = ["prime", *STATES] if tool == "dmypy" else STATES
                for step in states:
                    state = "A" if step == "prime" else step
                    for path in files if census else [None]:
                        key = path or (f"dmypy{cycle}" if tool == "dmypy" else tool)
                        argv[key] = (
                            cmds["ploody"][:2] + [path] if census else cmds[tool]
                        )
                        order = len(slots)
                        home = base / ("warm" if tool == "dmypy" else f"home{order}")
                        slots.append(
                            dict(
                                order=order,
                                cycle=cycle,
                                tool=tool,
                                state=state,
                                mode="prime"
                                if step == "prime"
                                else "warm"
                                if tool == "dmypy"
                                else "probe"
                                if census
                                else "cold",
                                command=key,
                                cwd=str(base / "src"),
                                home=str(home),
                            )
                        )
    stop = {f"dmypy{i}": argv[f"dmypy{i}"][:3] + ["stop"] for i in range(cycles)}
    return dict(argv=argv, stop=stop, slots=slots, manifests=hashes, environment=ENV)


def fingerprint():
    installed = hashlib.sha256()
    for p in sorted(TOOLS.rglob("*")):
        if p.is_file():
            installed.update(
                dump(
                    [str(p), sha(p), os.readlink(p) if p.is_symlink() else None]
                ).encode()
            )
    provenance = json.loads((HERE / "provenance.json").read_text())
    if sha(TOOLS / "ploody-linux-x86_64/ploody") != provenance["executable_sha256"]:
        raise ValueError("candidate mismatch")
    if any((TOOLS / "py/lib/python3.12/site-packages").iterdir()):
        raise ValueError("target environment not empty")
    return dict(
        installed=installed.hexdigest(),
        python=sys.version,
        provenance=provenance,
        python_sha256=sha(Path(sys.executable)),
        node_sha256=sha(TOOLS / "node"),
        runner_revision=os.environ["RUNNER_REVISION"],
        sqlite=sha(Path("/usr/lib/x86_64-linux-gnu/libsqlite3.so.0")),
        sources={
            str(p.relative_to(HERE.parent)): sha(p)
            for p in [
                HERE.parent / "prepare.py",
                HERE.parent / "README.md",
                *sorted(HERE.glob("*.py")),
                *sorted(HERE.glob("*.sh")),
                HERE / "provenance.json",
                HERE / "wheels.sha256",
                *sorted(HERE.glob("*/package*.json")),
            ]
        },
    )


def host():
    affinity = sorted(os.sched_getaffinity(0))
    cpu = min(affinity)
    os.sched_setaffinity(0, {cpu})
    governor = Path(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_governor")
    return dict(
        os=platform.freedesktop_os_release()["PRETTY_NAME"],
        kernel=platform.release(),
        arch=platform.machine(),
        cpu=next(
            x
            for x in Path("/proc/cpuinfo").read_text().splitlines()
            if x.startswith("model name")
        ),
        affinity=affinity,
        pinned=cpu,
        governor=governor.read_text() if governor.exists() else "not exposed",
        ram=Path("/proc/meminfo").read_text().splitlines()[0],
        limits=Path("/proc/self/limits").read_text().splitlines(),
        load=os.getloadavg(),
        cgroup={
            p.name: p.read_text().strip()
            for p in Path("/sys/fs/cgroup").glob("*.max")
            if p.is_file()
        },
    )
