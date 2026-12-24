from __future__ import annotations

import re
from pathlib import Path

import pytest
from helpers import (
    CONTRACTS,
    base_catalog,
    find_dataset,
    load_json,
    mutated_catalog,
)
from jsonschema import Draft202012Validator

from btv_data.bridges import (
    BridgeError,
    check_rls_sync,
    export_pse_summary,
    export_rls_manifest,
)
from btv_data.canonical import canonical_json

CONTRACT = load_json(CONTRACTS / "btv.rls.manifest.v1.schema.json")
SRC = Path(__file__).resolve().parents[1] / "src" / "btv_data"
ARGS = {
    "manifest_id": "synthetic_app",
    "guc_name": "app.tenant_id",
    "tenant_id_type": "text",
    "owner_role": "app_owner",
    "app_role": "app_user",
}


def export(catalog=None, **extra):
    return export_rls_manifest(catalog or base_catalog(), **{**ARGS, **extra})


def entry(manifest, table):
    return next(t for t in manifest["tables"] if t["table"] == table)


def test_export_validates_against_the_rls_contract_with_default_context_function():
    manifest = export()
    assert not list(Draft202012Validator(CONTRACT).iter_errors(manifest))
    assert manifest["context_function"] == "btv_rls.current_tenant_id"
    assert manifest["schema_version"] == 1
    assert manifest["schemas"] == ["app"]


def test_export_accepts_a_custom_context_function_and_service_role():
    manifest = export(context_function="public.app_current_tenant", service_role="app_service")
    assert not list(Draft202012Validator(CONTRACT).iter_errors(manifest))
    assert manifest["context_function"] == "public.app_current_tenant"
    assert manifest["expected_roles"]["service_role"] == "app_service"


def test_export_supports_uuid_tenants():
    manifest = export(tenant_id_type="uuid")
    assert manifest["tenant_id_type"] == "uuid"
    assert not list(Draft202012Validator(CONTRACT).iter_errors(manifest))


def test_export_preserves_classification_reason_and_force_rls():
    manifest = export()
    assert entry(manifest, "migration_history")["classification"] == "explicitly_exempt"
    assert entry(manifest, "migration_history")["exempt_reason"].startswith("Migration")
    assert entry(manifest, "migration_history")["require_force_rls"] is False
    assert entry(manifest, "items")["require_force_rls"] is True
    assert entry(manifest, "audit_events")["classification"] == "tenant_append_only"


def test_export_preserves_a_declared_tenant_column_and_is_deterministic():
    def change(raw):
        find_dataset(raw, "items")["tenant_column"] = "org_id"

    catalog = mutated_catalog(change)
    first, second = export(catalog), export(catalog)
    assert entry(first, "items")["tenant_column"] == "org_id"
    assert canonical_json(first) == canonical_json(second)
    tables = [(t["schema"], t["table"]) for t in first["tables"]]
    assert tables == sorted(tables)


@pytest.mark.parametrize(
    "extra",
    [
        {"owner_role": "bad;role"},
        {"app_role": 'x"y'},
        {"service_role": "a--b"},
        {"tenant_id_type": "int"},
        {"context_function": "nodots"},
        {"guc_name": "nodots"},
        {"manifest_id": "Bad Id"},
    ],
)
def test_export_rejects_unsafe_inputs(extra):
    with pytest.raises(BridgeError):
        export(**extra)


def test_export_rejects_exempt_table_without_reason():
    def change(raw):
        find_dataset(raw, "migration_history").pop("exempt_reason")

    with pytest.raises(BridgeError):
        export(mutated_catalog(change))


def test_sync_is_clean_for_an_exported_manifest():
    assert check_rls_sync(base_catalog(), export()) == []


def test_sync_detects_classification_drift():
    manifest = export()
    entry(manifest, "items")["classification"] = "global_reference"
    found = check_rls_sync(base_catalog(), manifest)
    assert [(f.code, f.target) for f in found] == [("RLS_CLASSIFICATION_DRIFT", "app.items")]


def test_sync_detects_tenant_column_drift():
    manifest = export()
    entry(manifest, "items")["tenant_column"] = "org_id"
    found = check_rls_sync(base_catalog(), manifest)
    assert [f.code for f in found] == ["RLS_CLASSIFICATION_DRIFT"]


def test_sync_detects_a_missing_table():
    manifest = export()
    manifest["tables"] = [t for t in manifest["tables"] if t["table"] != "audit_events"]
    found = check_rls_sync(base_catalog(), manifest)
    assert [(f.code, f.target) for f in found] == [
        ("TABLE_MISSING_IN_RLS_MANIFEST", "app.audit_events")
    ]


def test_sync_detects_exempt_reason_mismatch():
    manifest = export()
    entry(manifest, "migration_history")["exempt_reason"] = "A different reason text."
    found = check_rls_sync(base_catalog(), manifest)
    assert [f.code for f in found] == ["EXEMPT_REASON_MISMATCH"]


def test_sync_reports_manifest_tables_missing_from_the_catalog():
    manifest = export()
    manifest["tables"].append(
        {
            "schema": "app",
            "table": "legacy_items",
            "classification": "global_reference",
            "require_force_rls": False,
        }
    )
    found = check_rls_sync(base_catalog(), manifest)
    assert [(f.code, f.target) for f in found] == [("RLS_CLASSIFICATION_DRIFT", "app.legacy_items")]


def test_sync_rejects_a_non_object_manifest():
    with pytest.raises(BridgeError):
        check_rls_sync(base_catalog(), [])  # type: ignore[arg-type]


def test_pse_summary_is_plain_and_complete():
    summary = export_pse_summary(base_catalog())
    assert summary["catalog_id"] == "synthetic_app"
    assert len(summary["datasets"]) == 4
    assert summary["legal_bases"] == ["contract_execution", "health_protection"]
    assert [f["flow_id"] for f in summary["external_flows"]] == [
        "partner_messaging_api",
        "support_desk_sync",
    ]
    assert canonical_json(summary)


def test_no_import_of_other_pillars():
    pattern = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)
    forbidden = {"btv_rls_kit", "btv_ledger", "btv_sync", "btv_guard", "btv_qr", "btv_hitl"}
    for path in SRC.glob("*.py"):
        used = set(pattern.findall(path.read_text(encoding="utf-8")))
        assert not used & forbidden, path.name
