from __future__ import annotations

import re
from datetime import datetime
from typing import get_args

import pytest
from helpers import (
    AS_OF,
    SCHEMAS,
    base_catalog,
    base_metrics,
    find_column,
    find_dataset,
    load_json,
    mutated_catalog,
    mutated_metrics,
    snapshot_column,
    snapshot_dict,
    snapshot_from,
)
from jsonschema import Draft202012Validator

from btv_data.bridges import export_rls_manifest
from btv_data.canonical import sha256_hex
from btv_data.evaluator import evaluate_catalog
from btv_data.models import FindingCode


def manifest_for(catalog):
    return export_rls_manifest(
        catalog,
        manifest_id="synthetic_app",
        guc_name="app.tenant_id",
        tenant_id_type="text",
        owner_role="app_owner",
        app_role="app_user",
    )


def run(catalog=None, snap_change=None, manifest_change=None, metrics=None):
    cat = catalog or base_catalog()
    snap = snapshot_dict(cat)
    if snap_change:
        snap_change(snap)
    manifest = manifest_for(cat)
    if manifest_change:
        manifest_change(manifest)
    return evaluate_catalog(
        cat,
        db_snapshot=snapshot_from(snap),
        metrics=metrics or base_metrics(),
        rls_manifest_dict=manifest,
        as_of=AS_OF,
    )


def codes(report):
    return {f.code for f in report.findings}


def manifest_entry(manifest, table):
    return next(t for t in manifest["tables"] if t["table"] == table)


def add_table(snap):
    snap["tables"].append(
        {
            "schema_name": "app",
            "name": "scratch_notes",
            "columns": [
                {"name": "id", "type_name": "int8", "formatted_type": "bigint", "not_null": True}
            ],
        }
    )


def add_column(snap):
    next(t for t in snap["tables"] if t["name"] == "items")["columns"].append(
        {"name": "extra", "type_name": "text", "formatted_type": "text", "not_null": False}
    )


def drop_table(snap):
    snap["tables"] = [t for t in snap["tables"] if t["name"] != "audit_events"]


def drop_column(snap):
    table = next(t for t in snap["tables"] if t["name"] == "items")
    table["columns"] = [c for c in table["columns"] if c["name"] != "status"]


def set_float(snap):
    snapshot_column(snap, "items", "price_minor").update(
        type_name="float8", formatted_type="double precision"
    )


def set_naive(snap):
    snapshot_column(snap, "items", "created_at").update(
        type_name="timestamp", formatted_type="timestamp without time zone"
    )


def flip_not_null(snap):
    snapshot_column(snap, "items", "external_id")["not_null"] = True


def drop_legal_basis(raw):
    find_column(raw, "contacts", "email_address").pop("legal_basis")


def drop_safeguard(raw):
    find_column(raw, "contacts", "health_note_code").pop("safeguard")


def secret_in_audit(raw):
    find_column(raw, "audit_events", "subject_ref")["sensitivity"] = "secret"


def collide_identity(raw):
    find_dataset(raw, "items")["identities"]["public_handle"] = "id"


def pending_dpa(raw):
    raw["external_flows"][0]["dpa_status"] = "pending"


def expired_risk(raw):
    raw["external_flows"][1]["review_due_at"] = "2026-12-31T23:59:59Z"


def drift_class(manifest):
    manifest_entry(manifest, "items")["classification"] = "global_reference"


def drop_manifest_table(manifest):
    manifest["tables"] = [t for t in manifest["tables"] if t["table"] != "audit_events"]


def change_reason(manifest):
    manifest_entry(manifest, "migration_history")["exempt_reason"] = "A different reason text."


def invert_window(raw):
    window = raw["metrics"][0]["time_bound_window"]
    window["starts_at"], window["ends_at"] = window["ends_at"], window["starts_at"]


def unknown_source(raw):
    raw["metrics"][0]["source_datasets"] = ["app.nonexistent"]


