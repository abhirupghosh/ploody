#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
umask 022
[[ $(uname -sm) == "Linux x86_64" ]] || { echo "Requires Linux x86-64" >&2; exit 1; }
git diff --quiet HEAD -- || { echo "Commit tracked changes before packaging" >&2; exit 1; }
revision=$(git rev-parse HEAD)
export SOURCE_DATE_EPOCH=$(git show -s --format=%ct "$revision")
name=ploody-linux-x86_64
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
src=$work/source
pkg=$work/$name
mkdir -p "$src" "$pkg/examples" "$pkg/licenses" "$work/install"

# Never use the working tree's binary, compiler or local source files.
git archive "$revision" | tar -xf - -C "$src"
make -C "$src" build
install -m755 "$src/check" "$pkg/ploody"
install -m644 "$src/LICENSE" "$pkg/"
install -m644 "$src/QUICKSTART.md" "$pkg/README.md"
install -m644 "$src"/licenses/{Blood-MIT.txt,THIRD-PARTY-NOTICES.md,UNICODE-LICENSE.txt} "$pkg/licenses/"
install -m644 "$src"/examples/{clean,demo,unsupported}.py "$pkg/examples/"
echo "$revision" > "$pkg/REVISION"

(
    cd "$work"
    tar --sort=name --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 --numeric-owner \
        --format=ustar -cf - "$name" | gzip -n > "$name.tar.gz"
    sha256sum "$name.tar.gz" > "$name.tar.gz.sha256"
    sha256sum -c "$name.tar.gz.sha256"
    tar -xzf "$name.tar.gz" -C install
    cd "install/$name"
    diff -r "$pkg" .
    install -Dm755 ploody ../bin/ploody
    cp "$src/smoke.sh" .
    ./smoke.sh ../bin/ploody
)
mkdir -p dist
mv "$work/$name.tar.gz"{,.sha256} dist/
cat "dist/$name.tar.gz.sha256"
