"""Check the shared Blood namespace using resolved references, not spelling."""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

# A cross-file reference must satisfy BOTH tables. Everything else is local.
API = {
    "support": "Unsupported require Unsupported.context",
    "diagnostics": (
        "literal_type decode_literals Diagnostic Diagnostics new_diagnostics Diagnostics.add Diagnostics.error "
        "Diagnostics.contrast Diagnostics.display Diagnostics.ignored Diagnostics.missing_import "
        "Diagnostics.private_access Diagnostics.range_error Diagnostics.render Diagnostics.reveal"
    ),
    "config": "inline_config",
    "lexer": (
        "Line Line.percent_statement Line.scalar_tuple_assignment Line.tuple_operand decimal_number LineOptions Statement Line.accept Line.class_arguments Line.pack_start Line.unpack_variable Line.annotation_type Line.column Line.literal_value Line.name Line.peek Line.problem Line.qualified "
        "Line.take Line.type_name comment_type digit dotted chained_string_method Target target_condition interface_condition identifier string_repr logical_lines quoted scan_annotation"
    ),
    "model": (
        "typing_key scalar_field Module.unshadowed_typing_name Param.local_type Signature.variadic scalar_tuple "
        "ClassSpec Module.pack_class Module.pack_items pack_instance Module.parameters Module.specialize Module.specialize_signature Module.class_argument class_object_arm class_head applied Binding PartialContainer Context Module DictShape DictItem Param Signature Variant callback Signature.callback_type type_variable tuple_fields repeated_tuple repeated_item container_args container_type special_map special_map_head mapping_proxy membership_item scalar_iterable_item stream_item generator_item generator_result generator_type "
        "new_module binary_operator conversion_result iteration_method iterator_item view_item Module.scalar_sequence_item copy_method numeric_method sign_method numeric_unary_method comparison_method ordering_operator literal_fallback Module.is_dynamic sequence_union "
        "FieldSite NarrowedField Module.field_owner Module.mapping_view Module.disjoint_base Module.incompatible_bases Module.known Module.descriptor_hook Module.resolve_name Module.protocol_member Module.subtype"
    ),
    "graph": "Import imports InterfaceIndex index_interface resolve_interfaces",
    "stdlib": "stdlib_module",
    "bindings": (
        "Context.exports Module.index_stub Exports Module.bind Module.bind_module Module.bind_name "
        "Module.link Module.missing_import"
    ),
    "interfaces": "InterfaceNeeds RootUnit DecoratorContracts decorator_contracts CastContract cast_contract PrivateClass MappingFallback validate_views mapping_fallback private_candidates special_forms shared_interfaces validate_sequence_interface format_providers deprecated_contract validate_interface validate_method_provider validate_format_interface validate_mapping_interface validate_ordered_dict DataProviders validate_dataclasses",
    "declarations": "declarations",
    "expressions": "Context.type_error spelling_hint absent_field descriptor_type class_body_call dict_statement expression lambda_value callback_assignment class_callback iteration_item unpacked_item list_element extension_item InstanceTest proven_truth_test class_info_rhs instance_guard refine require_builtin builtin_exception builtin_name",
    "statements": "check_body linearize stub_aliases",
    "project": "Project check_project",
    "main": "",
    "tests": "",
}

COMMON = {"lexer", "model", "support", "diagnostics"}
SHARED = COMMON | {"config"}
ALLOWED = {
    "support": set(),
    "diagnostics": set(),
    "config": {"support", "diagnostics"},
    "lexer": {"support", "diagnostics", "config"},
    "model": {"diagnostics"},
    "graph": {"support", "lexer", "diagnostics"},
    "stdlib": set(),
    "bindings": {"lexer", "model", "support"},
    "interfaces": {"support", "lexer", "diagnostics"},
    "declarations": COMMON,
    "expressions": COMMON,
    "statements": COMMON | {"expressions"},
    "project": COMMON | {"graph", "interfaces", "stdlib", "bindings", "declarations", "statements"},
    "main": {"project", "support"},
    "tests": COMMON | {"declarations", "statements"},
}


