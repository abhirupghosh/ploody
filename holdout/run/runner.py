"""Run exclusively as PID 1 of a private offline container."""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from plan import (
    HERE,
    WORK,
    digest,
    dump,
    fingerprint,
    host,
    manifest,
    schedule,
    plan_text,
    sha,
    snapshots,
)


def reap():
    while True:
        try:
            if os.waitpid(-1, os.WNOHANG)[0] == 0:
                return
        except ChildProcessError:
            return


def cleanup():
    if os.getpid() != 1 or Path("/proc/self").resolve() != Path("/proc/1"):
        raise RuntimeError("private PID namespace required")
    for _ in range(100):
        reap()
        children = [int(p.name) for p in Path("/proc").glob("[0-9]*") if p.name != "1"]
        if not children:
            return
        for pid in children:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        time.sleep(0.01)
    raise RuntimeError("could not drain process tree")


def invoke(argv, cwd, env, limit=180):
    start = time.monotonic_ns()
    try:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        return dict(setup=str(exc))
    timeout = False
    try:
        stdout, stderr = proc.communicate(
            timeout=max(0, limit - (time.monotonic_ns() - start) / 1e9)
        )
    except subprocess.TimeoutExpired:
        timeout = True
        proc.kill()
        proc.wait()
        cleanup()
        stdout, stderr = proc.communicate()
    elapsed = time.monotonic_ns() - start
    return dict(
        exit=proc.returncode,
        timeout=timeout or elapsed >= limit * 1e9,
        ns=elapsed,
        stdout=stdout.decode(errors="surrogateescape"),
        stderr=stderr.decode(errors="surrogateescape"),
    )


def identity(status):
    try:
        pid = int(json.loads(status.read_text())["pid"])
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        if pid > 1 and fields[0] != "Z":
            return [pid, int(fields[19])]
    except (OSError, ValueError, KeyError, IndexError):
        pass
    return None


def verify(root, expected):
    if digest(manifest(root).encode()) != expected:
        raise ValueError(f"manifest mismatch: {root}")


def transition(root, old, new):
    if old is None:
        root.mkdir(parents=True)
        (root / Path(next(iter(new))).parent).mkdir()
    changed = [k for k in new if old is None or old[k] != new[k]]
    stamp = int(time.time())
    if old:
        stamp = max(stamp, 1 + max(int((root / k).stat().st_mtime) for k in changed))
        time.sleep(max(0, stamp - time.time()))
    for k in changed:
        p = root / k
        p.write_bytes(new[k])
        os.utime(p, (stamp, stamp))


def run(plan, trees, log):
    last = None
    daemon = None
    blocked = None
    for slot in plan["slots"]:
        root = Path(slot["cwd"])
        state = slot["state"]
        warm = slot["tool"] == "dmypy"
        argv = plan["argv"][slot["command"]]
        result = dict(order=slot["order"])
        if last is None or last["cwd"] != slot["cwd"]:
            blocked = daemon = None
            transition(root, None, trees[state])
        elif last["state"] != state:
            verify(root, plan["manifests"][last["state"]])
            transition(root, trees[last["state"]], trees[state])
        last = slot
        home = Path(slot["home"])
        cache = home / "cache"
        if slot["mode"] != "warm":
            cache.mkdir(parents=True)
        env = dict(
            plan["environment"],
            HOME=str(home),
            XDG_CACHE_HOME=str(cache),
            MYPY_CACHE_DIR=str(cache / "mypy"),
        )
        status = root.parent / "status.json"
        if warm and not blocked and daemon and identity(status) != daemon:
            blocked = "daemon lost before invocation"
        verify(root, plan["manifests"][state])
        if blocked:
            result["blocked"] = blocked
        else:
            result.update(invoke(argv, root, env))
            if warm:
                current = identity(status)
                result["daemon"] = current
                if slot["mode"] == "prime":
                    daemon = current
                if not current or current != daemon:
                    result["invalid_daemon"] = True
                    blocked = "daemon missing or restarted"
                if slot["mode"] == "prime":
                    from score import classify

                    if not classify(slot, result)["status"].startswith("completed"):
                        blocked = "prime failed"
                if result.get("timeout"):
                    blocked = "daemon timeout"
            if not warm or blocked:
                cleanup()
        log.write(dump(result))
        log.flush()
        if slot["tool"] == "mypy" and (cache / "mypy").exists():
            shutil.rmtree(cache / "mypy")
        if warm and state == "A'":
            if daemon and identity(status) == daemon:
                verify(root, plan["manifests"][state])
                stop = plan["stop"][slot["command"]]
                with (root.parent / "stop.json").open("x") as f:
                    f.write(dump(dict(argv=stop, result=invoke(stop, root, env))))
            cleanup()


def main(mode, approval):
    if os.getpid() != 1 or set(os.listdir("/sys/class/net")) != {"lo"}:
        raise RuntimeError("use sandbox.sh")
    machine = host()
    synthetic = mode == "synthetic"
    trees = snapshots(synthetic)
    plan = schedule(trees)
    record = dict(
        mode=mode,
        host=machine,
        **fingerprint(),
        plan_sha256=digest(plan_text(plan).encode()),
    )
    (WORK / "record.json").write_text(json.dumps(record, indent=2) + "\n")
    (WORK / "plan.json").write_text(plan_text(plan))
    if mode == "freeze":
        return
    if mode == "approved-run":
        frozen = HERE / "record.json"
        if approval != sha(frozen):
            raise ValueError("supply independently reviewed record SHA-256")
        expected = json.loads(frozen.read_text())
        record["mode"] = "freeze"
        for obj in (record, expected):
            obj["host"].pop("load")
        if expected != record or plan != json.loads((HERE / "plan.json").read_text()):
            raise ValueError("frozen environment or plan changed")
    elif synthetic:
        trial = invoke(
            [
                sys.executable,
                "-c",
                "import subprocess,time; subprocess.Popen(['sleep','60'], start_new_session=True); time.sleep(60)",
            ],
            WORK,
            {},
            0.5,
        )
        if not trial["timeout"] or list(Path("/proc").glob("[0-9]*")) != [
            Path("/proc/1")
        ]:
            raise RuntimeError("timeout test failed")
        (WORK / "timeout.json").write_text(dump(trial))
    else:
        raise ValueError(mode)
    with (WORK / "raw.jsonl").open("x") as log:
        run(plan, trees, log)


if __name__ == "__main__":
    main(*sys.argv[1:])
