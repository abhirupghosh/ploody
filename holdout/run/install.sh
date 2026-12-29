#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
P=/home/ubuntu/.pyenv/versions/3.12.16/bin/python3
D=/tmp/bench-v1
test "$("$P" -V)" = "Python 3.12.16"
test "$(node -v)" = v22.23.4
test "$(npm -v)" = 10.9.9
mkdir -m700 "$D"
echo "11e0c3d180e777e17c51a6e784ffe2db91bc1889c13c4ffbd9d848c7edcd8e12  $1" | sha256sum -c -
tar -C "$D" -xzf "$1" ploody-linux-x86_64/ploody ploody-linux-x86_64/REVISION
test "$(cat "$D/ploody-linux-x86_64/REVISION")" = 9b39b80c560ff47a40077a8365dbd9d585f4fc90
echo "0e6ff574b978a1bbad73434694d8eb535aff090c0c788f493980bc9ce0706431  $D/ploody-linux-x86_64/ploody" | sha256sum -c -
cp "$(which node)" "$D/node"
for t in pyright basedpyright; do
    cp -r "$t" "$D/"
    npm ci --prefix "$D/$t" --ignore-scripts --no-audit --no-fund
done
"$P" -m pip download --only-binary=:all: --no-deps -d "$D/wheels" \
  mypy==1.20.2 mypy-extensions==1.1.0 pathspec==1.0.0 librt==0.8.0 \
  typing-extensions==4.15.0 ty==1.5.0 pyrefly==1.5.3
lock=$PWD/wheels.sha256
cd "$D/wheels"
sha256sum -c "$lock"
for t in mypy ty pyrefly py; do
    "$P" -m venv --without-pip "$D/$t"
done
"$P" -m pip --python "$D/mypy/bin/python" install --no-compile --no-index {mypy*,librt*,typing*,pathspec*}.whl
for t in ty pyrefly; do
    "$P" -m pip --python "$D/$t/bin/python" install --no-compile --no-index "$t"-*.whl
done
