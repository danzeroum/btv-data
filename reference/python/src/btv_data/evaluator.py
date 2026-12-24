"""Pure evaluation of a catalog against BTV-DATA-STD-001. No database access happens here."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from btv_data.bridges import check_rls_sync
from btv_data.canonical import sha256_hex
from btv_data.models import (
    DataAuditReport,
    DatabaseSchemaSnapshot,
    DataCatalog,
    DataFinding,
    LedgerTarget,
    MetricCatalog,
)

SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
FLOAT_TYPE_NAMES = frozenset({"float4", "float8"})
FLOAT_FORMATTED = frozenset({"real", "double precision"})
PERSONAL = frozenset({"pii", "sensitive_pii"})
PROTECTED = frozenset({"pii", "sensitive_pii", "secret"})
SENSITIVE_JUSTIFICATION_MIN = 30


def parse_utc(value: str | datetime) -> datetime:
    """Parse an RFC 3339 UTC string or an aware datetime into an aware UTC datetime."""
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return parsed.astimezone(UTC)


def _safe_target(target: str) -> str:
    parts = []
    for part in target.split("."):
        clean = re.sub(r"[^a-z0-9_]", "_", part.lower())
        if not clean or not re.match(r"[a-z_]", clean[0]):
            clean = "_" + clean
        parts.append(clean[:63])
    return ".".join(parts[:3])


def _finding(code: str, severity: str, target: str, message: str, remediation: str) -> DataFinding:
    return DataFinding(
        code=code,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        target=_safe_target(target),
        message=message,
        remediation=remediation,
    )


def _catalog_findings(catalog: DataCatalog, as_of: datetime) -> list[DataFinding]:
    out: list[DataFinding] = []
    for ds in catalog.datasets:
        if ds.rls_classification == "explicitly_exempt" and not ds.exempt_reason:
            out.append(
                _finding(
                    "EXEMPT_REASON_MISMATCH",
                    "high",
                    ds.qualified,
                    "Exempt dataset has no exempt_reason.",
                    "Declare exempt_reason or classify the dataset for row level security.",
                )
            )
        ids = ds.identities
        if ids and ids.public_handle in (ids.internal_key, ids.external_ref):
            out.append(
                _finding(
                    "IDENTITY_COLLISION",
                    "high",
                    ds.qualified,
                    "The public handle collides with an internal or external identity.",
                    "Use a separate column for the public handle.",
                )
            )
        for col in ds.column_list:
            target = f"{ds.qualified}.{col.name}"
            if col.sensitivity in PERSONAL:
                missing = not (
                    col.purpose
                    and col.legal_basis
                    and col.legal_basis_justification
                    and col.retention_ref
                )
                weak = (
                    col.sensitivity == "sensitive_pii"
                    and len(col.legal_basis_justification or "") < SENSITIVE_JUSTIFICATION_MIN
                )
                if missing or weak:
                    out.append(
                        _finding(
                            "PII_WITHOUT_GOVERNANCE",
                            "high",
                            target,
                            "Personal data column lacks purpose, basis, justification, retention.",
                            "Declare purpose, legal_basis, justification and retention_ref.",
                        )
                    )
            if col.sensitivity == "sensitive_pii" and not col.safeguard:
                out.append(
                    _finding(
                        "SENSITIVE_PII_WITHOUT_SAFEGUARD",
                        "critical",
                        target,
                        "Sensitive personal data column declares no safeguard.",
                        "Declare at least one safeguard and apply it in the database.",
                    )
                )
            if ds.storage_layer == "audit_append_only" and col.sensitivity in PROTECTED:
                out.append(
                    _finding(
                        "PII_IN_APPEND_ONLY_LAYER",
                        "critical",
                        target,
                        "Personal or secret column is stored in an append-only audit layer.",
                        "Store an opaque reference instead of the value in the audit layer.",
                    )
                )
    for flow in catalog.external_flows:
        if flow.carries_personal_data and flow.dpa_status in ("pending", "not_applicable"):
            out.append(
                _finding(
                    "EXTERNAL_PROCESSOR_DPA_GAP",
                    "high",
                    flow.flow_id,
                    "Flow carries personal data but its DPA status is not signed.",
                    "Record a signed DPA status or a dated risk acceptance for the flow.",
                )
            )
        if flow.dpa_status == "risk_accepted" and (
            flow.review_due_at is None or parse_utc(flow.review_due_at) < as_of
        ):
            out.append(
                _finding(
                    "RISK_ACCEPTANCE_EXPIRED",
                    "high",
                    flow.flow_id,
                    "Risk acceptance has no review date or its review date has passed.",
                    "Review the risk acceptance and set a future review_due_at.",
                )
            )
    return out


def _database_findings(catalog: DataCatalog, snapshot: DatabaseSchemaSnapshot) -> list[DataFinding]:
    out: list[DataFinding] = []
    managed = set(catalog.managed_schemas)
    db_tables = {(t.schema_name, t.name): t for t in snapshot.tables if t.schema_name in managed}
    declared = {(d.schema_name, d.table): d for d in catalog.datasets}
    for key in sorted(set(db_tables) - set(declared)):
        out.append(
            _finding(
                "UNCLASSIFIED_TABLE",
                "high",
                f"{key[0]}.{key[1]}",
                "Table exists in a managed schema but is not declared in the catalog.",
                "Declare the table in the catalog or remove it from the managed schema.",
            )
        )
    for key in sorted(set(declared) - set(db_tables)):
        out.append(
            _finding(
                "PHANTOM_CATALOG_TABLE",
                "high",
                f"{key[0]}.{key[1]}",
                "Catalog table does not exist in the database.",
                "Remove the table from the catalog or create it through a migration.",
            )
        )
    for key in sorted(set(declared) & set(db_tables)):
        ds, table = declared[key], db_tables[key]
        if ds.rls_classification == "explicitly_exempt":
            continue
        db_cols = {c.name: c for c in table.columns}
        cat_cols = {c.name: c for c in ds.column_list}
        for name in sorted(set(db_cols) - set(cat_cols)):
            out.append(
                _finding(
                    "UNCLASSIFIED_COLUMN",
                    "high",
                    f"{ds.qualified}.{name}",
                    "Column exists in the database but is not declared in the catalog.",
                    "Declare the column with sensitivity and semantics.",
                )
            )
        for name in sorted(set(cat_cols) - set(db_cols)):
            out.append(
                _finding(
                    "PHANTOM_CATALOG_COLUMN",
                    "high",
                    f"{ds.qualified}.{name}",
                    "Catalog column does not exist in the database.",
                    "Remove the column from the catalog or add it through a migration.",
                )
            )
        for name in sorted(set(cat_cols) & set(db_cols)):
            col, db = cat_cols[name], db_cols[name]
            target = f"{ds.qualified}.{name}"
            if col.semantics == "money_minor_unit" and (
                db.type_name in FLOAT_TYPE_NAMES or db.formatted_type in FLOAT_FORMATTED
            ):
                out.append(
                    _finding(
                        "FLOAT_MONEY_DETECTED",
                        "high",
                        target,
                        "Money column uses a floating-point physical type.",
                        "Use bigint and store amounts in minor units.",
                    )
                )
            if col.semantics == "utc_timestamp" and db.type_name != "timestamptz":
                out.append(
                    _finding(
                        "NAIVE_TIMESTAMP_DETECTED",
                        "high",
                        target,
                        "UTC timestamp column is not timestamp with time zone.",
                        "Change the physical type to timestamptz.",
                    )
                )
            if col.nullable == db.not_null:
                out.append(
                    _finding(
                        "NULLABILITY_MISMATCH",
                        "medium",
                        target,
                        "Declared nullability differs from the NOT NULL state in the database.",
                        "Align the catalog nullable flag with the database constraint.",
                    )
                )
    return out


def _metric_findings(catalog: DataCatalog, metrics: MetricCatalog) -> list[DataFinding]:
    out: list[DataFinding] = []
    known = {d.qualified for d in catalog.datasets}
    for metric in metrics.metrics:
        for source in metric.source_datasets:
            if source not in known:
                out.append(
                    _finding(
                        "METRIC_UNKNOWN_DATASET",
                        "high",
                        metric.metric_id,
                        "Metric references a dataset that is not in the catalog.",
                        "Declare the dataset in the catalog or correct the metric source.",
                    )
                )
                break
        window = metric.time_bound_window
        if parse_utc(window.ends_at) <= parse_utc(window.starts_at):
            out.append(
                _finding(
                    "METRIC_NOT_SMART",
                    "medium",
                    metric.metric_id,
                    "Metric time window ends before it starts.",
                    "Set a time window whose end is later than its start.",
                )
            )
    return out


def evaluate_catalog(
    catalog: DataCatalog,
    *,
    db_snapshot: DatabaseSchemaSnapshot | None = None,
    metrics: MetricCatalog | None = None,
    rls_manifest_dict: dict[str, Any] | None = None,
    as_of: str | datetime | None = None,
) -> DataAuditReport:
    """Evaluate a catalog and return a Zero-PII audit report."""
    moment = parse_utc(as_of) if as_of is not None else datetime.now(UTC)
    findings = _catalog_findings(catalog, moment)
    limitations = ["Declared DPA status is not verified against any agreement."]
    if db_snapshot is not None:
        findings += _database_findings(catalog, db_snapshot)
        managed = set(catalog.managed_schemas)
        tables = [t for t in db_snapshot.tables if t.schema_name in managed]
        tables_inspected = len(tables)
        columns_inspected = sum(len(t.columns) for t in tables)
    else:
        limitations.append("No database snapshot was supplied; only catalog checks were run.")
        tables_inspected = len(catalog.datasets)
        columns_inspected = sum(len(d.column_list) for d in catalog.datasets)
    if rls_manifest_dict is not None:
        findings += check_rls_sync(catalog, rls_manifest_dict)
    else:
        limitations.append("No RLS manifest was supplied; the RLS bridge was not checked.")
    if metrics is not None:
        findings += _metric_findings(catalog, metrics)
    else:
        limitations.append("No metric catalog was supplied; metrics were not checked.")
    findings.sort(key=lambda f: (SEVERITY_RANK[f.severity], f.code, f.target))
    critical_or_high = sum(1 for f in findings if f.severity in ("critical", "high"))
    return DataAuditReport(
        catalog_id=catalog.catalog_id,
        catalog_hash=sha256_hex(catalog.to_dict()),
        verdict="fail" if critical_or_high else "pass",
        checked_at=moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        tables_inspected=tables_inspected,
        columns_inspected=columns_inspected,
        findings_count=len(findings),
        critical_or_high_count=critical_or_high,
        db_inspected=db_snapshot is not None,
        rls_bridge_checked=rls_manifest_dict is not None,
        metrics_checked=metrics is not None,
        limitations=tuple(limitations),
        findings=tuple(findings),
        ledger_target=LedgerTarget(),
    )
