#!/bin/sh
set -eu
cd "$(dirname "$0")"
checker=${1:-./check}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
run() {
    code=0
    "$checker" --cli "$1" >"$work/out" 2>"$work/err" || code=$?
    test "$code" -eq "$2"
    printf '%s\n' "$3" | cmp - "$work/err"
}
run examples/clean.py 0 SUPPORTED
test ! -s "$work/out"
run examples/demo.py 1 SUPPORTED
cmp - "$work/out" <<'OUT'
examples/demo.py:7:12: error: Incompatible types in assignment (expression has type "Animal", variable has type "Cat")  [assignment]
examples/demo.py:8:7: error: Argument 1 to "adopt" has incompatible type "Animal"; expected "Cat"  [arg-type]
OUT
run examples/unsupported.py 3 UNSUPPORTED
test ! -s "$work/out"
cat >"$work/main.py" <<'PY'
from typing import Callable
from typing_extensions import ParamSpec
P = ParamSpec("P")
def use(fn: Callable[P, int]) -> None: pass
reveal_type(use)
PY
run "$work/main.py" 0 SUPPORTED
printf '%s\n' "$work/main.py:5:13: note: Revealed type is \"def [P] (fn: def (*P.args, **P.kwargs) -> int)\"" | cmp - "$work/out"
printf 'class ParamSpec: pass\n' >"$work/typing_extensions.pyi"
run "$work/main.py" 3 UNSUPPORTED
test ! -s "$work/out"
rm "$work/typing_extensions.pyi"
printf 'def __getattribute__() -> int:\n    ...\n' >"$work/main.py"
run "$work/main.py" 1 SUPPORTED
cmp - "$work/out" <<OUT
$work/main.py:1:1: error: __getattribute__ is not valid at the module level  [misc]
$work/main.py:1:1: error: Missing return statement  [empty-body]
OUT
printf 'int(1)\n' >>"$work/main.py"
run "$work/main.py" 3 UNSUPPORTED
test ! -s "$work/out"
printf 'def stop() -> None:\n    return\n    pass\n' >"$work/main.py"
code=0
"$checker" --fixture --warn-unreachable "$work/main.py" >"$work/out" 2>"$work/err" || code=$?
test "$code" -eq 1
printf 'SUPPORTED\n' | cmp - "$work/err"
printf 'main:3: error: Statement is unreachable\n' | cmp - "$work/out"
echo "Clean, error and unsupported checks passed"
