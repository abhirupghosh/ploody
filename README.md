# ploody

**28/46 basic mypy cases and 11 selected module cases match exactly.
1/16 Python files supported in isolation (initializer only; whole package unsupported) in
[PyPA packaging #853](https://github.com/pypa/packaging/pull/853).**
These are specific workloads, not estimates of general Python coverage.

ploody is an **experimental Python type checker** written in
[Blood](https://github.com/anomalyco/blood). It reads Python source without
running it. Try it on small examples; keep mypy as your authority. Even a
supported result can be wrong. It follows some [imports](#import-roots),
but does not check arbitrary Python projects.

## Try a Linux archive

If you have a candidate and its checksum from a trusted source, on Linux
x86-64 with glibc 2.34+ run these commands from the directory containing
both files. Otherwise, [build from source](#try-it-from-source).

```sh
sha256sum -c ploody-linux-x86_64.tar.gz.sha256 &&
tar xzf ploody-linux-x86_64.tar.gz &&
cd ploody-linux-x86_64 &&
./ploody --cli examples/clean.py
```

Expect `SUPPORTED` and exit 0. See the [quick start](QUICKSTART.md) (README.md inside the archive) for
installation, intentional errors and unsupported input.

## Try it from source

On **Ubuntu 24.04 x86-64**, with network access:

```sh
sudo apt-get update
sudo apt-get install -y git build-essential clang curl ca-certificates
git clone https://github.com/abhirupghosh/ploody.git
cd ploody
make demo
```

The first build downloads Blood v0.0.23 into `.tools/` and checks the archive's
SHA-256. The demo should print `Clean, error and unsupported checks passed`,
then show [a short Python file](examples/demo.py) and **two intentional errors**.
Every Cat is an Animal, but not every Animal is a Cat. Line 7 assigns an Animal
to a Cat variable (`[assignment]`); line 8 passes one to `adopt` (`[arg-type]`).
`make demo` succeeds when the examples behave as expected.

For other Linux x86-64 setups, use glibc 2.34+, GNU Make, Clang 16+ as `clang`,
a C development environment, curl, tar, gzip, cmp and sha256sum.
See [manual build instructions](#manual-build).
Once built, `./check` needs neither Python nor Blood nor network access.

## Read a result

Pass one or more explicit `.py` or `.pyi` files to `--cli`. Use `./check` in the source checkout or
`./ploody` in the extracted archive. Diagnostics go to stdout
without a summary. Read the marker on stderr **and** the exit code: empty
stdout alone does not mean clean.

```sh
checker=./check  # use checker=./ploody inside the archive
for file in examples/clean.py examples/demo.py examples/unsupported.py; do
    echo "$file"
    status=0
    "$checker" --cli "$file" || status=$?
    echo "exit $status"
done
```

| Example | stderr | Exit | Meaning |
| --- | --- | ---: | --- |
| [clean.py](examples/clean.py) | `SUPPORTED` | 0 | No errors under ploody's rules |
| [demo.py](examples/demo.py) | `SUPPORTED` | 1 | Type errors; read stdout |
| [unsupported.py](examples/unsupported.py) | `UNSUPPORTED` | 3 | No result; check with mypy |

The last example fails on `items[0]`, not its `list[int]` annotation.
Try `"$checker" --cli --explain-unsupported examples/unsupported.py`
to see where checking stopped. An unreadable file, unknown option or conflicting
module paths can also give exit 3. Check your invocation
before reporting missing support. There is no syntax-error reporting mode.

**Exit 0 can include notes.** After setting `checker` above, try this in a
temporary directory:

```sh
work=$(mktemp -d)
printf 'x = None\nx = 1\nreveal_type(x)\n' > "$work/main.py"
"$checker" --cli "$work/main.py"
echo "exit $?"
```

Expect a note on line 3 (`Revealed type is "int"`), `SUPPORTED` and exit 0.
If any dependency is unsupported, the whole check returns exit 3 instead
of partial diagnostics. Don't count it as clean or as a type error.

## Reproduce the evidence

Run these independently from the source checkout root after `make demo` (not from the archive):

| Command | Additional requirements | What to expect |
| --- | --- | --- |
| `make test` | CPython 3.12 as `python3.12` | Blood checks, lint, unit and smoke tests, then the [frozen score](score.json): 28/46 exact matches and six separate controls |
| `make challenge` | [uv](https://docs.astral.sh/uv/) and network access | [PyPA packaging #853](https://github.com/pypa/packaging/pull/853): **expected nonzero exit** on the parent probe (1/16 vs frozen 0/16); see [why it stops](CONTRIBUTING.md#replay-a-real-change) |
| `make crossfile` | uv, CPython 3.12 and network access | [Tomli-W](evidence/crossfile/README.md) remains unsupported. **Expected nonzero exit** because two other [screening results changed](CONTRIBUTING.md#inspect-the-cross-file-replay). |

These are **development examples, not blind tests** or estimates of Python
coverage. The 46 cases come from one basic mypy test file. Of 18 misses,
17 returned unsupported in both modes. The remaining case matched the output
but earned no credit because cache metadata was not verified. Neither cache
case earns a point.

`make test` also replays [11 selected module cases](harness/modules.json) and
[10 supplemental inference and reveal cases](harness/reveals.json). These are
separate regression checks, not scores for entire upstream suites.
The packaging challenge is a comparison with the [frozen pilot](evidence/raw.json),
not a passing test for this revision. Only the initializer is supported
in isolation; the package as a whole still returns `UNSUPPORTED`.

For a broader view, see the [8,022-node fixture inventory](harness/suite/README.md).
It lists unsupported, unadapted and skipped cases alongside matches. Those
results are for the revisions named there, not a fresh score for this build,
and compare fixture output only, not CLI behavior.

None of these commands measures speed. In the **original single-file** [mypy repository pilot](repository.json),
ploody rejected the whole project and [112 of 113 individual roots](coverage.json).
That run cannot establish a project speedup. See the
[pilot results](RESULTS.md) for what the [five-line trials](paired.json) measure.

**Want to help?** [Contributing](CONTRIBUTING.md) shows how to inspect a
mismatch, report a public example or add a regression test.

## String reads

String indexing and slicing return `str`, including chained reads like
`s[1:][::-1]`. Indices accept integers (including booleans); each slice
bound also accepts `None` or omission. The checker reports invalid scalar
indices and bounds, but does not check runtime bounds or a zero step.
Dynamic indices, user-defined `__index__`, multidimensional keys and writes
remain unsupported.

## Simple f-strings

Single- and triple-quoted f-strings produce `str`. Both quote styles,
uppercase F, doubled braces and the ordinary string escapes below work.
Each replacement must fit on one physical line. The checker looks up ASCII
names, including those inside widths, and checks decimal indexing on
strings, typed lists and tuples. Fixed tuples check bounds and use the
selected element type; repeated tuples use their element type. Outer
string and list fields also accept named integer indices
and explicit `!r`, `!s` and `!a` conversions, as in `f"{text[pos]!r}"`.
Calls to resolved functions with positional name
arguments, such as `f"{format_literal(v, ctx)}"`, use normal signature
checking. A nested width may subtract `len(name)`, as in
`f"{elapsed:{widths[1]-len(suffix)}.3g}"`.

Specs support optional right alignment, decimal or nested widths and
decimal precision ending in `g`, `f` or `%`, or a single presentation code
from `bcdoxXneEfFgGs%`. This checks operands, not
runtime formatting validity. Other expressions and specs, nested conversions,
debug syntax, raw prefixes, field-free strings and unresolved forward
references remain unsupported. F-strings are not static literals for
annotations, defaults or exports. Bytes fields decline rather than dropping
mypy’s bytes-to-string warning.

Stub `__format__` methods take a positional string and may have a second
positional, defaulted nullable context. They must return `str`. Direct
calls check the inherited signature. In contrast, the unshadowed builtin
`format(value, spec)` accepts any value and an optional positional string,
not the context. F-strings do not look up a local function named `format`.

The one-argument builtin `type(value)` supports `.__name__`, `.__qualname__`
and `.__module__` reads as `str`. Ordinary expressions check the operand
as usual; formatted fields require a positional name, as in
`f"{type(obj).__qualname__}"`. Other members, shadowed `type` metadata
reads and other arities are unsupported, not assumed to be strings.

## Typed instance attributes

A named instance supports one attribute read in expressions and formatted
fields, including nested widths. The checker follows the class resolution order and
keeps imported class identities distinct. Declare fields with a bare class
annotation or an annotated assignment in a checked constructor. A direct
copy of a typed constructor parameter or a simple product of two single-token
operands can also supply the field type. Product fields are inferred during
body checking; reads before inference are unsupported.

```python
class Badge:
    caption: str

    def __init__(self, caption: str, width: int) -> None:
        self.caption = caption
        self.width = width

def render(badge: Badge) -> str:
    return f"{badge.caption:>{badge.width}}"
```

In ordinary local single-inheritance classes, unconditional first-parameter
writes in checked methods can also introduce fields from scalar literals or
simple local constructors. A write to an inherited field checks its existing
type; a class declaration checks the nearest base declaration. Scalar defaults
can carry ordinary type comments or inherit `ClassVar` storage implicitly.
Class access requires a class binding. Bare missing-member diagnostics require
a closed hierarchy and no spelling suggestion.

Private names, unresolved providers, descriptor collisions and instance
writes that require untracked narrowing are refused. A constructor can
narrow one plain class-body field on its receiver without changing peer
or class reads. Straight-line scalar reads use that path until a field
overwrite or receiver rebinding, after evaluating the right-hand side. Only the declaring constructor
can initialize a deferred `Final`.
This does not check definite initialization.

## Static protocol checks

Plain source classes can declare typed instance methods. An imported
`typing.Protocol` (including a renamed or qualified import) can require
one to eight ordinary methods and writable annotated attributes:

```python
from typing import Protocol

class Reader(Protocol):
    label: str
    def read(self, size: int) -> int: ...

class Stream:
    label: str
    def read(self, size: object) -> bool: return True

reader: Reader = Stream()
```

The defining module, not the spelling of an alias, identifies each class.
Lookup follows the implementation's C3 order. Methods use fixed positional
parameters (contravariant, ignoring positional names like mypy) and covariant
results. Writable fields are invariant; properties, final attributes and
class variables cannot supply them. The declared protocol still controls
member reads, calls and writes through the annotated value.

This is not runtime duck typing. Protocol construction, explicit subclasses,
runtime guards and `@runtime_checkable` are unsupported. Use `pass` or `...`
on the signature line or as the sole indented statement, with concrete
non-protocol types. In fixture mode a supplied Protocol requires the
validated typing, _typeshed and builtins contracts used for generic calls;
a marker alone is insufficient. A scalar field in place of a required
method produces a conflict showing the bound callable type.

Generic or recursive requirements, defaults,
variadic or keyword-only parameters, overloaded methods and mixed field/method shapes
on matching names can cause the entire check to decline, even for an
otherwise unrelated class in the linked modules.

## Typed containers

For simple module or checked function variables, use an initialized annotation
such as `counts: dict[str, int] = {"red": 2}` or `xs: list[float] = [1, 2.5]`.
Type arguments are unshadowed `bool`, `int`, `float`, `str`, `None` or `object`.
Items can be scalar literals or simple typed names. Empty containers with a
matching annotation, trailing commas and
later assignments of the same literal shape are supported. Errors identify the
zero-based list item or dictionary entry (at its key).

The same annotations work for parameters and return values, including
calls to imported functions. A matching parameter or return annotation supplies
the type for a literal. Already typed lists and dicts are invariant: `[1]` can be
passed to a `list[float]` parameter, but a `list[int]` variable cannot.

Top-level `dict` annotations also accept nominal keys and `type[T]` keys,
including imported stub aliases. Inherited dictionary fields support reads,
item writes and replacement. In `flags: dict[type[Event], bool]` a subclass
object is a valid key, but its instance is not. A whole dictionary with a
narrower key type is not interchangeable. Nested nominal keys, generic
key classes and unions of class-object keys remain unsupported.

Constructor parameters can pair `dict[type[T], V]` with
`Container[type[T]]` and an optional trailing `None`. The membership arm
checks dictionary **keys**, so `{Alarm: 1}` can satisfy that union even if
`V` is `bool`; `{Alarm(): True}` cannot. The same distinction applies to
list, tuple and set literals. This covers imported and inherited constructors,
not arbitrary structural implementations of `__contains__`.

Bare `dict` means `dict[Any, Any]` without importing `Any`. It still requires a
dictionary, but keys and values are dynamic: a read like `data[0]`, iterating
keys and unpacking `data.items()` yield dynamic elements. Assigning a bare
dictionary to a typed dictionary variable preserves its declared key and
value checks. Shadowing the builtin in the annotation scope is unsupported.

In closed source modules, `from typing import NamedTuple` can introduce
class declarations or factories like `Stop = NamedTuple("Stop", [("zone", int), ("name", str)])`.
The first import may also bind `Tuple`, `Optional`, `Union` or `Any`; these
do not expand the allowed field types (`int`, `str`, `bool`). Declare all
records before using them. Literal constructor arguments, field reads and
flat unpacking share the same field order. Defaults, field writes, indexing,
subclassing and exporting records remain unsupported.

`typing.TypedDict` records keep their fields through imports,
including aliases, re-exports and function signatures. A contextual dict
literal or keyword constructor checks missing and extra keys and item types.
String literals and single string `Literal` keys select the field type for
reads and writes. Writable fields are invariant, including requiredness.

```python
from typing import NotRequired, TypedDict

class Entry(TypedDict):
    name: str
    count: NotRequired[int]

entry: Entry = {"name": "sample"}
entry["count"] = 2
reveal_type(entry["name"])  # str
```

A class can combine earlier local records, including functional definitions,
with an optional `TypedDict` marker. Each base keeps its required keys;
`total=False`, `Required` and `NotRequired` on the child apply to new fields.
Duplicate bases and overwritten fields are errors. After a conflict, reveals
use the leftmost base's type unless the child redeclares the field.
Nested records are supported. Module-level functional definitions such as
`Row = TypedDict("Row", {"row-id": int}, total=False)` use the same field
checks. The literal name must match the binding, keys must be unique string
literals without quotes or escapes that need rendering, and fields take
known simple type names or `None`, optionally wrapped in `Required` or
`NotRequired`. Computed fields or totality, imported record bases,
and dictionary unpacking are outside this subset.
A supplied replacement for `typing` still blocks intrinsic resolution.

As a statement, `entry.update({"count": 3})` checks only the supplied
fields. A TypedDict patch may also supply a subset with identical field
types. `entry.pop("count")` returns the field type; like module-level
`del entry["count"]`, it diagnoses required or unknown keys. Both accept
a string literal or a single string `Literal` key. Unknown public method
calls such as `entry.clear()` report a missing attribute when used as
statements. Pop defaults, extra patch keys and unmodeled methods such as
`setdefault` remain unsupported.

For either declaration form, `entry.get("name")` returns the required field
type. An optional field includes the positional default (or `None` when
omitted). An undeclared key returns `object` because a more specific record
may supply that field. Keys can be string literals or string `Literal` unions;
an ordinary `str` variable is unsupported. Defaults are limited to simple
nominal values and `None`; keyword arguments and unpacking are unsupported.

Import `Mapping` directly from `collections.abc` or `typing` for a read-only
view. A `dict[str, int]` fits `Mapping[str, float]` but not `Mapping[object, int]`:
values are covariant, keys invariant. Both `dict` and `Mapping` also accept
`Any` imported from `typing` as the value type. In `Mapping[str, Any]` the key
still has to be a string. Bare `Mapping` means `Mapping[Any, Any]` without
importing `Any`. Direct `isinstance(x, Mapping)` guards narrow an object or
dynamic value to this read-only view, preserving known mapping and dictionary
arguments. Key iteration, unpacked `items()`, length and indexed reads are
checked. Indexed writes and calls to dictionary mutators such as `clear()`
are errors on a mapping; other mapping methods remain unsupported.

An unshadowed `id(x)` returns `int` for one supported positional argument.
For example, `key = id(x)` can guard a read from `cache: dict[int, str]`
with `if key in cache:`. Both `in` and `not in` work on non-union mappings.
For a dictionary the probe type must match the key type unless the key
type is `Any`; other probes may need narrowing. Indexing still checks keys.

```python
def scores(items: list[int], *, labels: dict[str, int]) -> dict[str, int]:
    return labels

result: dict[str, int] = scores([1], labels={"red": 2})
```

Nonempty dictionaries can also infer their key and value types independently.
For example, `data = {"rows": [{"n": 1}]}` infers `dict[str, list[dict[str, int]]]`.
Passing that name checks the inferred type. Passing a literal instead lets
the parameter constrain nested dictionaries and lists, including empty ones.
Dictionary keys stay scalar; values can be lists or mappings, and list
annotations can contain mappings. An imported `Mapping[str, Any]` still
checks outer keys and parses every nested item. In unannotated functions
use `--check-untyped-defs` to check the body.

A named list supports standalone positional `append(value)`. In a checked
function, a fresh local `out = []` can infer its element type from a first
append, including one in a loop that may run zero times. Later appends
check that type rather than widening it. An unresolved empty list or a
read before inference rejects the check. Fixed-width tuple elements with
scalar or imported `Any` fields support append and flat loop unpacking.
`extend(expr for name in source)` checks a single generator over a list
or dynamic source; the name does not escape. In a loop, a dynamic
`isinstance(value, Mapping)` test can precede a boolean `elif` including
`and not all(predicate(x) for x in source)`.

Single-clause list comprehensions evaluate the iterable before binding the target,
check nominal result elements against a contextual list type, and restore shadowed names.
Filters, async clauses, and multiple clauses remain unsupported.

Other uncontextualized empty containers, standalone list literal inference, mixed joins
requiring optional types or arbitrary protocols, literal arguments to unknown
keywords, standalone generic variable declarations in implementations, mutable defaults,
set and dictionary comprehensions, literal unpacking, indexing other than string, dictionary, mapping and
sequence-union reads, and other mutations are unsupported.
The offline suite checks imported calls before a keyword rename, with a stale
caller, and after repair, including the suggested name and definition note.
To compare the offline cases with mypy 1.20.2 after building:

```sh
VERIFY_MYPY=1 uv run --no-project --python 3.12 --with mypy==1.20.2 python harness/test_containers.py
```

## Typed iteration

In checked functions, an indented `for name in expression:` checks the
expression (including call arguments), assigns its item type to the target
and checks each body statement. Lists yield elements, dictionaries and
mappings yield keys, strings yield strings, bytes yield integers and
typed streams yield their line type. A named string supports `encode()`.

Named strings also support `replace(old, new)` with two positional string
arguments. A top-level conjunction can start with a Boolean name followed
by a predicate such as `enabled and ':' in text`. The predicate must not
read the tested name. A branch can update a string parameter from its own
value, as in `s = s.replace(":", "-")`.

Named strings and string literals support `join` with one positional
argument: a typed list, a list of scalar literals, a typed generator or a
generator expression. The result stays `str` even on an argument error.

A generator expression such as `", ".join(str(n) for n in numbers)` checks
the source using the same iteration rules as a loop. The target shadows
an outer variable only inside the item expression. The item must match
`str` for a join or `T` for a `Generator[T, None, None]` parameter.
Builtin `all(predicate(x) for x in xs)` checks the body, accepts any
supported item type and returns `bool`, even on a body argument error.
Only one synchronous clause is supported. Its target can be one name or
a flat pair of distinct names over mapping `.items()` or a named list of
fixed two-field tuples. Filters, nested or starred targets, multiple clauses
and standalone generator expressions are unsupported.

For `dict[K, V]` and `Mapping[K, V]`, `for key, value in data.items():`
checks both targets against the ordered pair K, V. The receiver can also
be a checked call. Flat tuple and list targets work, including arity
diagnostics. Apart from named lists of tuples, other unpacking sources, starred, repeated and nested
targets, and binding the whole pair to a single name are unsupported.

Use `from typing import Callable` or `import typing` with
`typing.Callable`. Fixed positional signatures, including `Callable[[], R]`,
check argument types contravariantly and results covariantly. A named
function passed, returned or assigned at declaration can have extra
defaulted positional parameters. Anonymous callback calls reject keywords;
`Callable[..., R]` checks argument expressions but not their number or types.
Callbacks can take and return callbacks. A single-argument identity helper
with matching `Callable[P, T]` input and result can forward a checked named
function, preserving positional-only and keyword-only parameters and
defaults. This requires a local ParamSpec and an unconstrained invariant
result variable. Direct and stored calls check each signature independently.
A previously defined local decorator with signature `(T) -> T` for a fresh,
unconstrained invariant TypeVar preserves the signature of a fully annotated
ordinary function or instance method. Both bodies are checked. Calls on a
fresh local instance such as `Service().send("ok")` bind the receiver too.
This does not implement general decorators, variadic forwarding or overloaded
function values. Narrowing by reassignment remains unsupported.

A function or ordinary method returning `None` can start with one local
`def`. Its body is checked separately, without an implicit receiver. The
parent can call it directly with positional literals or parameters. The
supported bodies are straight-line scalar operations, fresh assignments,
simple returns and placeholders. Captures, recursion, rebinding, escapes,
keyword calls and arity mismatches with partially matched slots are refused
rather than reporting incomplete diagnostics.

A fixed positional `Callable` can supply lambda parameter types at declaration,
in a return statement or as an argument to a non-generic function. For example,
`inc: Callable[[int], int] = lambda x: x + 1` checks both the body and calls
like `inc(2)`. Immediate calls such as `(lambda a, b: a + b)(1, 2)` infer
parameters from positional arguments instead. A fresh assignment can infer a
zero-argument lambda returning an int, float, bool or str. Bodies are limited
to scalar literals, stable names and simple arithmetic. Unresolved parameters,
defaults, variadics, nested lambdas and uncertain captures remain unsupported.

Calling an ordinary variable holding a `bool`, `int`, `float`, `str`, `bytes`,
list, tuple or dictionary can report `"..." not callable` after checking
its arguments. This does not extend to unions or starred arguments.
An unsupported argument still discards all pending diagnostics.

Import `Generator` directly from `typing` or `collections.abc`. A checked
`Generator[T, None, None]` producer must have a standalone `yield` or
`yield from`. Both work in supported loops and `if`/`else` arms, including
named boolean guards in generators (retesting the narrowed flag in a ternary
is unsupported). A named list can guard a suite, and a named string can
select a conditional expression. A guarded assignment of `True` or `False`
to an existing non-final local `bool` widens the current arm back to `bool`,
leaving the opposite arm's refinement intact. Each value or delegated iterable item
is checked against T (a scalar builtin, `object` or `None`). Delegation
uses the same item types as single-target loops and checks call arguments
even for recursive producers. Loops over imported producers also bind T.
Falling through or returning without a value is valid for a `None`
completion. For a supported scalar third argument, the producer must
return a compatible value.

In a top-level function annotated `Any` or `object`, a standalone yield
makes the whole body a generator. Both accept arbitrary yielded items,
including a bare yield and delegation to `Any`. Only `Any` permits an
arbitrary completion value; `object` requires a `None` completion. An
incompatible scalar or callable annotation produces one signature error
without skipping checks inside the body. Calls retain the declared type.
Supplied interfaces must prove the generator and builtin contracts;
delegation in these new fixture cases requires a dynamic operand.
Consuming a yield expression, non-`None` send types and async generators
remain unsupported.

Loops can contain `if`/`elif` chains with an optional `else`. Each guard
can use a compound condition, scalar comparison or test the same local with `isinstance`.
Each `elif` sees the unmatched path. Only arms that continue contribute
to the type after the chain, including the unmatched path without an
`else`. Each arm allows stable local writes, calls, assertions, yields,
nested loops and terminal exits. If every path returns or raises, further
statements in that iteration are unsupported.

Guards may nest inside other arms and can enclose loops. A `for` loop can run zero times: narrowing an
existing target inside it does not narrow it afterward, and a return inside
it alone does not satisfy a required return. This is not a definite-assignment
check. Unsupported iterators, loop `else`, `for`-targeted `break` and `continue`,
type-changing back edges and unmodeled body statements reject the whole
check rather than publishing partial diagnostics.

Inside checked functions, indented `while` suites use the guard and loop
body rules above. A false condition can bypass the body; `while True` and
`while 1` have no such exit. Only the false condition and reachable
`break` paths join after the loop. `continue` and body fallthrough repeat
the loop, while `return` and `raise` leave the current path. A loop with
no continuing exit satisfies a required return. Statements after an
unconditional exit and writes requiring a back-edge fixed point are unsupported.

## Synchronous context managers

An indented `with` can list multiple managers, each optionally binding a
fresh simple name. A local or imported class must directly derive from `object`
and define both `__enter__(self) -> T` (known, non-dynamic T) and
`__exit__(self, kind: object, value: object, tb: object) -> None`.
In source, exit parameters may also be unannotated. For plain local
classes, missing hooks and incorrect fixed positional arity are reported
at the manager expression. An invalid enter cannot supply an `as` binding.
An inline ellipsis stub may instead declare `kind: type[BaseException] | None`
and/or `value: BaseException | None` with unshadowed builtins. Each of the
three slots also accepts `object | None` in such stubs. This is a check
of implicit exit arguments, not general `type[T]` or explicit method calls.
The checker checks the manager expression and the suite in the enclosing
scope; `as` binds T, not the manager. Suites use the conservative guard
rules (no returns or new inferred assignments). Use `--check-untyped-defs`
for unannotated test functions. Unknown managers, async managers,
destructuring and exception suppression are unsupported, not skipped.

Replay the bad call and repair against mypy after building:

```sh
VERIFY_MYPY=1 uv run --no-project --python 3.12 --with mypy==1.20.2 python harness/test_with.py
```

Bare builtin exception classes from the supported `raise` subset can be
passed to an `object` parameter. This doesn't model general class objects
or constructor signatures. Container literals with an `Any` or `object`
item context also accept nominal bindings and unshadowed `bytearray()`;
other buffer constructors and buffer conversions aren't inferred.

### Caller-only development probe (not a project replay)

After building, run with network access:

```sh
./harness/setup.sh
harness/.venv/bin/python harness/probe_callers.py
```

The probe reads both unchanged test files and package initializers from a
checksum-pinned Tomli-W 1.2.0 archive. It supplies small typed substitutes
for the writer, tomli, datetime and pytest. In particular, the manager accepts
an object; it doesn't verify the real overloads or exception suppression.
Both tools check both roots together with `--check-untyped-defs`. Only the
stub's `dumps` keyword changes from `indent` to `indent_width` and back.

Both report 0/3/0 errors. With invalid then style as roots, both print
style 280:9 and 293:9 before invalid 22:9 on rename. Reversing the roots
reverses those file blocks. The probe checks exact stdout bytes, including
each definition note, in both orders. This says nothing about checking the
real writer or the rest of the project.

To check the recursive writer **slice** with the same two callers, set
`TOMLI_W_ROOT` to a checkout of Tomli-W at `a8f80172ba16fe694e37f6e07e6352ecee384c58`:

```sh
PLOODY_COMPARE_MYPY=1 TOMLI_W_ROOT=/path/to/tomli-w harness/.venv/bin/python harness/test_modules.py -k recursive_writer_slice
```

This keeps `Context`, `dump`, `dumps` and `gen_table_chunks` together from the
source instead of substituting a writer stub. It replaces the imports, module
constants and remaining helpers, and uses the same external stand-ins as
the caller probe. It checks the rename and repair in both root orders, plus
a bad argument to the recursive call. The ten-file project remains unsupported.

## Changing the checker

Run **`make boundaries`** before handing off a change (also in `make test`).
All checker files share a Blood namespace. An unqualified call or a method on
another file's type can introduce a dependency without an import.

- Put CLI handling in `main` and orchestration in `project`. Only project
  combines import bindings, declarations and statement checking in production.
- Keep those passes independent. Statements can delegate to expressions;
  expressions must not reach back into statements. Keep the stdlib list a leaf.
- Share syntax in `lexer`, types and checking state in `model`, reporting in
  `diagnostics` and failure handling in `support`. Shared files cannot reach passes.
- Register a new file in both tables in [the verifier](harness/boundaries.py).
  `API` assigns cross-file symbols to their defining files, including methods.
  `ALLOWED` names direct dependencies. Keep helpers local by default; don't
  widen the policy just to silence a failure.

The gate checks all paths in the allowed file graph for cycles, entrypoint
dependencies and forbidden feature reachability. Every cross-file reference
reported by Blood's `map --outline --all` and `show --callers --kind all`
must use an allowed edge and an API symbol. Thus the reported graph inherits
the policy's path restrictions. This verifies a finite graph, not the
compiler's completeness, individual field access, external packages, runtime
data flow or Python type soundness. The API is a repository rule, not Blood
visibility. Negative tests mutate temporary checker copies.

## Rebuild a candidate

For an existing archive, check out the commit in its `REVISION` file.
Start with a clean Git checkout; tracked changes block packaging. With the source build
dependencies above plus Git, Bash, GNU coreutils, GNU tar and diffutils,
run `make test-package`. It builds committed HEAD twice in separate temporary
directories, downloads and verifies Blood each time, smoke-tests each extracted
installation and compares the archives byte for byte. Untracked files are
excluded. Use `make package` for a single build. Both write the tarball and
SHA-256 sidecar to `dist/`; neither publishes anything.

For matching bytes use the same host toolchain (tested on Ubuntu 24.04 with
Clang 18.1.3); system linker, libc and compression tool changes can affect
the digest. Run `make test` separately before handing off a new revision.

## HTTPX cross-file correctness

Run **`make httpx-replay`** with uv, Python 3.12 and network access.
[One unchanged caller](evidence/httpx_replay/) breaks when a required
argument is added and becomes valid when it gets a default. The reference checkers
detect and clear the error; ploody reports unsupported.

## Packaging reference: 5 → 1 → 5

The following table is historical. **`make challenge` stops on the first difference**
and does not reach patch or revert on this checker. With [uv](https://docs.astral.sh/uv/)
and network access, it downloads two checksum-pinned packaging snapshots into
a temporary directory. The full replay is designed to apply changes to
metadata, tags and version, then revert them.
The pinned mypy 1.20.2 reference uses Python 3.12 defaults, not project settings.

| State | mypy errors | Frozen pilot files supported |
| --- | ---: | ---: |
| Parent | 5 | 0/16 |
| Patch | 1 | 0/16 |
| Revert | 5 | 0/16 |

The command checks the frozen pilot, **not parity**. It now flags the
initializer on the first probe: its copyright f-string checks cleanly,
matching isolated mypy on parent, patch and revert. The other 15 files
and the combined invocation still return unsupported in all three states.
Both revisions exit 1
in mypy. The four disappearing errors are in metadata; the missing
`_manylinux` import remains. See [diagnostics](evidence/raw.json) and
[replay notes](evidence/Replay.md). Daemon timings compare mypy with dmypy,
not ploody.

The [four-checker project benchmark](evidence/Project.md) repeats the replay
with compiled mypy, dmypy, ty and ploody. It separates semantic overlap from
exact diagnostics and publishes paired costs only for equivalent results.
Its 0/16 counts are historical. In the [separate untimed replay](evidence/d3f709d.json)
at [d3f709d](https://github.com/abhirupghosh/ploody/commit/d3f709dfe292903816f377b8727d62c28dddd23a),
only the initializer checked cleanly in isolation, matching fresh mypy in
all three states. The package remained unsupported. To repeat, use that
revision in the benchmark's diagnostics-only instructions.

Start with a failing test for the first unsupported construct in metadata.
The goal is native project checks matching the reference in all three states,
including status, locations, codes, messages and notes in order within each
file. Do not skip imports, call mypy from the checker or count unsupported
as clean. The challenge flags changed probes for review; add a diagnostic
comparison before replacing the unsupported baseline.

**Cross-file development replay:** `make crossfile` reproduces [Tomli-W](evidence/crossfile/README.md)'s
0 → 3 → 0 mypy errors after a keyword rename and restoration. Ploody returns
unsupported in every state. The historical run enabled untyped body checks
only for mypy. [`make crossfile-matched`](evidence/crossfile/MATCHED.md) enables
them for both: the two package files and empty test initializer pass individually,
but neither caller file does.

## License

ploody is available under the [MIT License](LICENSE).
The [mypy fixture license](harness/MYPY-LICENSE), [Blood MIT license](licenses/Blood-MIT.txt)
and [third-party notices](licenses/THIRD-PARTY-NOTICES.md) apply to their
respective upstream materials. Packaging source is fetched, not bundled.

## Checker options

Use --fixture instead of --cli for the unit fixture's main module/line-only format.
Optional --check-untyped-defs, --warn-return-any and --cache-dir DIR precede the path. Cache paths are
accepted for harness compatibility only: every invocation checks from scratch.

In fixture mode only, `--warn-unreachable` checks a restricted single module
without imports or classes. It reports the first non-exempt statement per
dead suite after a return, raise or literal `assert False`, and in the
unselected arm of a literal boolean `if` with read-only arms. More complex
control flow, including short-circuit expressions, and dead statements the
checker cannot validate return unsupported. This mode is not part of the
frozen fixture score.

To investigate exit 3, add `--explain-unsupported` before the paths in either
mode. For example, `./check --cli --explain-unsupported examples/unsupported.py`
leaves stdout empty and prints these two lines to stderr:

```text
UNSUPPORTED
examples/unsupported.py:2:17: unexpected trailing tokens
```

The second line describes the first failure **in checker order**, not necessarily
the earliest line: scanning precedes body checking, and imports can fail inside
a dependency. Locations use the physical file, one-based row and one-based
UTF-8 byte column of the token or enclosing construct. Unknown locations are
omitted. The explanation is not a type diagnostic. Exit codes and supported
results are unchanged; no partial diagnostics are published.
When a supplied record fails shared validation, its source location takes
precedence over a subsequent stub import failure. Use `--explain-interface`
to see the downstream binding and the failed proof together.

For ordinary functions without a return annotation, a typed parameter is
enough to check the body by default. Use `./check --cli --check-untyped-defs tests.py`
to check fully unannotated bodies too, including parameterless tests and
functions in local dependencies. The missing return type remains dynamic.
By default, fully unannotated free functions still bind fresh locals and
resolve direct calls to earlier functions in the same module. Literal arguments
are not checked against the signature. Simple assignments and returns can
use literals or those calls. Local `int`, `str`, `bool` and `float` annotations
produce an unchecked-annotation note; `reveal_type` on a dynamic local reports
`Any` and explains why. Unresolved calls, repeated bindings and unsupported
expressions refuse the whole check, including any earlier notes.
Bare returns are also supported. Plain unannotated instance methods on local
root classes can use bare or literal returns by default, as can unchecked
overrides with proven signatures. This does not enable implicit method calls,
name lookups in return expressions, or standalone methods in checked mode.
Constructors without return annotations need an annotated parameter beyond self
for nontrivial bodies. Their implicit return type is None.

Replay the mode comparisons with
`VERIFY_MYPY=1 uv run --python 3.12 --with mypy==1.20.2 python harness/test_untyped.py`
after `make build`. The normal test suite uses fixed expectations offline.

## What is checked

The lexer joins lines inside matched `()`, `[]` and `{}` or after a backslash,
retaining physical rows and one-based UTF-8 byte columns. Matching delimiters
does not enable indexing or generics beyond the typed containers above. A standalone
unprefixed string can open a module, class or function body. Unprefixed
single- and triple-quoted literals are also checked as str values. Triple
quotes allow physical newlines, including backslash-newline joins. Both
forms decode escaped quotes, backslashes, a/b/f/n/r/t/v control escapes
and fixed-width x/u/U hex escapes for ASCII. Adjacent strings on one
logical line form a single expression, including across comments inside
parentheses. Plain runs reveal the combined decoded literal. A run with
any supported f-string reveals `str` and checks every replacement field.
Other escapes, prefixes apart from the simple f-strings above and physical
joins inside short strings are unsupported.

On a known `str`, `lower()`, `upper()`, `capitalize()`, `casefold()`,
`swapcase()` and `title()` return `str`, including after calls and slices.
They take no arguments. The same chains support positional `rjust(width[, fillchar])`
with an integer or boolean width and a string fill. Keywords and custom
index protocols are unsupported. Same-named user methods keep their own signatures;
binary strings are not covered by this rule.

Replay the focused comparisons after building with
`VERIFY_MYPY=1 uv run --python 3.12 --with mypy==1.20.2 python harness/test_strings.py`.

The checker handles simple per-parameter
type comments, function signatures on the header or before the first body
statement, and bare or code-specific inline `# type: ignore`. Codes can contain
Python keywords, as in `# type: ignore[no-any-return]`. An ignore can suppress
a diagnostic within its expression span, not an unsupported construct.
File-wide ignores, arbitrary type expressions and general syntax recovery are
not supported. See the [fastparse replay](harness/README.md) for the pinned subset.

Column-one `# mypy: ` comments in Python sources support `warn-unused-ignores`
for bare ignores on single-line module name assignments, and
`enable-error-code` / `disable-error-code` for `name-defined` (enable wins).
The checker reports unknown settings, unterminated quotes and prohibited
`strict` and `python-version` settings. It refuses unmodeled options rather
than treating them as unknown. Truthiness lists are accepted only without
statements. The inline parser in `config` reserves the mypy 1.20.2 option
names and is called only by the lexer.

A declaration pass records base
classes, constructors and signatures, then a second pass checks expressions and
statements in module and function scopes. Rules include nominal inheritance,
simple quoted references, simple variable and function type comments, positional
and keyword calls, limited literal inference, assignments and returns. The subset recognizes
the built-in nominal primitives directly and selected imports from `typing`;
it does not load typeshed. A narrow set of guards is
accepted, not Python control-flow analysis. Unrecognized constructs abort the check
instead of emitting the diagnostics from a partially parsed file.

A source module can wrap `from` imports in one `try` / `except ImportError`
after optional future annotations and a static `__all__`. The handler must
assign the same names once each, using strings, integers, booleans or flat
tuples of those literals. Every import must resolve to a checked, non-final
value of exactly the fallback type. Missing providers, other statements
and general exception handling are not covered by this rule.

In fixture mode, a supplied typing interface must be a closed stub. The first
project match wins over the library root; there is no fallback on failure.
The checker validates all declarations before using annotation markers for
`Any`, `Callable`, `Final`, `Literal`, `Optional`, `Union` or the
`TYPE_CHECKING` guard. It accepts zero-valued placeholders (`object()` for
`Any`) under mypy's special-form rules, not arbitrary same-named values.
Unconstrained type variables, simple generic classes, covariant protocols
and identity signatures can be checked within that stub but do not authorize
class operations, decorators or factories in consumers. Unverified imports,
rebinding, explicit exports, conditional definitions and larger
interfaces return unsupported. Each contract, including each shared root,
is limited to 256 KiB of UTF-8 source and 4,096 logical lines. Exceeding
either limit refuses the contract rather than checking a prefix. This is
not validation of the Python runtime or the complete builtins environment.
For both forms of TypedDict, the fixture checker also resolves the closed
`typing`, `abc`, `builtins` and `_typeshed` stub graph. It checks the
`_TypedDict` fallback to `Mapping[str, object]`, generic slots and variance,
method signatures and overloads before using the shape for constructors,
key reads and writes, calls and verbose reveals. This does not enable
general mapping methods, recursive shapes or arbitrary builtin operations.
Across assignments, arguments and returns, a source can have extra keys.
Writable keys must match in requiredness and value type, including equivalent
scalar unions in different orders. With a verified fixture provider,
`ReadOnly` scalar and scalar-union fields allow narrower values and, as in
the pinned mypy, either requiredness. A read-only key cannot satisfy a
writable one. Updates to shapes with read-only fields decline atomically.
A smaller builtins contract with only a plain `dict` supports scalar record
fields and keyword construction, not `dict(...)` or indexing.
For module-level `typing.Dict` literals and indexed assignments without a
constructor call, the fixture checker instead verifies the Mapping-backed
`dict` contract, including invariant key/value slots and `__setitem__`.
This path accepts scalar literal operands only. Reads, aliases of dictionary
values, method calls and unary operators discard the entire result.
A missing dependency or unverified declaration discards the whole result.
CLI roots use the separate, restricted component contract under Import roots below.

Unary `+`, unary `-` and the unshadowed builtin `abs` return `int` for
`int` or `bool` and `float` for `float`. Signs bind after calls and before
multiplication; repeated signs preserve integer literal reveals.
Numeric products and sums yield `float` with a `float` operand and `int`
otherwise (including two booleans). Strings concatenate with strings and
repeat with `int` or `bool` on either side. Multiplication binds more tightly
than addition, which binds more tightly than comparisons.
Other arithmetic, signed defaults and signed container items remain unsupported.

Single ordering expressions (`<`, `<=`, `>`, `>=`) check numeric pairs
(`bool`, `int`, `float`) and string pairs. Mixing strings and numbers is
an operator error. Checked functions can use such a comparison in an
indented `if` with an optional `else`. Both suites are checked in source
order and accept calls and `pass`. Either suite may end in a checked
`return` or `raise`. Outside loops, two terminating arms complete the function.
If a checked branch can reach the end of a function that requires a
value, the checker reports a missing return at the definition. This
includes an unmatched guard without a final `else`.
Scalar `!=` also works as a
non-narrowing comparison. Nested `if` suites start with their enclosing
arm's refinements. An inner return or raise ends only that path; an
exhaustive pair of exits also ends the enclosing arm. A named boolean can
also guard a suite. In a function's top-level `if`/`else`, both arms can
initialize the same fresh locals with `str`, `bytes`, `bool`, `int` or
`float` values. The first arm sets the inferred type, not a value visible
to the second arm. Incompatible initializers report assignment errors;
partial definitions and joins requiring subtype widening are unsupported.

Straight-line function code can initialize distinct fresh names together
(`start = end = 0`). The checker infers one scalar value before binding
any target, using the same five types as branch locals. Chained writes
to existing names, attributes or subscripts remain unsupported.

Checked functions can test typed method calls in `if` and `elif` arms.
The call uses the inherited signature and checks arguments before testing
the result. Supported results include bool, int, float, str, bytes, list,
dict, Mapping and instances with a validated `__bool__`. Neither arm
narrows the receiver. Outside loops and exception handlers, `elif` requires
a direct method call, optionally negated or parenthesized. Dynamic and
void method results are unsupported as conditions.

Checked function guards can combine comparisons and the scalar tests below
with `not`, `and` and `or` (in decreasing precedence) and parentheses.
An unchained `==` between two builtin strings checks both operands without
narrowing either. This guard rule does not cover user-defined equality.
Within a compound or nested guard, typed local booleans, strings and containers
can be tested for truth, as can direct calls to local boolean functions and builtin `all`.
The right operand sees the left operand's true path for `and`, false path
for `or`. Alternate paths merge per local; `not` exchanges the two paths.
Boolean locals can narrow to `Literal[True]` or `Literal[False]`. Joins
requiring new unions outside the input type, constant truth operands,
and value-producing boolean expressions are unsupported.

A direct test like `if x.member:` can narrow a resolved `T | None` attribute
on a function parameter. The true arm sees `T`; the false arm keeps the
union because a non-None value may be falsy. The fact belongs only to that
parameter and member. Rebinding the parameter, writing the member, longer
chains and scalar types requiring literal refinements (`bool`, `int`, `str`,
`bytes`) are outside this rule.

The same suites accept `if isinstance(x, str):` and `if not isinstance(x, str):`
on a typed local or parameter. The second argument can also be a flat,
nonempty tuple of distinct classes, as in `isinstance(x, (int, models.Item))`.
The test must be the unshadowed builtin. Targets can be unshadowed scalars
(`bool`, `int`, `float`, `str`, `bytes`), `list`, `tuple` or resolved imported classes,
including aliases and qualified names. A straight-line assignment like
`kinds = (list, tuple)` captures the classes at the assignment, including
through aliases. These bindings are local to the module or function and
usable as class info, not general tuple values. Rebinding, ambiguous shadows
and parameterized runtime targets are unsupported. An `object` or `Any`
narrows in tuple order on the positive path, omitting
subclasses already covered by a base. Unions keep input order. Testing a
base against a subclass leaves the base on the negative path. An integer is
not a runtime float. Only continuing paths contribute to the joined type,
in declaration order for unions. Aside from these guards, dynamic values,
statically impossible arms, some overlapping numeric unions, nested tuples
and local class targets remain unsupported. The reduced Tomli-W writer
line 103 guard is tested with both a two-class stub and the CLI datetime
fallback. Neither checks the complete writer or the full typeshed dependency.

Inside the builtin `bool(...)`, a leading instance test narrows the local
for the remaining `and` operands only. These can be variable-length list
or tuple names followed by an optional boolean expression. For example,
`bool(isinstance(x, list) and x and all(valid(v) for v in x))` checks the
generator with the narrowed iterable. The raw conjunction can return an
empty list, so this rule does not give it type `bool` outside the conversion.

String containment (`needle in text`, `needle not in text`) returns `bool`
without narrowing. Boolean predicates can combine with `and`, `or` and
`not`, including in a conditional expression. Invalid scalar operands
report an operator error. Container and bytes haystacks, chained comparisons
and arbitrary truthy operands are outside this subset.

Scalar conditional expressions (`yes if condition else no`) accept a boolean
value, a supported comparison or the same `isinstance` guards, with optional
`not`. Both arms are checked under their own refinements; neither changes
the following expression. For example, `"true" if flag else "false"` reveals
two literal alternatives directly but infers `str` when assigned. Distinct
scalar types form a union. Constant boolean tests, reusing a tested boolean
name inside an arm, arbitrary truthiness, dynamic results and calls returning
`None` as arms are unsupported.

Checked functions can raise an unshadowed builtin class or its direct
construction with positional arguments: `BaseException`, `Exception`,
`ValueError`, `TypeError`, `RuntimeError`, `NotImplementedError`,
`AssertionError`, `LookupError`, `KeyError` and `IndexError`. Arguments are
checked. Raising a concrete non-exception value produces a `misc` error.
Bare re-raises, chaining, dynamic raised values, user-defined exceptions
and statements after a terminating path remain unsupported.

The [CLI starter replay](evidence/starter/README.md) exercises the
module-level `if __name__ == "__main__":` guard (calls or `pass`),
`import sys` with optional alias, `sys.argv` as `list[str]` and integer
indexing of that attribute. Positional `print`, `len` of strings or typed
containers and `float` of strings or numbers are supported.

A `try` directly in a function or a `while` or `for` body accepts one named
builtin exception handler. Inside a `while`, either suite can also
`break` or `continue`; a handler exit alone does not end the normal path. Both
suites check calls, `pass`, simple local assignments, returns and raises.
The protected suite stays flat. A handler can nest `if`/`elif`/`else` guards.
Only continuing arms join with normal completion; an omitted `else` keeps
the unmatched path. New bindings inside conditional arms are unsupported.
The handler may re-raise or use `raise ... from None`. It cannot read a
fresh try local before assigning it. A terminating handler preserves the
normal path's locals; two continuing paths must introduce identical local
types. Writes to existing locals must preserve their entry types. Other
joins, shadowed exceptions, tuples, aliases, nested `try`, `try`-`else` and `finally`
are unsupported.

A separate closed form checks `except E as err` at module level or in a
checked function. It requires a pass-only protected suite, fresh targets,
and plain nominal classes rooted at `BaseException` or `object`. Flat
tuples drop redundant subclasses for typed reads before reassignment.
Handlers may check zero-argument constructions against a single target
or read declared locals. Reusing a target, reading it after the handler,
and unproved constructor or provider contracts refuse the whole file.

Unannotated parameters in checked functions and their dynamic results
support attribute reads and positional method calls. The receiver supplies
no signature, but arguments (including items in list literals) are checked.
This does not infer pytest fixture types. Explicit `Any` receivers, shadowed
module aliases and project-local replacements for `sys` are unsupported.

Checked function bodies accept `assert predicate()` for calls returning
`bool` and `assert left == right` for `int`, `float`, `str` and dynamic operands,
as well as equality between two dictionaries.
Both operands and the optional message use the ordinary expression checker,
including nested calls and single-positional-argument `str(value)` conversions.
This checks types, not whether the assertion will pass. Except for the stub method below, bare truth tests,
union comparisons, chained comparisons and narrowing assertions are unsupported.

`from __future__ import annotations` is accepted at the start of a module,
after an optional simple docstring and before ordinary imports or statements.
With or without the directive, annotations can name later classes or imported
types, including quoted dotted names like `"models.Item"`. Unknown types still
require a diagnostic or an unsupported result. This does not defer class bases
or model Python's runtime annotation evaluation.

Parameter, return and variable annotations accept flat unions of distinct
unquoted `bool`, `int`, `float`, `str` and an optional final `None`. For example,
`compare_to: float | None = None` accepts integers, floats and `None`.
Every possible source type must fit at least one destination member.

Dependencies and callers can use `tuple[T, ...]` and `tuple[T, ...] | None`
with a simple builtin, nominal class name, `None` or imported `Any` as the
element. Fixed tuples can also mix simple nominal class names with builtin
fields. Each field keeps its defining module across imports.
Fixed tuples also admit one level of fixed or repeated tuple fields and covariant
`type[T]` fields for concrete, non-generic classes. A leading `type[Self]`
in a stub instance method's tuple result follows the receiver. A named
class remains fixed. A receiver-only `__reduce__` must return a pair of
a class object and an argument tuple. In `tuple[type[Self], tuple[Any, ...]]`,
only the inner elements are dynamic; the outer pair keeps its length and
receiver-specific class. Callers can index the pair and
invoke the imported class using its inherited constructor. The checker
does not simulate pickling or assume the argument tuple fits that constructor.
A repeated tuple accepts any compatible fixed tuple (including
`tuple[()]` and singletons). It cannot promise a fixed length in reverse,
except for mypy's gradual `tuple[Any, ...]`. Integer reads and iteration
use the element type, and `len` returns `int`. Slices of repeated tuples, starred shapes,
repeated tuples of tuples and variable-length tuple bases are unsupported.

Fixed tuple addition, repetition by a literal integer on either side and
slices with literal or omitted bounds preserve field order. For example,
if `pair = (1, "x")`, then `(pair * 2)[::-2]` has type `tuple[str, str]`.
Negative indices count from the end. An out-of-range read reports an error;
a slice clips its bounds. Dynamic counts and slice bounds, expansions over
256 fields and inline reveals requiring per-field literal values are unsupported.

In CLI mode, a non-variadic function parameter in Python source can use
bare `tuple`. It means `tuple[Any, ...]`: elements are dynamic, but
non-tuples still fail argument checks. The implicit element type does not
bring `Any` into scope for other annotations.

The two-arm built-in union `tuple | list` (either order) means
`tuple[Any, ...] | list[Any]`, not `Any`. It accepts typed lists and
fixed tuples, including contextual literals. Truth tests, `len`, iteration
and integer reads work; elements are dynamic, but a string or integer
is still an invalid argument. Mutating the union is unsupported.
Guards also partition mixed sequences and scalars, preserving type arguments:
testing `list[int] | tuple[str, ...] | str` against `(list, tuple)` leaves
`str` on the negative path. This is not arbitrary union member lookup;
unsupported operations still reject the entire check.
In source and stubs, annotations can also use `typing.List`, `Dict`, `Tuple`,
`Union` and `Optional` through direct or qualified imports, including `as`.
For example, `Dict[str, List[Tuple[int, str]]]` and
`Optional[Union[str, int]]` use the same checks as their modern forms.
This does not add arbitrary nesting: `List[Optional[int]]`, like
`list[int | None]`, remains unsupported. Shadowed typing bindings, quoted
union members, union type comments and runtime bitwise OR remain unsupported.

Straight-line module assignments can define closed scalar aliases with
directly imported `Union` or `Optional` (including renames), `type(None)`,
or a previous alias. For example, `Code = Union[int, str]` and
`Result = Optional[Code]` let `value: Result` use `int | str | None`.
These aliases take no type arguments. A subscript in a module variable
annotation reports the arity error and checks the initializer against the
expansion. A standalone application of a union or None alias also reports
that only generic classes support type application. Unresolved or recursive
aliases, generic alias declarations, signature uses and runtime alias
values are outside this subset.

At module scope, an indented import-only suite under `if typing.TYPE_CHECKING:`
or `if TYPE_CHECKING:` uses normal project import resolution. The guard must
come from a preceding `import typing` or `from typing import TYPE_CHECKING`
(both accept aliases), or a single module-level `TYPE_CHECKING = False`
in Python source. The latter still checks the imports despite the runtime
value. Other reads of this local sentinel are unsupported because mypy
may narrow it to a literal. Shadowed guards, compound conditions, nested suites
and `else` branches are unsupported. This is static checking, not a check
that guarded names exist at runtime.

Direct imports of `IO`, `Any` and `Final` from `typing` also work inside these
guards. `Any` is dynamic. `IO[str]` and `IO[bytes]` are distinct across calls,
assignments and returns. Directly imported `TextIO` and `BinaryIO` (including
aliases) are subtypes of those respective specializations, not synonyms.
Stub imports such as `from typing import IO as IO` explicitly re-export the
stream type. Iteration yields `str` or `bytes` respectively. A named stream's `write` accepts one positional
argument, checks concrete scalar types and returns `int`. Other stream methods,
unknown buffer types and dynamic write arguments are unsupported.

`typing.AbstractSet[T]` accepts one builtin element type (`bool`, `int`,
`float`, `str`, `bytes` or `object`). Aliased imports and explicit stub
re-exports retain the same covariant type. Calls, returns, iteration and
`len` are checked; set literals, set operators and methods are unsupported.

`typing.FrozenSet[T]` and `typing.Set[T]` retain their builtin identities
through qualified imports, aliases and explicit re-exports. For builtin
scalar elements, `frozenset` is covariant and `set` is invariant; both
satisfy covariant `AbstractSet` views. Iteration and `len` preserve this
distinction, and only mutable sets accept a positional `add`. Both concrete
sets support `issubset`, `issuperset` and `isdisjoint` with a single positional
iterable, regardless of its element type. These methods return `bool`.
For `frozenset[T]`, `in` and `not in` return `bool` when the probe has
exactly type `T`. Other probes are unsupported rather than diagnosed:
mypy can narrow the probe inside a membership branch. Frozen
construction takes a modeled scalar iterable (including strings, bytes,
homogeneous tuples, list literals, mapping keys, set views, deques, ranges
and generators), or no arguments with an element context. A single generator
clause checks its source before binding its target. Integer and boolean
arguments are supported for `chr` and one- to three-argument `range`.
Concrete set operators preserve the left container kind: `-` and `&` retain
its item type, while `|` and `^` require matching item types. Heterogeneous
unions, filtered or nested clauses, set literals and other mutation methods
remain unsupported.

Verified `typing.Type[C]` and `type[C]` share a covariant class-object
type for concrete non-generic classes. Calls, annotated assignments and
returns distinguish subclasses from instances and unrelated classes.
For a parameter such as `value: str | type[Marker] = Marker`, the default
can be a bare, earlier concrete class or a modeled builtin class. It is
checked against the declared type without narrowing the parameter. Postponed
annotations do not make later classes available as default values.
A parameter typed as an imported class object can call its inherited
constructor. Rebinding to a bare class can narrow to a constructor
callable, so that form remains unsupported.

`typing.Text` is an alias of `str`, not `bytes` or a separate class.
Explicit stub re-exports retain the verified alias, including in caller
annotations and the supported `str` constructor forms. A same-named
user class remains nominal.

`typing.ForwardRef` is a nominal value type through direct and qualified
imports, aliases and explicit stub re-exports. Its constructor checks one
`str` argument (positional or `arg=`) without parsing or evaluating the
contents. A quoted annotation like `"Widget"` still denotes the named type,
not a reference object. Constructor options, introspection and evaluation
methods are unsupported.

`typing.Deque[T]` retains its invariant `collections.deque[T]` identity
through aliases, qualified imports and explicit stub re-exports. It is not
a `list[T]`. Calls, assignments, returns, iteration and `len` support one
builtin scalar element type (including `object`); construction, indexing,
methods and replacement `collections` interfaces are unsupported.

A stub can explicitly re-export supported typing names, for example
`from typing import Any as Any, Mapping as Mapping`. An unaliased stub
import is private. Same-name imports through another stub keep their
typing identity: `Any` stays dynamic and `Mapping` keeps its argument checks.
Renaming `Any`, conflicting bindings and unsupported typing forms are declined.

Use `Final[T]` on initialized names and constructor fields. A constructor
field can also use bare `Final` when copying a typed parameter. The checker
validates initializers and reports reassignment, including writes to imported
final names. It does not infer literal types for bare final variables or
support aliases of `Final`, `Any` or renamed generic `IO`.

For generic functions, declare an unconstrained module-level
`T = TypeVar("T")` after importing `TypeVar` from `typing`. A bare variable
in a parameter annotation binds it for that function's body and return type.
Each call infers fresh types, including through imports and stubs. Repeated
parameters use a common supertype (for example, `int` and `str` give `object`);
distinct variables infer independently. For two positional arguments whose
classes each combine two local single-inheritance chains (all with inline
`pass` bodies), incomparable shared bases are ranked by MRO length. Ties
use the earlier base of the first argument. Ambiguous keyword calls and
more complex multiple inheritance remain unsupported.
A return-only variable or an unbound
bare variable annotation gets a diagnostic, not an inferred argument.
A value constraint such as `TypeVar("T", int, str)` promotes a matching
subtype to the declared choice. This path accepts two to eight unrelated
nominal choices, with stub declarations, no-op bodies or direct parameter
returns. Nested annotations such as `list[T]` and joins requiring
structural protocols are outside this subset.

An invariant function TypeVar may instead have a nominal upper bound,
`type[Base]` or `Callable[..., Any]`. The bound resolves in its defining
module (including forward classes in stubs), not the caller. Unlike a
constraint it checks the inferred type without promoting subclasses.
Simple function and class projections preserve their signatures. This
does not cover bounded generic classes, cyclic bound declarations,
arbitrary callable objects, or the complete abc and enum modules.

In fixture mode the generic-function path also checks supplied `typing`,
`builtins` and `_typeshed` declarations together. It verifies the generic
bases, variance, parameter forwarding, identity functions and member
signatures before inferring calls, including through imports. A marker
alone is insufficient. This contract does not enable container operations
or arithmetic. CLI mode still rejects replacement interfaces.

When no module is supplied, the CLI supports `from types import MappingProxyType`
with two covariant scalar arguments. A proxy wraps one typed mapping or
nonempty inferred dict. It supports membership, indexing, key iteration
and length, but not indexed writes or dict assignment. Empty literals,
custom mapping protocols and proxy-specific methods remain unsupported.

`typing.ChainMap[K, V]` uses two invariant scalar types from the same
subset as `AbstractSet`. A chain is not a dict. A read-only `Mapping`
view can widen its values but not its keys. Construction accepts one or
more dict or chain layers with identical concrete types. Indexing, indexed
writes, key iteration and `len` are checked. Empty construction, mixed
layer types and chain-specific methods are unsupported.

`Counter[K]`, `DefaultDict[K, V]` and `OrderedDict[K, V]` from `typing`
are distinct dict subclasses with invariant scalar arguments. Counts are
always `int`. They support the same indexed operations, iteration and
length checks as chains. A counter can count text, bytes, a typed list or
a mapping with integer counts. Ordered dicts require a concrete mapping;
default dicts also require a matching builtin scalar factory. Empty
construction, custom subclasses, specialized methods and arithmetic are
outside this subset.

A direct `from collections import OrderedDict` additionally requires a
unique CLI dependency stub. The entire supported contract is a
`from typing import TypeVar` import, two distinct private invariant
type variables and an empty `class OrderedDict(dict[_K, _V]): ...`.
Only this verified direct binding supports empty, single-level concrete
subclasses for indexed reads, writes and calls. They retain their nominal
identity while projecting to the parent, `dict` and read-only `Mapping`.
A supplied collections module must also pass this check for the typing
alias. This does not verify full typeshed collections, `_Alias()` or
`typing_extensions.OrderedDict`.

The built-in constraint on `typing.AnyStr` is supported separately. Fixed
function parameters share one solution per call: text or bytes. Mixed
text and bytes produce a type-variable error; a dynamic argument propagates
`Any`. Imports, aliases and explicit stub re-exports retain the constraint.
Source functions must return a single atom and declare the same variable
as their result. Plain unescaped ASCII byte literals work as direct
`AnyStr` arguments. Nested uses and variadic signatures are unsupported.

For generic classes, `class Box(Generic[T])` binds up to eight distinct
module-level TypeVars. Arguments are concrete nominal types, including
primitives. Use `Box[int](1)`, or let a direct constructor infer from its
parameters or a matching annotation. A single parameterized base can fix,
forward or reorder arguments; `class Flip(Pair[Y, X], Generic[X, Y])`
specifies the order explicitly. The checker substitutes bare class parameters
in constructors, fields and ordinary instance methods, including inherited
members and override checks, across Python and stub dependencies.

Parameters are invariant by default. `covariant=True` permits widening and
`contravariant=True` permits narrowing. The checker diagnoses conflicting
base variance, covariant inputs (except constructors) and contravariant
returns. Mutable fields containing a variant parameter, unbound or duplicate
parameters, nested applications, raw generic annotations and unresolved
constructor arguments are unsupported rather than erased to `Any`.
A local class can also introduce parameters after a plain local base
(`class Child(Base, Generic[T])`). For ordinary local method overrides,
the checker compares required positional and keyword-only arguments
contravariantly and returns covariantly after projecting the base signature.
Moving a required positional argument behind `*` produces a signature error.
Incompatible generic overrides with defaults, variadics, implicit annotations
or method-specific type variables and multiple inheritance involving a
generic base remain unsupported.

Do not rely on the marker as a proof of equivalence outside the measured cases.
The parser is not a syntax validator. It assumes ordinary ASCII names, spaces,
one statement per logical line, simple literals, and no unusual binding or shadowing.
It does not model general flow-sensitive narrowing, all redefinitions, the full
typing runtime or typeshed. There is no support for most methods, plugins, caches or arbitrary Python.

### Import roots

When no module is supplied, CLI datetime imports support
`date`, `datetime`, `time`, `timezone` and `tzinfo` as nominal types, including aliases,
re-exports and `isinstance` guards. A `datetime` is a `date`, not a `time`.
Calendar and clock components are read-only integers; the clock's `tzinfo`
is `datetime.tzinfo | None`. The `time` constructor accepts integer clock
components, an optional `tzinfo` (including `timezone.utc`) and keyword-only
`fold`. Unproven index protocols, other constructors, subclasses and methods
are outside this partial interface. A supplied module takes precedence,
even if its declarations cannot be checked.

The checker follows top-level imports using each explicit file’s directory
in command-line order, walking up through regular packages with `__init__.py` or
`__init__.pyi`. It finishes dependency components before their importers. Package
initializers precede modules, and a local stub takes precedence over the
corresponding implementation. For example, `from .helpers import send as emit`
and `import pkg.helpers` make signatures available for calls like `emit(1)`
and `pkg.helpers.send(1)`. It never runs imported Python.

Mutually importing `.pyi` files can refer to each other's classes in
annotations, including quoted names, explicit `TypeAlias` chains and
direct module aliases. Within a component, the checker indexes declarations,
resolves individual inheritance orders and aliases until no names or orders
are added, then checks every active declaration again with complete signatures.
An import cycle need not imply an inheritance cycle. Unresolved names,
recursive aliases, cyclic bases, source cycles and diagnostics inside cyclic
stubs decline the entire invocation. Only direct members are expanded across
a cyclic module binding. Import depth and pending stub groups are bounded at 64.

With `--dependency-root`, a separate native header pass follows supplied
stub imports (including regular package parents) and supplied builtins
before binding the caller's imports. It selects module-level Python 3.12 and
explicit platform guards, collects declarations, and propagates explicit imports,
simple aliases and star names to a fixed point across the reachable graph.
It rejects competing dependency roots, ambiguous identities and ungrounded
forwarding cycles. External references still need the ordinary resolver.
The index is per invocation, not a persistent cache.

Header identities are **not** checked exports. For instance, the header
pass can follow a platform guard that semantic checking still declines.
Supplied stubs can consume a star from a peer with a nonempty static
`__all__` of local classes and no star imports of its own. The normal
passes must check the whole component and agree with indexed nominal and
function identities before any component member is published.

On refusal, `--explain-interface module:member` adds a header lookup to
the explanation on stderr. It never makes the input supported. To repeat
the generated cycles and the unchanged [Tomli-W writer](https://github.com/hukkin/tomli-w/tree/a8f80172ba16fe694e37f6e07e6352ecee384c58)
comparison with the pinned mypy wheel after harness setup:

```sh
VERIFY_MYPY=1 TOMLI_W_ROOT=/path/to/tomli-w harness/.venv/bin/python harness/test_interface_graph.py
```

With `--platform linux`, the writer reaches 63 supplied headers, not mypy's semantic graph.
`_decimal:Decimal` resolves to `decimal:Decimal`, `decimal:MAX_PREC` to
`_decimal:MAX_PREC`, and `collections.abc:Mapping` through a star to
`typing:Mapping`. The queries `typing_extensions:_Alias` and
`typing_extensions:_SpecialForm` report hidden **local** contracts, not a
validated module. The selected `typing_extensions:cast` re-export resolves
to `typing:cast`. Shared-root validation rejects the unchanged writer roots:
on Linux and win32 the record pass handles `_flags` and `_thread_info`.
On win32 it also validates `_WinVersion` (five tuple slots and five
attribute-only getters). Both targets check the callback record locally,
then pass the private union alias, inline string Literals and early exception
annotations, the immutable set, forward namespace, numeric defaults,
exception hook and variadic function alias. The local walk also checks
the data Protocol, its callback and hook, the repeated tuple parameter
and direct callback alias parameters. A private class with only a nonempty
literal tuple of distinct private slot names (or `__weakref__`, `__doc__`)
can be checked without TypeVar or Any. This declaration alone provides no
class, slot access or inheritance contract. Both targets pass the local
identity declaration and bare decorator, then stop at
`typing.pyi:543:1` (`_SendT_contra` with a None default), before grounding the shared component.
Neither root validates. Recording dependencies at rows 8 and 10 does not
prove `ReadableBuffer`, the real `re` provider or any annotation uses.
Reduced same-name class re-exports require a stable origin and checked
forwarding through to a validated provider or a leaf containing only
empty class declarations. They grant no client operations.
The class getter permits no module
hook, dynamic client attribute access or constructor.
A selected provider may have unused imports without acquiring annotation
symbols. Renamed members remain opaque even when the canonical origin is
otherwise usable. The complete module or immediate forwarding chain must
still validate and ground. Reduced `_typeshed` roots check identity,
indexing and view Protocols with explicit TypeVar variance, method slots
and proved Iterator imports. Both indexing and declaration validation parse
compound target guards with the same precedence, proving even operands
that would short-circuit. Reduced checks do not establish full `os` support.

The exact empty class declaration in supplied `typing` can establish the
`Any` marker, not a runtime class or a marker from any other module.
A local `def final(f: _T) -> _T: ...` requires the same invariant private
TypeVar on both sides, even when declared later. A bare `@final` can mark
an empty private class without granting client access. Other class bodies
still need independent validation. The Python 3.12 `TypeVar` class requires
six property getters, the exact variadic constructor with keyword defaults,
both union operators and the substitution method. Version selection uses
the supplied sys and builtin contracts; the factory also needs unshadowed
builtins and checked Any, Self, Callable and _SpecialForm providers. This
does not grant client construction or enable the 3.13 default argument.
With that provider checked, the selected `@final TypeVarTuple` declaration
requires the name property, 3.12 constructor, iterator and both substitution
methods, including the canonical `Never` form. This validates only the
declaration, not client calls, iteration or variadic type substitution.
The selected `ParamSpecArgs`, `ParamSpecKwargs` and `ParamSpec` classes
must validate together. Their reciprocal annotations require three local
final class declarations, not imported names or an alias cycle. Both
projection classes require the exact `__hash__: ClassVar[None]` field
with its assignment-only ignore. The family depends on independently
grounded typing and builtin providers and grants no new client operations.
The same guarded member check validates `NewType` with two instance
attributes, both union operators, its initializer and a static identity
call using one canonical invariant TypeVar. The static method requires
an independent builtin provider. Private metatype bounds, `AnyStr` and
zero-argument container alias products establish bindings only. The
alias factory must be a checked local type-only class with just the
indexing contract. A direct private ParamSpec import may supply a proved
forwarding declaration, but still needs its own grounded provider.
These checks do not enable client calls, subscripting or nominal subtyping.
A supplied `Generic: type[...]` needs a canonical private type-only class
with a single selected classmethod for TypeVar/ParamSpec indexing. Its
annotation is checked separately from its base dependencies because tuple
itself inherits Generic. The builtin classmethod must be independently
defined. The ABCMeta-derived protocol metaclass and the metatype identity
signature of `runtime_checkable` are declaration-only. The supplied Supports
family, Sized, Hashable, Iterable, Iterator and Reversible need their checked
abstract methods, including the two positional forms of SupportsRound.
The Iterable result is a separate obligation from Iterator's base. No
runtime checks, structural matching or new client forms are enabled.
Selected static `__all__` lists require grounded list and string classes
and a checked binding for every distinct entry. List extension also
requires the checked list addition method; in-place overrides are refused.
Unused private TypeVars can have scalar defaults from unshadowed builtin
classes with a direct typing factory. Bounds or one of two constraints
must match the default exactly. These variables cannot supply Protocol,
method or class slots and cannot be listed as exports.

Reduced providers check up to 32 distinct inline string choices. A cycle
requires core warmup; a provisional relative child cannot establish it.
Class-object arguments require unshadowed, unconditional class declarations.
An assignment can alias an earlier checked function or a package's own
checked child. The alias depends on the source and its signature or module
dependencies. The intact walk passes 438/440 and 513/515 locally, not
the child module's full validation. None of this grants client access
to these declarations. Reduced callback stubs are not a call oracle:
a bad integer argument accepted there is rejected with real typeshed.

Reduced providers check private union aliases of up to eight distinct
scalar, None or earlier private union operands. The marker, operands
and UnionType must all be grounded. An explicit None parameter default
is checked against the alias's nullability, not a nested element's.
Unsigned decimal defaults (up to 640 characters) require a compatible outer
scalar or private union arm. Integers can widen to float or complex; decimal
fractions can widen to complex. Neither can default a bool parameter.
Selected signatures can end in annotated `*args`, `**kwargs`, or both,
including after positional-only parameters. Packs share the ordinary
name and annotation checks; defaults on packs and intervening keyword-only
parameters are unsupported. This checks declarations, not calls.
Private result variables require a direct unconditional TypeVar factory;
a positional callback signature can return the same variable as its
`Callable[..., T]` parameter. This does not expose a callable to clients.
The preceding cyclic `LiteralString` import passes the bootstrap check,
and the same import's `deprecated` class passes a local shape check,
not full provider validation. Neither Python 3.12 target selects the
3.13 decorator uses. The private
`_TypedDict` declaration at 233:25 now passes a local contract; the later
reported symptom is the `Concatenate` import at 295:21. Neither
location implies the earlier imports passed validation.
The interface query reports both failures and labels local special-form
provider evidence without making it available to the declaration pass;
mypy accepts the writer and `dumps({"a": 1}, indent=4)` through both
`tomli_w` and `tomli_w._writer`, but reports
`arg-type` for `indent="bad"`. Native checking refuses all of these on
both targets. No writer or project parity is claimed.

Reduced shared roots can prove one literal-message decorator class from
`typing_extensions` with a generic identity call. Its imports, type variable,
constructor, fields, warning hierarchy and remaining provider declarations
must all validate. Only single literal applications on independently checked
plain functions are accepted; this grants no client operations.

Stub signatures now accept nullable dictionary and Mapping annotations.
The declaration pass keeps an imported value type unresolved until linking.
In reduced shared roots a hidden import of the checked `_typeshed.AnnotationForm`
alias resolves to `Any`; its spelling alone proves nothing. No annotation
is evaluated. The isolated wheel signature and renamed caller probes run with
`VERIFY_MYPY=1 harness/.venv/bin/python harness/test_shared_roots.py -k nullable_mapping_signature`.
Passing the intact declaration locally is not proof of the whole provider.

In a **reduced** shared library the public `TypedDict` factory can use
the checked fallback in `typing`, or an explicit re-export from a closed
`typing_extensions` stub. The latter checks the Mapping specialization,
metaclass, key metadata, methods and ordered overloads, and the identities
of the typing forms and view providers. It does not export the private
class as a factory. The wheel-body probe uses the intact class in reduced
surroundings, not the complete library. Run it with
`VERIFY_MYPY=1 harness/.venv/bin/python harness/test_shared_roots.py -k mapping_fallback`.

Before using a supplied sys version guard, the shared-root pass checks
unconditional builtin declarations. It follows imports to local declarations
(including explicit exports through a star) without letting a selected
branch establish its own prerequisites. The reduced generic tuple and
typeshed's covariant sequence tuple have different comparison contracts.
For the latter, the check also covers scalar comparisons, property
construction, and the supporting type variable and decorator signatures.
This is a prerequisite, not a validated builtins module. The ordinary
selected-declaration and import checks still gate publication. With
`VERIFY_MYPY=1`, the interface graph tests distinguish this check from
the subsequent sys refusal on the intact wheel and on mutated copies.

For supplied shared roots, the checker validates the same callable-bounded
type variable on both sides of `overload`, `no_type_check` and `override`.
Only `override` takes a positional-only parameter. Direct and explicitly
forwarded typing imports keep their identities. Overloads still require
checked groups; `@override` requires an inherited compatible instance
method and checks its body normally. Applying `@no_type_check` is
unsupported, not permission to ignore the body or weaken the signature.
A verified `no_type_check_decorator` signature can forward an ordinary
function in a direct call. Decorator application remains unsupported.

In the reduced shared library, `cast` needs an identity overload decorator
with a callable bound, an invariant type variable and three ordered
overloads (type, str, object). A marker assignment alone is insufficient.
Only a checked component can supply the operation to Python callers,
directly or through aliases and re-exports. Two positional arguments are
supported: a simple type name (also quoted or qualified) and an expression
checked independently of the requested result. Ordinary functions named
`cast` retain their own signatures. This does not enable arbitrary type
expressions or keyword casts.

The checker validates identity decorators, type variables and private
class bodies before projecting signatures into callers. The subset covers
zero-argument construction and positional methods with scalar, Any or
own-class annotations. A final slotted class on a weak-reference-only
base must prove its subscription and both union methods, including any
active version guard. Slot names do not authorize reads. In the reduced
library, explicit `__getitem__` returns object for this contract. As in
mypy 1.20.2, bracket syntax preserves the verified `typing._SpecialForm`
identity, not that of a structurally identical user class.

Only the closed shared-root subset can publish these classes. The private
import keeps its defining identity through renames and follows normal stub
visibility rules. In an ordinary proxy, calling the class yields an instance,
not a type alias. A library alias still needs a separately verified target;
the assignment alone cannot establish one. Run
`VERIFY_MYPY=1 harness/.venv/bin/python harness/test_shared_roots.py`
for reduced examples and mutation checks.

Run `VERIFY_MYPY=1 harness/.venv/bin/python harness/test_stub_cycles.py`
for cold mypy 1.20.2 comparisons after harness setup. Offline tests also
enumerate all 64 loop-free directed graphs on three modules and 27 single-base
assignments in a complete import graph, not arbitrary Python programs.

For the resulting component graph, diagnostics follow mypy 1.20.2’s
cold, single-process order: leaves first, then each layer whose dependencies
are complete. Ties use reverse breadth-first discovery (explicit files first,
then imports in source order). Two callers of the same dependency therefore
print last caller first if they are in the same layer. Each file retains its
own diagnostic order and attached notes. This does not model extra dependencies
from mypy’s full stub graph, incremental caches or parallel workers.

For a src layout, pass repeatable directories **before** the input files:

```sh
./check --cli --source-root src --dependency-root path/to/stubs tests/client.py
```

Inferred file roots come first, then source roots, then dependency roots,
in order within each group. After source lookup, a complete installed
`name-stubs/__init__.pyi` in any dependency root takes precedence over
runtime implementations. Relative imports keep the logical package name;
children must resolve inside that stub tree. Partial packages (`partial` in
`py.typed`), missing initializers, competing stub providers and unresolved
stub dependencies are unsupported, not merged with runtime code. Otherwise
the first regular top-level package wins; split packages are unsupported.
These flags don't enumerate files or change fixture mode. Every imported source goes through normal body checking. External
directories accept supported `.pyi` interfaces or regular packages with a
top-level `py.typed` marker for `.py` files. An unmarked implementation
stops the check (unsupported, not mypy's `import-untyped` diagnostic).

Ordinary external stubs use the **same parser and checks** as local stubs, including
simple functions, classes and module-level flat container annotations without
initializers. There is no partial extraction from complex stubs. For example,
with a dependency root pointing at mypy 1.20.2's `mypy/typeshed/stdlib`,
`ensurepip.version` and `this.d` work. Complete `datetime`, `decimal`,
`collections` and `types` interfaces pass their `from typing import` lines but
still stop at later declarations. None is supported as a whole.

One dependency tree may supply a **closed mapping interface**. Typing
and builtins seed the import closure, together with any supplied sys and
collections facades. The modeled contracts still require abc and _typeshed.
Additional peers can explicitly forward proved symbols under the same name;
hidden, renamed, star or ungrounded forwards are unsupported in these roots.
The header graph selects module-level guard arms. The declaration pass
checks those rows with their original suites and positions, validates the
guards against supplied sys declarations, and checks every import against
the completed provider contracts before publishing any capabilities.
A missing facade provides no operations. This is not an alternative
custom-typeshed bootstrap for mypy, which requires sys and collections.abc.

Inline filters never establish a declaration or resolve an import. The closed
contract permits inert filters on verified sys target facts and forwarding imports;
the covariant `Mapping.get` overload requires `misc` on the default parameter's
name line. These filters accept at most four codes (`assignment`, `override`,
`misc`, `overload-cannot-match`) and 64 bytes including normalized comma
delimiters. Ordinary checked overloads also recognize `misc` as the parent of
`overload-cannot-match` and `overload-overlap` on the diagnostic line.

Shared roots are bounded to 128 modules, 4 MiB total, 256 KiB per module,
4,096 imports and 4,096 logical lines per module. Unsupported or unused
invalid declarations, ambiguous providers and split trees refuse the whole
component. The separate fixture contract limits are unchanged. With the intact
mypy wheel, Ploody still refuses clients of the shared providers, decimal and
datetime; the ordinary ensurepip.version and this.d clients still work.

`VERIFY_MYPY=1 python harness/test_shared_roots.py` with mypy 1.20.2 checks
both consumers of a separate stub cycle against the same reduced library
with Python 3.12, including argument and assignment errors. Without the
variable the tests run offline, including atomic refusal and restoration.

Explicit dependency failures still precede unsupported implicit bindings.
When no pathlib provider is found, the CLI supports `from pathlib import Path`
and `import pathlib` (including aliases). It checks positional str and Path
segments, `.parent`, path joins with `/`, and `.read_bytes()` optionally
followed by `.decode()` without arguments. Unshadowed `__file__` reads have
type str. No filesystem operation is executed. Other Path members, arbitrary
PathLike inputs and unsupported argument forms return unsupported.

When no module is found, CLI `from decimal import Decimal` uses a limited
nominal interface, including aliases and function-local imports. It supports
construction with no arguments or one scalar value (str, int, bool, float
or Decimal), truth testing and the zero-argument boolean predicates.
Context and tuple construction, arithmetic, subclassing and unmodeled
methods remain unsupported. A supplied module takes precedence even when
it fails validation. This does not load the complete decimal stub.

With the above stdlib root, repeated-tuple support alone gets past
`digits` to `decimal.pyi:54:28`. Parsing the exponent's `Literal` union
reached `decimal.pyi:60:40` (the second base of `DivisionByZero`). With stub
base lists it reached `decimal.pyi:73:46` in `Decimal.__new__`. Deferring default
checks reached `Decimal.__bool__` at 80:17. Stub truth tests now move the
parse stop to `Decimal.__abs__` at 86:16. Unary methods advance it to
`decimal.pyi:87:16` in `Decimal.__add__`. Binary addition advances it to
`88:19` in `Decimal.__divmod__`. Division and remainder methods with fixed
tuple results reached `Decimal.__pow__` at `99:16`. Power methods reached
`Decimal.__rsub__` at `105:17`. Subtraction reached `Decimal.__float__`
at `110:18`. Receiver-only conversions reached `Decimal.__complex__`
at `118:20`. Complex conversion reached the first `Decimal.__round__`
overload at `120:18`. Rounding reached `Decimal.__reduce__` at `172:19`.
Class-object tuple returns reached `Decimal.__copy__` at `173:17`.
Copy protocols reached `Decimal.__format__` at `175:19`. Formatting reached
the `Context.traps` declaration at `190:26`. Class-object dictionary keys
reached the `flags` union in `Context.__init__` at `200:38`. Membership
unions reached the variadic tuple in `Context.__reduce__` at `203:58`.
Nested variadic fields reached the `Context.__hash__` declaration at `209:13`.
Disabled hash declarations let the declaration pass finish; import parsing
then reached the parenthesized `from _decimal import` at `3:22`.
Grouped imports now parse. The supplied `typing_extensions.pyi` follows
normal dependency checking and reaches the same unsupported import as
the datetime probe below, before checking `_decimal` exports or signatures.

For an intrinsic stub import from `typing_extensions`, a supplied replacement
must be a single dependency stub. A forwarding stub uses explicit, same-name
re-exports from unshadowed `typing` (for example,
`from typing import Self as Self, TypeAlias as TypeAlias`). The checker
verifies every export and requires the requested binding to match its
intrinsic identity. Local shadows, conflicting roots, suppressed or extra
declarations, and hand-written decorator signatures are not proof. This
does not validate the full typeshed implementation.

A single unshadowed `import sys` may select those re-exports with top-level
`if`/`elif`/`else` comparisons of `sys.version_info` to a numeric pair.
The checker targets Python 3.12. Only selected imports bind names, but
every arm must have valid forwarding syntax. An unavailable or private
requested export, an unresolved guard or an unrelated declaration makes
the whole interface unsupported.

A separate closed contract covers the Python 3.12 `deprecated` class.
It checks the selected `LiteralString` import, three fields, constructor
parameter kinds and defaults, and the positional-only identity call over
one unbounded private `TypeVar`. Only the inactive `warnings.deprecated`
re-export can accompany that class in the other arm. The datetime test
uses a slice of the pinned declarations, not the entire module.

The tuple/Sequence arm of `_DecimalNew` remains unsupported.
This does not validate `DecimalTuple` or the earlier exception hierarchy.
Parsing the earlier exit signature does not validate it: the narrower
nullable traceback slot is still unsupported at signature checking.

Source and stub annotations accept `typing.Literal`, including direct and
aliased imports, with strings, signed decimal integers, booleans and
`None`. Multiple values form a union, and can appear alongside scalar
types as in `int | Literal["n", "N", "F"]`. Assignments, returns and
arguments check the allowed values across imports. For example, `True`
does not satisfy `Literal[1]`, and an ordinary `str` variable does not
satisfy `Literal["n"]` even if initialized to `"n"`. Bytes, enum members,
computed parameters and nested `Literal` forms are unsupported.

Source and stub functions and ordinary instance methods can use consecutive
`@typing.overload` signatures (including direct imports and aliases) with
`...` or `pass` bodies. A source implementation is checked separately:
its signature, if annotated, must cover the variants and its body is checked against its
own annotations. An implementation returning `Any` may fall through, but its
parameters must still cover every variant. A lone source function variant
without an implementation gets the single-overload diagnostic; the CLI also
checks whether its trivial body needs a return. Fixture mode can verify a
self-contained scalar builtins provider without `_typeshed` for nominal
overloads; this does not authorize list operations.
The implementation never serves as a fallback for calls. Only the ordered
variants participate in positional and keyword binding, including defaults,
scalar literals and nominal types across imports. An `Any` argument causes
ambiguity only when matches differ in the corresponding parameter type and
in their results. Union order alone doesn't cause ambiguity. A concrete
non-union result for the whole argument takes priority over splitting one
union across variants. Multiple union arguments, container parameters, nontrivial
variant bodies, overload overrides and uncertain overlaps are unsupported.
Run `VERIFY_MYPY=1 harness/.venv/bin/python harness/test_overloads.py`
after building and setting up the pinned harness.

In source classes, a directly imported `ClassVar[T]` (including aliases)
can annotate a field inline or in a type comment. Initializers can be
literals or zero-argument calls to earlier, unshadowed local classes.
Simple module-level writes through a local class check the declared
concrete field type and narrow subsequent module-level reads on that
class only. Writes through instances, including zero-argument
constructor or function results, are errors. Bare ClassVar inference,
field overrides and union-typed class writes remain unsupported.

In stubs, direct imports of `ClassVar` (including aliases) support class-body
annotations like `limit: ClassVar[int]`. Reads through the class or an
instance preserve the declared type across inheritance and re-exports.
Assigning via an instance is an error; class writes are unsupported.
The checker also recognizes imports of `NamedTuple` and `SupportsIndex`
but does not implement their uses. Stub `NoReturn` results are supported
only for subtraction and division overloads. These bindings are not substitutes for
`Any`. Unknown typing names, replacement typing modules for these imports,
and unsupported declarations anywhere in an active stub stop the check.

In stubs, `from typing import final` enables `@final` on classes. Subclassing
one is an error even through a re-export. A builtin `@property` getter of
the form `def size(self) -> int: ...` supplies a read-only instance member.
The checker tracks both by declaring class, not the caller's local spelling.
In Python source classes, a bare builtin `@property` with one unannotated
receiver and an explicit return type checks the getter body as well as
instance reads and writes. Only the read-only attribute travels through
imports, not a callable method. Class access, overrides, setters, deleters,
and stacked or called decorators are unsupported.

Source and stub getters can also expose function and descriptor metadata such as
`__closure__`, `__name__` and `__self__`. This is a closed set: protocol
hooks, inherited `object` fields and unknown double-underscore names are
unsupported. The isolated `MethodType.__self__` test copies one getter,
not the whole class. In mypy 1.20.2's unmodified `types.pyi`, the checker
now parses the covariant `_KT_co` and `_VT_co` declarations (previously
blocked at 68:28), then stops at `FunctionType.__code__` (76:13).
The CLI explanation prioritizes the earlier shared `sys` record failure.
This is still an unsupported dependency, not a successful check of
`types`. The nullable getter is tested separately.

Stub classes can derive from multiple named nominal classes. After imports
resolve, the checker merges parent orders and the direct base list using
Python's C3 rule. The same order governs subtyping, inherited constructors,
fields, methods and abstract obligations, including across re-exports.
The first method must be compatible with every later declaration. Duplicate
identities, inconsistent orders, disjoint or final base conflicts, competing
fields and mixed allocator/initializer chains stop the whole check without
publishing partial diagnostics. This does not implement metaclasses,
parameterized bases or imported TypedDict bases.

A direct stub import of `typing_extensions.disjoint_base` (also under an
alias) marks a class, not its spelling. Ordinary subclasses inherit the
nearest marker across module boundaries and re-exports. Two unrelated
markers rule out a common subclass. The checker uses this when narrowing
imported unions with `isinstance` and diagnoses incompatible two-base
classes with only `pass` in Python callers. Source classes still decline
compatible pairs. Intersections requiring a shared
subclass, wholly unreachable tests, and uses of the invalid class still
decline. This does not infer markers from slots or support the full
`datetime` dependency.

Local single-inheritance classes can declare `__slots__` as a string
or tuple of literal names, including the empty tuple. A slot permits
storage, but only a field definition makes an attribute known. The
checker distinguishes writes to undefined members from writes to known
fields outside a closed layout. An unslotted class or `__dict__` opens
the layout for descendants. This subset covers constructor fields and
direct instance writes, not dynamic layouts, descriptors, multiple
inheritance or imported layouts. Supplied tuple providers must prove the
covariant sequence contract.

A direct stub import of `typing.type_check_only` (including an alias) can
decorate a class alone or together with `@final` in either order. The
marker preserves static class behavior; it makes no runtime guarantee.
Final type-only classes may derive from a fixed `tuple` of two or more
scalar fields. They retain their nominal identity and properties while
matching compatible fixed tuples, not the reverse. The checker supports
`len`, literal indices, and, for homogeneous fields, integer indices and
iteration. It declines slices, variadic bases and constructor arguments.
The isolated `_IsoCalendarDate` test copies only the import and class.

Source classes can mark typed instance methods with `@abc.abstractmethod`
(also direct imports and aliases), with or without `abc.ABC`. Subclasses
inherit missing methods, can implement them with compatible signatures,
and can make a method abstract again. Calls to incomplete classes report
`[abstract]`; a `@final` class with outstanding methods reports `[misc]`.
Explicit metaclasses, abstract constructors and stacked decorators remain
unsupported. A local replacement for the intrinsic CLI provider is refused.

Stubs can declare typed instance methods with an inline ellipsis body,
optionally marked `@abc.abstractmethod` (also direct imports and aliases). A class call reports
`[abstract]` until a concrete override implements each inherited method.
Positional calls on typed variables check the nearest signature, including
nullable class references. The checker declines incompatible overrides,
method/field collisions, shadowed decorators, replacement intrinsic modules,
setter pairs and stacked or called method decorators. This is not
general method support. The tests use isolated getters from `datetime` and
`_bz2` and the `tzinfo` block with stand-ins for its two referenced classes;
the complete `datetime` stub is still unsupported.

A stub can declare a single `def __new__(cls, ...) -> Self: ...` with
typed arguments after the implicit class parameter. Direct imports of
`Self` from `typing` or `typing_extensions` must be unshadowed. Calls
use the constructor signature and return the called class, including
subclasses. A second constructor in the same class, other return types,
and source implementations are unsupported.

In dependency stubs, a direct unshadowed import of
`typing_extensions.deprecated` (also under an alias) accepts one literal
string on a typed, non-dunder instance method or immediately below
`@classmethod`. This preserves the signature under mypy's default flags;
no deprecation warnings are emitted. Other stacks, source decorators of
this kind and optional decorator arguments remain unsupported.

In source and dependency stubs, a bare `@classmethod` can decorate a typed
method with an unannotated class parameter. Stubs require an inline
ellipsis. Source bodies are checked, including constructor arguments in
`cls(...)` and calls to other class methods via `cls`. A source method
returning `Self` from `typing` can directly return either construction
through the class parameter or another such factory's `Self` result via
that parameter. Returning a concrete `Base()` cannot promise `Self` to
subclasses. Rebinding the class parameter, taking it as a value and
tracking `Self` through local aliases are unsupported. Calls
through a class or typed variable bind that parameter implicitly and
check the nearest inherited signature, including defaults and keyword
arguments. A direct `Self` return follows the receiver's static class;
an explicit base return stays the base. Method values, stacked decorators,
and changes of binding kind in executable methods remain unsupported.

For declaration-only classes, direct overrides can mix bare `@classmethod`
and `@staticmethod`. The checker drops the class receiver but keeps every
static parameter. It compares same-name, same-arity required positional
parameters and results over `int`, `str`, `object` and `None`. This subset
requires inline empty bodies, no imports or calls, and intrinsic builtins
or checked minimal decorator and scalar providers. It does not model
descriptor reads, arbitrary supplied decorators or instance-method mixing.

Stub classes can declare an undecorated `def __bool__(self) -> bool: ...`
with one unannotated receiver. The nearest C3 definition governs explicit
calls on typed variables and truth tests. Checked functions can use these
instances in guards, assertions and conditional tests, or convert them
with `bool(x)` and `not x`. Both branches remain possible; the test does
not narrow the receiver. No default object truth, `__len__` fallback,
literal returns or value-producing `and`/`or` are inferred.

Imported stub classes can declare undecorated `__float__` returning `float`,
or `__int__`, `__index__` and `__trunc__` returning `int`, with only the
implicit receiver. Explicit calls use inherited signatures. For linked
nominal instances, single positional `float(x)` and `int(x)` accept the
corresponding method or `__index__`; Python 3.12's `int(x)` also accepts
`__trunc__`. The intrinsic `operator.index(x)` requires `__index__` and
does not replace a supplied module. This does not add general builtin
`int` overloads, a base argument, or support for arbitrary index expressions.

`complex` accepts `bool`, `int` and `float` by numeric promotion, not
runtime inheritance. A receiver-only `__complex__` returning `complex`
supports explicit and inherited calls, but does not promote its class.
`complex()` accepts up to two positional arguments. Either component
can be numeric or implement `__float__` or `__index__`; only the first
may rely solely on `__complex__`, and a string must stand alone.
Simple imaginary literals (e.g. `2j`, `1.5J`), signs and numeric
`+`, `-`, `*`, `/` and `**` with a complex operand yield `complex`.
`abs` yields `float`. Keyword construction, ordering and remainder
on complex numbers remain unsupported.

In CLI mode, when no ordinary module provides `timeit`, the checker models
`timeit.timeit` (including aliases and direct imports) through its first four
optional arguments. Statements and setup accept strings or zero-argument
callbacks; the timer must return a float-compatible value, and the count is
an integer. The result is `float`. Bare `Callable` parameters use the gradual
`Callable[..., Any]` signature. Lambdas, callable instances, `globals`,
unpacking and other module members are outside this subset.

Stub `__copy__` takes only a receiver; `__deepcopy__` also takes a required
positional memo (`Any`, `object`, or `dict[int, Any]`). Direct calls retain
their declared nominal result or bind `Self` to the receiver. In contrast,
the standard `copy.copy` and `copy.deepcopy` preserve the input type even
without a hook. The optional public memo accepts `dict[int, Any]` or `None`.
A supplied copy module takes precedence. Private arguments, unpacking
and uncertain memo unions are outside this subset.

Stub `__round__` accepts a receiver and at most one positional integer
precision, optionally defaulted or nullable in a single signature.
Two overloads may distinguish no precision from one required integer.
Inherited `Self` follows the receiver; a named result stays fixed.
Unshadowed `round` selects the no-precision shape for omitted or `None`
digits. Otherwise it accepts an integer or an instance with `__index__`,
unlike a direct method call. The intrinsic `math.floor`, `math.ceil`
and `math.trunc` use the corresponding inherited receiver-only method.
Only floor and ceil fall back to `__float__` or `__index__`. A supplied
math module takes precedence. Unsupported precision unions, overlapping
method shapes and failed trunc inference decline the whole check.

Source classes can define plain `__pos__` and `__neg__` instance methods
with only an implicit receiver and a concrete scalar or named class result.
Signs use the inherited signature when present. Missing signs report an
operator error; assignments check the declared result. Decorated methods,
generic owners, protocols, `Self`, dynamic and void results, and source
`__abs__` remain unsupported.

Stub classes can define `__abs__`, `__pos__` and `__neg__` with just
an implicit receiver and an annotated, non-dynamic, non-None result.
`abs(x)`, `+x`, `-x` and explicit calls on typed variables use the nearest
inherited signature. A direct `Self` result follows the receiver; a named
base result does not. A missing sign method reports an operator error;
unmodeled `abs` operands return unsupported rather than guessing a result.
The unary decimal test uses only these three signatures, not the full
stdlib dependency graph.

Stub `__add__`, `__sub__`, `__mul__`, `__truediv__`, `__floordiv__`, `__mod__`,
`__divmod__` and their reflected counterparts accept one required positional
operand after the receiver. Infix `+`, `-`, `*`, `/`, `//`, `%` and unshadowed
two-positional-argument `divmod` check nominal instances against each other
or `int`, `bool`, `float` and `str` when a stub candidate exists. Builtin-only
division and remainder and string formatting with `%` remain unsupported.
Addition and subtraction associate left at the same precedence, below
multiplication. Subtraction preserves operand order: `x - -2` and `-2 - x`
can select different methods and return different types. Builtin subtraction
returns an integer for boolean or integer operands, and a float if either operand is a float.
Equal types skip reflection. A strict subtype on the
right gets priority if the methods have different defining classes;
otherwise the left method gets the first attempt. A rejected candidate
does not emit an error if the other matches. Positional explicit calls
check just the named method. Direct `Self` binds to the selected receiver.
Generic methods, dynamic or union-valued infix operands, and other binary
numeric methods remain outside this subset.

Source classes can also define plain, annotated `__add__` and `__radd__`
methods with a local nominal operand or `object`. Dispatch follows the
same defining-class rules as stub addition. Separately, a reverse declaration
can report unsafe overlap with the left type's forward method, even when
the expression selects the forward result. This check does not promote
`int` to `float`. Same-type ordering can use a matching `bool`-returning
method accepting `object` or its mirror (for example, `>` via `__lt__`). Generic, decorated,
and overloaded source operators are outside this subset.

Stub `__sub__`, `__floordiv__`, `__truediv__` and their reflected methods
can have ordered overloads. The first
matching variant of the selected method supplies the result. Both operand
and result `Self` bind to the actual receiver, including through inheritance.
A `NoReturn` result displays as `Never` and is compatible with any return
or assignment target. An explicit call returning `Never` ends straight-line
flow (later statements in that scope are unsupported); an infix operation
does not. Overloaded overrides and unsafe reflected overlaps remain unsupported.

Stub `__pow__` and `__rpow__` take one required positional operand and
optionally a second positional operand with a default. Explicit calls check
both operands. Infix `**` uses the binary dispatch rules above, associates
right and binds tighter than a sign on its left: `-x ** -2` means
`-(x ** (-2))`. Unshadowed positional `pow(x, y)` and `pow(x, y, mod)`
instead follow the builtin's forward-method overloads. Omitted and `None`
moduli use the two-operand form. A numeric base with a nominal exponent
that defines `__pow__` can yield `Any`, not the result of `__rpow__`.
Builtin-only powers, keyword calls to builtin `pow`, a non-None modulus
without a declared slot, and failures requiring numeric overload listings
are unsupported. The decimal test checks an isolated signature, not the
full stub or the unchanged Tomli-W writer.

Stub classes can also declare `__hash__(self) -> int` and boolean
`__eq__`, `__ne__`, `__lt__`, `__le__`, `__gt__`, `__ge__` methods with
one required positional operand (`object` for equality and inequality).
Explicit positional calls on typed variables use the nearest signature.
This does not implement implicit dispatch: `hash(x)` and comparison
operators on those instances remain unsupported.

A stub can instead disable hashing with `__hash__: ClassVar[None]` or
`__hash__ = None`. The assignment conflicts with `object.__hash__` unless
suppressed (for example, with `# type: ignore[assignment]`). Instance reads
then yield `None`, also through inheritance. Calling that value is a
`misc` error, whereas the builtin `hash(x)` still returns `int` statically:
mypy accepts an object there even if hashing it would raise at runtime.
Implicit disabling by defining `__eq__` and field/method overrides remain
outside this model.

Separate isolated probes
use five date factories, three `date.__sub__` variants and four
`timedelta` division variants and two deprecated datetime factories.
With the unmodified mypy 1.20.2 stdlib root, parsing passes these
declarations but import resolution stops in `typing_extensions.pyi`
at the `Concatenate` import (295:21). The CLI reports the earlier
shared record failure instead. The datetime caller is still unsupported.

At module and class scope, after a plain `import sys`, the checker selects
`if`/`elif`/`else` suites comparing `sys.version_info` on the left with
a literal pair of nonnegative integers. Like pinned mypy it compares the
**3.12** target pair, not the host version or a five-field runtime tuple.
With an explicit CLI target (e.g. `--cli --platform win32`), the same
suites can compare `sys.platform` to a string literal using `==`, `!=`
or `.startswith("prefix")`. No platform is inferred from the host. A
platform condition without a target is unsupported. The reduced shared
component additionally requires an unconditional string annotation for
`platform`. Equality does not prove inequality: `!=` requires an unconditional
`str.__ne__(self, other: object) -> bool` or, for an empty base-less `str`,
the corresponding inherited `object.__ne__`. The operand may be positional-only.
This does not authorize `str.startswith` or version inequality.
Target facts must be unconditional: neither a selected
nor an inactive arm can supply them. The provider can itself import
`sys` and guard other fields. Additional fields require annotations
without initializers, using checked scalar builtins, lists, dictionaries,
pairs, or explicit imports resolving to verified `typing` declarations
(`Any`, `Mapping`, `Sequence`, `Iterable`, `Iterator`, `Optional`, `LiteralString`).
The same annotation grammar, including a trailing `| None`, checks plain
ellipsis functions (up to 16 typed positional parameters, optional final
`/`, trailing ellipsis defaults and an explicit return type or `None`).
No overloads, executable bodies, arbitrary defaults or variadics are inferred.

When the version proof already establishes struct sequences, additional
private final, type-check-only records may use a direct `structseq` base
and a fixed tuple of 2–32 scalar slots. Alternatively, the already proved
`structseq[Any]` mixin alias can accompany a homogeneous scalar tuple.
In that case, version guards select 2–32 ordered properties, not a fixed
tuple length. Pattern names and getters must agree, and each getter must
return the element type (or `bool` for `int`). With the same mixin, fixed
tuples may also use earlier private string `Literal` aliases and nullable
slots. Each positional getter must repeat its slot's alias or scalar and
nullability. A fixed mixin record without pattern metadata is accepted
only for an unguarded property list longer than the tuple (32 getters
maximum). The ordered prefix must match the base; remaining getters
return a slot type or a flat fixed tuple of 1–32 such types. They add
neither positions nor pattern names. Direct struct sequences may repeat
an earlier private `Callable` alias in their element, slots and getters.
This checks the annotation and its dependencies, not callable behavior.
Neither kind of record grants clients indexing or pattern matching.
Nullable alias declarations require a grounded `types.UnionType`; these
local aliases do not become consumer operations. References to records may
precede them, but they cannot establish target facts. These declarations
do not authorize new consumer operations or skip any supplied root.
Unproved imports, aliases and other record layouts
still prevent accepting the complete typeshed provider.

For external target annotations the local spelling must resolve to a
checked provider. Renamed imports bind only the local name; constructor
arity and special forms follow the solved identity. Ordinary data bindings
may use double underscores, but module lookup hooks and implicit module
attributes cannot establish ordinary fields. Reduced roots can supply frame, module, traceback and
stream classes, finder protocols, generic path and async generator types,
and explicit aliases for paths, exception tuples and profiling or tracing
callbacks. A recursive callback result is not a forwarding proof: its
callable form, frame argument and other dependencies still need independent
declarations. A module import back to the target is not itself evidence
of a circular annotation. After checking the selected contracts, the
checker proves individual bindings: each explicit import needs its source
slot, a class needs its bases, and a checked alias needs all its inputs
(including `types.UnionType` for union-valued aliases). Only rules with
all inputs proved can add a binding. If progress stops with any outstanding
rule, or any selected declaration is unsupported, the entire project
refuses. Guard prerequisites and the forwarded `LiteralString` bootstrap
restriction below still apply. This does not enable calls through these
callbacks or use of the external classes in clients.

In supplied-root forwarding stubs, a star can copy a nonempty, static
namespace of same-name public bindings. This includes transitive stub
re-exports, literal lists or tuples in `__all__`, and a matching
`__all__ as __all__` beside a sole star. Explicit lists must match the
forwarded set. Augmented assignments inform the index but do not prove
a sequence operator. Every slot, even if unused, must resolve to the
same qualified identity on both sides
and pass the provider contracts. Overlapping stars, cycles through the
forwarder, dynamic lists and unproved declarations refuse. This does not
expand client star imports or authorize the full typeshed library.

Selected target-provider stubs may also declare consecutive groups of
2–8 single-line ellipsis signatures with a directly imported, verified
`typing.overload`. Each takes one required positional-only argument.
Argument and result types are `str`, `bytes`, `int`, `object` or verified
`LiteralString` (treated as `str`). An equal or broader earlier argument
shadows the later signature. Only a bounded declaration filter covering
`overload-cannot-match` (including its parent `misc`) on that later
definition discharges it. Missing or wrong filters refuse the contract;
no partial diagnostics are published. Unused filters here, unsafe overlap,
split groups and same-name plain declarations remain unsupported. This does not enable
calls through these stubs or relax import, cycle or other provider checks.

Like mypy 1.20.2, annotations using the checked `typing.LiteralString`
special form accept ordinary `str` and report `str` in diagnostics. Direct
imports and explicit re-exports preserve that identity; spelling alone is
insufficient. A platform fact using the form requires a preceding
unconditional import, a platform-independent declaration and forwarding
path, and successful validation of the whole component. For a forwarded
form in the target provider, a canonical identity does not prove bootstrap
availability. In a cycle (including an implicit edge through builtins),
the checker requires an unconditional import from a direct, explicit
re-export available after version selection. Builtins must reach sys and
all other [mypy 1.20.2 warmup modules](https://github.com/python/mypy/blob/145a062651b5f9996b75ef32b7040bd2e885ed82/mypy/semanal_main.py#L67-L76)
through unconditional imports. Every module implicitly imports builtins,
so these modules participate in the [same component](https://github.com/python/mypy/blob/145a062651b5f9996b75ef32b7040bd2e885ed82/mypy/semanal_main.py#L173-L177).
Merely loading them from client roots is insufficient. The bundled
`platform: LiteralString` (row 48) has a canonical import candidate;
its identity alone does not establish support for platform inequality.

In addition to `version_info: tuple[int, int]`, a reduced provider can
annotate `version_info` with an earlier unconditional private class. The
simple form has only one base, `tuple[int, int, int, str, int]`, with exactly the
uninitialized fields `major`, `minor`, `micro`, `releaselevel`, `serial`
in slot order and with matching types. The supplied builtins and typing
contracts must prove the scalar types, generic tuple and comparisons;
Generic and TypeVar must resolve through unconditional bindings, even
when other declarations in typing or a forwarder use guards. Shared
version guards decline `!=` because the
reduced contracts lack `__ne__`. This proves guard selection only, not
field access or construction.

The second form uses the mypy 1.20.2 wheel's two aliases, decorated
class and binding verbatim **in a reduced library**. The checker resolves
the mixin to `structseq[Any]` and the fourth slot to the four release
literals. Five unconditional property getters must agree with the slots;
the 3.10 guard may supply only matching `__match_args__`. The mixin's
covariance, count fields and constructor, the property initializer and
both class decorators require checked peers. The proof follows each
required binding through its re-exports. The base and comparison contracts
must be independent of target guards. Once those hold, version-selected
annotations such as the constructor's Self and the TypeAlias marker can be
checked. A path through a platform guard, including a preceding arm of
an elif or else chain, cannot prove the platform annotation. Unrelated
selected declarations still require full validation before publication.
The intact wheel passes these prerequisites, not the complete sys contract.

Only selected declarations and imports enter the project; their bodies are
checked normally. All lines must still lex. Aliased guards, computed versions
and shadowed `sys` are unsupported. Only the closed component above can
supply `sys` for guards; full typeshed's interface remains unsupported.

The checker doesn't interpret distribution metadata or typeshed version
ranges; supply roots appropriate for the target. No stubs are bundled.
Run the real-interface tests and compare diagnostics with mypy separately:

```sh
PLOODY_COMPARE_MYPY=1 uv run --no-project --python 3.12 --with mypy==1.20.2 python harness/test_roots.py
```

Parameter names survive aliases and re-exports. For example, changing
`def send(data: str, /, *, width: int = 4) -> None: pass` to use `thickness`
instead of `width` makes `emit("x", width=2)` a `call-arg` error in the
caller. The checker handles positional-only (`/`) and keyword-only (`*`)
parameters and stub ellipses. Scalar literal defaults are checked once against
resolved annotations, including stub `TypeAlias` declarations for scalar,
nominal and Literal unions. Omission does not widen an explicit argument's
type. Recursive aliases, arbitrary generic alias arms and computed defaults
are unsupported.

Source and stub signatures can collect extra positional arguments with
`*xs: int` and extra keywords with `**kw: str`. Each extra argument must
match the item type; inside a checked body these names
have types `tuple[int, ...]` and `dict[str, str]`. For example,
`def send(x: int, /, *xs: int, flag: bool, **kw: str) -> None: pass`
accepts `send(1, 2, flag=True, x="label")`: the keyword `x` goes to
`kw`, and `flag` is still required. Direct calls to ordinary local functions
can unpack fixed tuples, lists and dynamic values. Tuple fields bind
individually; a list or dynamic value can fill all remaining positional
parameters up to a keyword-only boundary, including a variadic tail.
Diagnostics retain the source argument number and starred container.
Repeated tuples, general iterables, `**opts`, and unpacking into signatures
with positional-only parameters or keyword packs remain unsupported. Variadic overloads,
conversion to a fixed callback, and union or type-variable item annotations
in source bodies also stop the check.

Diagnostics suggest up to three similar keyword names, preferring compatible types.
Spelling comparison is limited to identifiers under 200 bytes. As in mypy,
parameters starting with two underscores but not ending in two underscores
are positional-only even without a slash.

After `make test`, compare the keyword examples directly with mypy:

```sh
PLOODY_COMPARE_MYPY=1 uv run --no-project --python 3.12 --with mypy==1.20.2 python harness/test_modules.py
```

One top-level `__all__` list or tuple of literal identifier strings selects
names for `from api import *` in Python implementations. It does not create
missing definitions or hide other names from direct Python imports. Stub
imports are private unless listed or re-exported with a same-name alias.
Calls through aliases retain their defining module and signature.
A nonempty parenthesized `from` list can span lines and end with a comma.
For example, `from .core import (Key as Key, read as fetch,)` in a stub
re-exports `Key` but keeps `fetch` private unless listed in `__all__`.
Missing and private member diagnostics point at the opening `from`.
Computed or mutated lists, reading the sequence as a value, wildcard imports
without a static list or tuple, and wildcard imports of module objects are
unsupported. Missing direct imports with possible spelling hints may also
return unsupported.

Checked function and method bodies can import a single module or member
directly in the function suite, including with `as`. Resolution uses the same
project roots and signatures as top-level imports. Names become available
at the import statement and are not re-exported. A local import may repeat
a module-level import of the same nominal class. Other conflicts, possible
uses before import, conditional imports, star imports and multi-name local
imports return unsupported. This does not add standard library models.

This is a local subset: no automatic site-packages discovery, namespace packages or
full stub export rules. Missing simple modules produce
`import-not-found` and a single help note. A dotted import with an unresolved
parent, an unmodeled standard library import, or a dependency available only
as an external fixture stub is unsupported rather than assumed missing.
Unsupported dependencies abort the whole check, with no
partial diagnostics.

## Manual build

Use [Blood v0.0.23](https://github.com/anomalyco/blood/releases/tag/v0.0.23)
with Clang 16+ (tested with Clang 18.1.8). Linux x86-64 compiler tarball SHA256:
22bc7b4896607dfc0d69dab91db54416b94367b81646e77d12054f682866ec9a.
Extract the toolchain intact and put its directory on PATH.

```sh
cd checker
export BLOOD_CPU=generic
blood check
blood test --release
blood lint
blood build --release -o ../check
cd ..
./smoke.sh
```

The source is in checker/. Blood's license and distribution notices are in
licenses/. The Python scripts are only for testing and measurement.

## Launch holdout

The [predeclared Click protocol](holdout/README.md) is a plan, not a result.
It keeps failures in the denominator and separates project checks from
single-file probes. Do not use these inputs to develop or tune the checker.

## Supplemental single-file measurements

To repeat: on Linux with GNU time and CPython 3.12, run
`python3 small_bench.py /absolute/path/to/compiled/mypy > repeat.json`
using the compiled mypy 1.20.2 wheel. The initial run used mypy-extensions 1.1.0,
pathspec 1.2.0, typing-extensions 4.16.0 and librt 0.17.0.

This generates one 1,005-line module (1,000 annotated calls), changes one argument
from Book to Shelf and reverts. The script pins both CLIs to one logical CPU,
alternates order, checks exact diagnostics and exit status every run, and verifies
both states again with fresh caches. It measures process startup through exit,
including GNU time overhead, with monotonic wall time and GNU time maximum RSS.
Percentiles use nearest rank. Both tools run as single processes. Only mypy caches.
See the [raw samples and summaries](small_bench.json).

This deliberately simple input exercises the **harness**, not equivalent amounts
of analysis. In particular, mypy loads stubs, runs a full frontend and maintains a
cache. Do not extrapolate timings or compute a repository speedup.