SCENARIOS = {
    "UNCLASSIFIED_TABLE": lambda: run(snap_change=add_table),
    "UNCLASSIFIED_COLUMN": lambda: run(snap_change=add_column),
    "PHANTOM_CATALOG_TABLE": lambda: run(snap_change=drop_table),
    "PHANTOM_CATALOG_COLUMN": lambda: run(snap_change=drop_column),
    "PII_WITHOUT_GOVERNANCE": lambda: run(catalog=mutated_catalog(drop_legal_basis)),
    "SENSITIVE_PII_WITHOUT_SAFEGUARD": lambda: run(catalog=mutated_catalog(drop_safeguard)),
    "PII_IN_APPEND_ONLY_LAYER": lambda: run(catalog=mutated_catalog(secret_in_audit)),
    "FLOAT_MONEY_DETECTED": lambda: run(snap_change=set_float),
    "NAIVE_TIMESTAMP_DETECTED": lambda: run(snap_change=set_naive),
    "NULLABILITY_MISMATCH": lambda: run(snap_change=flip_not_null),
    "IDENTITY_COLLISION": lambda: run(catalog=mutated_catalog(collide_identity)),
    "EXTERNAL_PROCESSOR_DPA_GAP": lambda: run(catalog=mutated_catalog(pending_dpa)),
    "RISK_ACCEPTANCE_EXPIRED": lambda: run(catalog=mutated_catalog(expired_risk)),
    "RLS_CLASSIFICATION_DRIFT": lambda: run(manifest_change=drift_class),
    "TABLE_MISSING_IN_RLS_MANIFEST": lambda: run(manifest_change=drop_manifest_table),
    "EXEMPT_REASON_MISMATCH": lambda: run(manifest_change=change_reason),
    "METRIC_NOT_SMART": lambda: run(metrics=mutated_metrics(invert_window)),
    "METRIC_UNKNOWN_DATASET": lambda: run(metrics=mutated_metrics(unknown_source)),
}


def test_clean_catalog_passes_with_every_check_enabled():
    catalog = base_catalog()
    report = run()
    assert report.verdict == "pass"
    assert report.findings == ()
    assert report.db_inspected and report.rls_bridge_checked and report.metrics_checked
    assert report.catalog_hash == sha256_hex(catalog.to_dict())
    assert (report.tables_inspected, report.columns_inspected) == (4, 18)
    assert report.checked_at == AS_OF
    schema = load_json(SCHEMAS / "btv.data.audit.v1.schema.json")
    assert not list(Draft202012Validator(schema).iter_errors(report.to_dict()))


def test_without_database_snapshot_the_report_says_so():
    report = evaluate_catalog(base_catalog(), as_of=AS_OF)
    assert report.db_inspected is False
    assert report.rls_bridge_checked is False
    assert report.metrics_checked is False
    assert any("database snapshot" in text for text in report.limitations)
    assert report.verdict == "pass"


@pytest.mark.parametrize("code", sorted(SCENARIOS))
def test_each_finding_code_is_detected(code):
    report = SCENARIOS[code]()
    assert code in codes(report)


def test_scenarios_cover_all_finding_codes():
    assert set(SCENARIOS) == set(get_args(FindingCode))
    assert len(SCENARIOS) == 18


@pytest.mark.parametrize("formatted", ["real", "double precision"])
def test_float_money_detects_both_float_types(formatted):
    name = "float4" if formatted == "real" else "float8"

    def change(snap):
        snapshot_column(snap, "items", "price_minor").update(
            type_name=name, formatted_type=formatted
        )

    assert "FLOAT_MONEY_DETECTED" in codes(run(snap_change=change))


def test_severity_drives_the_verdict():
    report = SCENARIOS["PII_IN_APPEND_ONLY_LAYER"]()
    assert report.verdict == "fail"
    assert report.critical_or_high_count >= 1
    low = SCENARIOS["NULLABILITY_MISMATCH"]()
    assert low.verdict == "pass"
    assert low.critical_or_high_count == 0
    assert low.findings_count == 1


def test_targets_are_zero_pii_names_only():
    pattern = re.compile(r"^[a-z_][a-z0-9_]{0,62}(\.[a-z_][a-z0-9_]{0,62}){0,2}$")
    for make in SCENARIOS.values():
        for finding in make().findings:
            assert pattern.fullmatch(finding.target)


def test_naive_as_of_is_rejected():
    with pytest.raises(ValueError):
        evaluate_catalog(base_catalog(), as_of=datetime(2027, 1, 15, 12, 0, 0))


def test_exempt_tables_do_not_need_column_detail():
    report = run()
    assert not any(f.target.startswith("app.migration_history") for f in report.findings)
