#!/bin/sh
set -eu
cd "$(dirname "$0")"
rev=145a062651b5f9996b75ef32b7040bd2e885ed82
if [ ! -f mypy.tar.gz ]; then
  curl -fsSL "https://codeload.github.com/python/mypy/tar.gz/$rev" -o mypy.tar.gz
fi
echo 'e17c3d0630bacb03238121e11427a36dfc2088646001b26e060df3f22a6763e0  mypy.tar.gz' | sha256sum -c -
if [ ! -d upstream ]; then
  tar xf mypy.tar.gz
  mv "mypy-$rev" upstream
fi
uv venv --allow-existing --python 3.12.13 .venv
uv pip sync --python .venv/bin/python requirements.txt
.venv/bin/mypy --version
