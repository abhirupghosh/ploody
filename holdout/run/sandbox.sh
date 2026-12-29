#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
P=/home/ubuntu/.pyenv/versions/3.12.16
D=/tmp/bench-v1
mode=$1
out=$2
inputs=()
case "$mode" in
    synthetic) ;;
    freeze|approved-run) inputs=(-v /tmp/click-v1:/inputs:ro) ;;
    *) exit 2 ;;
esac
[[ "$out" = /* ]]
revision=$(git log -1 --format=%H -- '*.py' '*.sh' provenance.json wheels.sha256 '*/package*.json')
mkdir -m700 "$out"
exec docker run --rm -e RUNNER_REVISION="$revision" --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --init=false --tmpfs /tmp \
    -u "$(id -u):$(id -g)" -v "$P:$P:ro" -v "$D:$D:ro" \
    -v /usr/lib/x86_64-linux-gnu/libsqlite3.so.0:/usr/lib/x86_64-linux-gnu/libsqlite3.so.0:ro \
    -v "$PWD/..:/protocol:ro" -v "$out:/work" "${inputs[@]}" \
    mirror.gcr.io/library/ubuntu@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09 \
    "$P/bin/python3" -EsB /protocol/run/runner.py "$mode" "${3:-}"
