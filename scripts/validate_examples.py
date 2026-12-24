"""Validate btv-data schemas and examples (Draft 2020-12), semantic rules, and spec/schema parity."""

import json
import pathlib
import sys
from datetime import datetime

from jsonschema import Draft202012Validator

root = pathlib.Path(__file__).resolve().parent.parent
KINDS = {"catalog", "metric", "finding", "audit"}

failures = 0
checks = 0

schemas = {}
for path in sorted((root / "schemas").glob("btv.data.*.v1.schema.json")):
    schema = json.loads(path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    if schema.get("additionalProperties") is not False:
        sys.exit(f"{path}: additionalProperties must be false")
    schemas[path.name.split(".")[2]] = schema
if set(schemas) != KINDS:
    sys.exit(f"schemas found {sorted(schemas)}, expected {sorted(KINDS)}")

spec = (root / "spec" / "BTV-DATA-STD-001.md").read_text(encoding="utf-8")


def expect(ok, message):
    global failures, checks
    checks += 1
    if not ok:
        failures += 1
        print("FAIL parity", message)


def node(schema, *path):
    for key in path:
        schema = schema[key]
    return schema


def enum_of(kind, *path):
    return node(schemas[kind], *path)["enum"]


DEFS = "$defs"
column_props = ("catalog", DEFS, "column", "properties")
dataset_props = ("catalog", DEFS, "dataset", "properties")
flow_props = ("catalog", DEFS, "external_flow", "properties")
metric_props = ("metric", DEFS, "metric", "properties")


def at(path):
    return node(schemas[path[0]], *path[1:])


finding_codes = enum_of("finding", "properties", "code")
audit_codes = at(("audit", DEFS, "finding", "properties", "code"))["enum"]
expect(finding_codes == audit_codes, "finding code enum differs between finding and audit schemas")
finding_sev = enum_of("finding", "properties", "severity")
audit_sev = at(("audit", DEFS, "finding", "properties", "severity"))["enum"]
expect(finding_sev == audit_sev, "severity enum differs between finding and audit schemas")
expect(len(finding_codes) == 18, "expected 18 finding codes")

enums = {
    "sensitivity": at(column_props)["sensitivity"]["enum"],
    "semantics": at(column_props)["semantics"]["enum"],
    "null_policy": at(column_props)["null_policy"]["enum"],
    "legal_basis": at(column_props)["legal_basis"]["enum"],
    "safeguard": at(column_props)["safeguard"]["items"]["enum"],
    "storage_layer": at(dataset_props)["storage_layer"]["enum"],
    "rls_classification": at(dataset_props)["rls_classification"]["enum"],
    "direction": at(flow_props)["direction"]["enum"],
    "dpa_status": at(flow_props)["dpa_status"]["enum"],
    "metric_kind": at(metric_props)["metric_kind"]["enum"],
    "target_operator": at(metric_props)["target_operator"]["enum"],
    "review_cadence": at(metric_props)["review_cadence"]["enum"],
    "severity": finding_sev,
    "code": finding_codes,
}
for name, values in enums.items():
    for value in values:
        expect(f"`{value}`" in spec, f"spec does not mention `{value}` ({name})")

KEYS = (
    "managed_schemas datasets external_flows storage_layer rls_classification tenant_column exempt_reason "
    "identities internal_key external_ref public_handle semantics nullable null_policy source_ref public_label "
    "purpose legal_basis legal_basis_justification retention_ref safeguard flow_id partner_ref direction dataset "
    "carries_personal_data dpa_status review_due_at metric_id business_question metric_kind formula "
    "source_datasets unit target_value target_operator review_cadence time_bound_window okr_ref catalog_hash "
    "ledger_target db_inspected rls_bridge_checked metrics_checked limitations"
).split()
for key in KEYS:
    expect(f"`{key}" in spec, f"spec does not mention `{key}`")

expect(
    at(("catalog", DEFS, "column", "properties", "sensitivity"))["enum"] == enums["sensitivity"], "sensitivity"
)
expect(
    at(("audit", "properties", "ledger_target", "properties", "subsystem"))["const"] == "btv-data",
    "ledger_target.subsystem must be btv-data",
)


def load(path):
    floats = []
    doc = json.loads(
        path.read_text(encoding="utf-8"), parse_float=lambda s: floats.append(s) or float(s)
    )
    return doc, floats


def ts(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def semantic(kind, doc, floats):
    global checks
    out = []
    checks += 1
    if floats:
        out.append("float literal: " + ", ".join(floats))
    try:
        if kind == "catalog":
            checks += 5
            seen = set()
            tables = {}
            for d in doc["datasets"]:
                key = (d["schema"], d["table"])
                if key in seen:
                    out.append(f"duplicate table {key[0]}.{key[1]}")
                seen.add(key)
                if d["schema"] not in doc["managed_schemas"]:
                    out.append(f"schema {d['schema']} is not managed")
                names = [c["name"] for c in d.get("columns", [])]
                if len(names) != len(set(names)):
                    out.append(f"duplicate column in {d['schema']}.{d['table']}")
                tables[f"{d['schema']}.{d['table']}"] = set(names)
                ids = d.get("identities")
                if ids and (
                    ids["internal_key"] == ids["public_handle"] or ids["external_ref"] == ids["public_handle"]
                ):
                    out.append("identity collision")
                if ids:
                    for field in ids.values():
                        if field not in names:
                            out.append(f"identity column {field} is not declared")
            for flow in doc.get("external_flows", []):
                if flow["dataset"] not in tables:
                    out.append(f"flow {flow['flow_id']} references an unknown dataset")
                else:
                    for name in flow["columns"]:
                        if name not in tables[flow["dataset"]]:
                            out.append(f"flow {flow['flow_id']} references an unknown column")
            ids = [f["flow_id"] for f in doc.get("external_flows", [])]
            if len(ids) != len(set(ids)):
                out.append("duplicate flow_id")
        elif kind == "metric":
            checks += 2
            ids = [m["metric_id"] for m in doc["metrics"]]
            if len(ids) != len(set(ids)):
                out.append("duplicate metric_id")
            for m in doc["metrics"]:
                w = m.get("time_bound_window")
                if w and not ts(w["ends_at"]) > ts(w["starts_at"]):
                    out.append("ends_at must be later than starts_at")
        elif kind == "audit":
            checks += 3
            findings = doc["findings"]
            if doc["findings_count"] != len(findings):
                out.append("findings_count differs from findings length")
            ch = sum(1 for f in findings if f["severity"] in ("critical", "high"))
            if doc["critical_or_high_count"] != ch:
                out.append("critical_or_high_count differs from findings")
            if (doc["verdict"] == "pass") != (ch == 0):
                out.append("verdict inconsistent with critical or high findings")
    except (KeyError, TypeError, ValueError) as exc:
        out.append(f"unreadable value: {type(exc).__name__}")
    return out


counts = {True: 0, False: 0}


def check(folder, expect_valid):
    global failures
    files = sorted(folder.glob("*.json"))
    if not files:
        sys.exit(f"no examples in {folder}")
    for path in files:
        kind = path.name.split(".")[0]
        if kind not in schemas:
            sys.exit(f"{path}: file name must start with one of {sorted(schemas)}")
        doc, floats = load(path)
        errors = list(Draft202012Validator(schemas[kind]).iter_errors(doc))
        problems = semantic(kind, doc, floats)
        ok = (not errors and not problems) == expect_valid
        counts[expect_valid] += 1
        print("PASS" if ok else "FAIL", path.relative_to(root))
        failures += 0 if ok else 1


check(root / "examples", True)
check(root / "examples" / "invalid", False)
print(f"valid={counts[True]} invalid={counts[False]} checks={checks} failures={failures}")
sys.exit(1 if failures else 0)
