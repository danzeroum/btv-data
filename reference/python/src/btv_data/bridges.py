"""Contract-only bridges: RLS manifest export and sync check, and a plain JSON summary.

No code is imported from other BTV pillars. The manifest follows the btv.rls.manifest.v1 contract.
"""

from __future__ import annotations

import re
from typing import Any

from btv_data.models import DataCatalog, DataFinding, Dataset

IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
MANIFEST_ID_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
GUC_RE = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$")
CONTEXT_FUNCTION_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}\.[a-z_][a-z0-9_]{0,62}$")
DEFAULT_CONTEXT_FUNCTION = "btv_rls.current_tenant_id"
DEFAULT_TENANT_COLUMN = "tenant_id"
TENANT_CLASSES = ("tenant_scoped", "tenant_append_only")


class BridgeError(ValueError):
    """Raised when a bridge input is invalid."""


def _check(value: str, pattern: re.Pattern[str], label: str) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise BridgeError(f"invalid {label}")
    return value


def _table_entry(dataset: Dataset) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "schema": _check(dataset.schema_name, IDENTIFIER_RE, "schema identifier"),
        "table": _check(dataset.table, IDENTIFIER_RE, "table identifier"),
        "classification": dataset.rls_classification,
        "require_force_rls": dataset.rls_classification in TENANT_CLASSES,
    }
    if dataset.tenant_column is not None:
        entry["tenant_column"] = _check(dataset.tenant_column, IDENTIFIER_RE, "tenant column")
    if dataset.rls_classification == "explicitly_exempt":
        if not dataset.exempt_reason:
            raise BridgeError(f"exempt table {dataset.qualified} has no exempt_reason")
        entry["exempt_reason"] = dataset.exempt_reason
    return entry


def export_rls_manifest(
    catalog: DataCatalog,
    *,
    manifest_id: str,
    guc_name: str,
    tenant_id_type: str,
    owner_role: str,
    app_role: str,
    service_role: str | None = None,
    context_function: str = DEFAULT_CONTEXT_FUNCTION,
) -> dict[str, Any]:
    """Build a btv.rls.manifest.v1 document from the catalog, ordered deterministically."""
    _check(manifest_id, MANIFEST_ID_RE, "manifest_id")
    _check(guc_name, GUC_RE, "guc_name")
    _check(context_function, CONTEXT_FUNCTION_RE, "context_function")
    if tenant_id_type not in ("text", "uuid"):
        raise BridgeError("tenant_id_type must be text or uuid")
    roles: dict[str, str] = {
        "owner_role": _check(owner_role, IDENTIFIER_RE, "owner_role"),
        "app_role": _check(app_role, IDENTIFIER_RE, "app_role"),
    }
    if service_role is not None:
        roles["service_role"] = _check(service_role, IDENTIFIER_RE, "service_role")
    schemas = sorted(
        {_check(s, IDENTIFIER_RE, "schema identifier") for s in catalog.managed_schemas}
    )
    tables = [
        _table_entry(d) for d in sorted(catalog.datasets, key=lambda d: (d.schema_name, d.table))
    ]
    return {
        "schema_version": 1,
        "manifest_id": manifest_id,
        "guc_name": guc_name,
        "context_function": context_function,
        "tenant_id_type": tenant_id_type,
        "expected_roles": roles,
        "schemas": schemas,
        "tables": tables,
    }


def _finding(code: str, severity: str, target: str, message: str, remediation: str) -> DataFinding:
    return DataFinding(
        code=code,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        target=target,
        message=message,
        remediation=remediation,
    )


def _effective_tenant_column(classification: str, value: str | None) -> str | None:
    if classification in TENANT_CLASSES:
        return value or DEFAULT_TENANT_COLUMN
    return None


