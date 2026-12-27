"""Materialize verified snapshots only. Never import or check the workload."""

import argparse
import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

WHEELS = {
    "8.1.7": (
        "00/2e/d53fa4befbf2cfa713304affc7ca780ce4fc1fd8710527771b58311a3229",
        "ae74fb96c20a0277a1d615f1e4d73c8414f5a98db8b799a7931d1582f3390c28",
        "dfa151680ae2a11bf0dc7c6793a548c36983b4c81954834a3dfcca26cbcb68ed",
    ),
    "8.1.8": (
        "7e/d4/7ebdbd03970677812aac39c869717059dbb71a4cfc033ca6e5221787892c",
        "63c132bbbed01578a06712a2d1f497bb62d9c1c0d329b7903a866228027263b2",
        "e55d893b3d1ee59e7a8b98ca07b45551206f122b41bc02f139fc4ed267f875e1",
    ),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unpack(data, wheel_hash, tree_hash):
    if digest(data) != wheel_hash:
        raise ValueError("wheel checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as wheel:
        files = {p: wheel.read(p) for p in sorted(wheel.namelist()) if p.startswith("click/")}
    manifest = "".join(f"{digest(blob)}  {p}\n" for p, blob in files.items()).encode()
    if digest(manifest) != tree_hash:
        raise ValueError("package manifest mismatch")
    return files, manifest


def prepare(destination):
    destination.mkdir()
    for version, (path, wheel_hash, tree_hash) in WHEELS.items():
        url = f"https://files.pythonhosted.org/packages/{path}/click-{version}-py3-none-any.whl"
        with urllib.request.urlopen(url, timeout=60) as response:
            files, manifest = unpack(response.read(), wheel_hash, tree_hash)
        root = destination / version
        (root / "click").mkdir(parents=True)
        for name, blob in files.items():
            (root / name).write_bytes(blob)
        (destination / f"{version}.sha256").write_bytes(manifest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    prepare(parser.parse_args().destination)
