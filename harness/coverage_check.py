"""Probe whole-project and individual-file support, not diagnostic parity."""

import argparse
import collections
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from common import ENV, ROOT


def coverage(binary):
    with tempfile.TemporaryDirectory() as temp:
        cwd = Path(temp)
        shutil.copytree(
            ROOT / "upstream/mypy",
            cwd / "mypy",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        roots = sorted(str(p.relative_to(cwd)) for p in (cwd / "mypy").glob("*.py"))
        assert len(roots) == 113

        def probe(args):
            try:
                p = subprocess.run(
                    [binary, "--cli", *args],
                    cwd=cwd,
                    capture_output=True,
                    env=ENV,
                    timeout=15,
                )
            except subprocess.TimeoutExpired:
                return "timeout"
            if p.returncode == 3 and p.stderr == b"UNSUPPORTED\n":
                return "unsupported"
            if p.returncode in (0, 1, 2) and p.stderr == b"SUPPORTED\n":
                return "claimed"
            return "failed"

        whole = probe(["--cache-dir", "cache", *roots])
        files = {root: probe([root]) for root in roots}
        return dict(
            whole=whole, individual=collections.Counter(files.values()), files=files
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    print(json.dumps(coverage(parser.parse_args().binary.resolve()), indent=2))