def check_rls_sync(catalog: DataCatalog, rls_manifest_dict: dict[str, Any]) -> list[DataFinding]:
    """Compare the catalog with an RLS manifest document and report drift."""
    if not isinstance(rls_manifest_dict, dict):
        raise BridgeError("rls manifest must be a JSON object")
    manifest: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in rls_manifest_dict.get("tables", []):
        if isinstance(entry, dict) and "schema" in entry and "table" in entry:
            manifest[(str(entry["schema"]), str(entry["table"]))] = entry
    findings: list[DataFinding] = []
    seen: set[tuple[str, str]] = set()
    for ds in catalog.datasets:
        key = (ds.schema_name, ds.table)
        seen.add(key)
        entry = manifest.get(key)
        if entry is None:
            findings.append(
                _finding(
                    "TABLE_MISSING_IN_RLS_MANIFEST",
                    "high",
                    ds.qualified,
                    "Catalog table is not listed in the RLS manifest.",
                    "Add the table to the RLS manifest or regenerate the manifest.",
                )
            )
            continue
        classification = entry.get("classification")
        if classification != ds.rls_classification:
            findings.append(
                _finding(
                    "RLS_CLASSIFICATION_DRIFT",
                    "high",
                    ds.qualified,
                    "Catalog and RLS manifest disagree on the RLS classification.",
                    "Align the classification in the catalog and the RLS manifest.",
                )
            )
            continue
        if _effective_tenant_column(classification, entry.get("tenant_column")) != (
            _effective_tenant_column(ds.rls_classification, ds.tenant_column)
        ):
            findings.append(
                _finding(
                    "RLS_CLASSIFICATION_DRIFT",
                    "high",
                    ds.qualified,
                    "Catalog and RLS manifest disagree on the tenant column.",
                    "Align the tenant column in the catalog and the RLS manifest.",
                )
            )
        if classification == "explicitly_exempt" and entry.get("exempt_reason") != ds.exempt_reason:
            findings.append(
                _finding(
                    "EXEMPT_REASON_MISMATCH",
                    "medium",
                    ds.qualified,
                    "Catalog and RLS manifest give different exempt reasons.",
                    "Use the same exempt reason in the catalog and the RLS manifest.",
                )
            )
    for schema_name, table in sorted(set(manifest) - seen):
        findings.append(
            _finding(
                "RLS_CLASSIFICATION_DRIFT",
                "medium",
                f"{schema_name}.{table}",
                "RLS manifest lists a table that is not in the catalog.",
                "Declare the table in the catalog or remove it from the RLS manifest.",
            )
        )
    return findings


def export_pse_summary(catalog: DataCatalog) -> dict[str, Any]:
    """Plain JSON summary of datasets, fields, legal bases and external flows."""
    datasets = []
    bases: set[str] = set()
    for ds in sorted(catalog.datasets, key=lambda d: (d.schema_name, d.table)):
        fields = []
        for col in ds.column_list:
            field: dict[str, Any] = {
                "name": col.name,
                "sensitivity": col.sensitivity,
                "semantics": col.semantics,
            }
            if col.legal_basis is not None:
                field["legal_basis"] = col.legal_basis
                bases.add(col.legal_basis)
            if col.purpose is not None:
                field["purpose"] = col.purpose
            if col.retention_ref is not None:
                field["retention_ref"] = col.retention_ref
            fields.append(field)
        datasets.append(
            {
                "dataset": ds.qualified,
                "storage_layer": ds.storage_layer,
                "rls_classification": ds.rls_classification,
                "fields": fields,
            }
        )
    flows = [
        {
            "flow_id": f.flow_id,
            "partner_ref": f.partner_ref,
            "direction": f.direction,
            "dataset": f.dataset,
            "columns": sorted(f.columns),
            "carries_personal_data": f.carries_personal_data,
            "dpa_status": f.dpa_status,
        }
        for f in sorted(catalog.external_flows, key=lambda f: f.flow_id)
    ]
    return {
        "catalog_id": catalog.catalog_id,
        "datasets": datasets,
        "legal_bases": sorted(bases),
        "external_flows": flows,
    }