def verify_policy(allowed):
    """Compute reachability from each owner, including permissions not yet used."""
    if allowed.keys() != API.keys():
        raise ValueError("API and dependency owners differ")
    for start in allowed:
        seen = set()
        pending = [[start]]
        while pending:
            path = pending.pop()
            for target in allowed[path[-1]]:
                route = " -> ".join([*path, target])
                if target not in allowed or target == start or target in {"main", "tests"}:
                    raise ValueError(f"unknown, cyclic or entrypoint dependency: {route}")
                if start == "stdlib":
                    raise ValueError(f"stdlib must remain a leaf: {route}")
                if start in SHARED and target not in SHARED:
                    raise ValueError(f"shared code reaches a feature: {route}")
                if start in {"graph", "interfaces", "bindings", "declarations", "expressions", "statements"}:
                    if target not in SHARED and (start, target) != ("statements", "expressions"):
                        raise ValueError(f"cross-feature dependency: {route}")
                if target not in seen:
                    seen.add(target)
                    pending.append([*path, target])


def verify(checker, blood):
    verify_policy(ALLOWED)
    files = {f"{owner}.blood": owner for owner in API}
    sources = {str(p.relative_to(checker)) for p in checker.rglob("*.blood")}
    delta = sources ^ (files.keys() | {"package.blood"})
    if delta:
        raise ValueError(f"unclassified or missing sources: {sorted(delta)}")

    def query(*args):
        return json.loads(subprocess.check_output([blood, "--json", *args], cwd=checker))

    # --all includes private and test-only helpers as well as the standard library.
    owners = {}
    for item in query("map", "--outline", "--all"):
        name, file = item["name"], item["file"]
        if file.startswith("std/"):
            continue
        if file not in files or not name.startswith("checker.") or name in owners:
            raise ValueError(f"unexpected or duplicate definition: {file}: {name}")
        if item["kind"] != "test":
            owners[name] = files[file]
    if owners.get("checker.main") != "main":
        raise ValueError("checker.main must be defined in main.blood")
    public = set()
    for owner, names in API.items():
        for name in names.split():
            symbol = f"checker.{name}"
            if owners.get(symbol) != owner:
                raise ValueError(f"{symbol} must be defined in {owner}.blood")
            public.add(symbol)

    result = query("show", "--callers", "--kind", "all", *owners)
    items = result["items"]
    if not result["ok"] or len(items) != len(owners) or {i["target"] for i in items} != owners.keys():
        raise ValueError("incomplete Blood caller graph")
    errors = []
    edges = set()
    for item in items:
        symbol = item["target"]
        target = owners[symbol]
        if (item["binding"] != symbol or item["mode"] != "direct" or item["edges"] != "all"
                or item["count"] != len(item["callers"])):
            raise ValueError(f"incomplete caller information for {symbol}")
        for caller in item["callers"]:
            source = files[caller["file"]]
            if source == target:
                continue
            edges.add((source, target))
            where = f"{caller['file']}:{caller['line']} {caller['name']} -> {target}.blood: {symbol}"
            if target not in ALLOWED[source]:
                errors.append(f"{where} (forbidden direction)")
            elif symbol not in public:
                errors.append(f"{where} (not in file API)")
    if errors:
        raise ValueError("\n".join(sorted(errors)))
    if ("main", "project") not in edges:
        raise ValueError("missing CLI -> project dependency; check Blood caller extraction")
    return len(owners), len(edges)


if __name__ == "__main__":
    try:
        definitions, edges = verify(ROOT / "checker", Path(sys.argv[1]).resolve())
    except ValueError as error:
        sys.exit(str(error))
    print(f"Verified {definitions} definitions, {edges} direct file dependencies")
