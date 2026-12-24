"""Strict Pydantic v2 mirror of the btv-data JSON Schemas and database snapshot models.

Structural rules (types, patterns, closed enums) are enforced here. Conditional governance rules
(for example a missing legal basis) are reported as findings by the evaluator, not as exceptions.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints

IDENTIFIER_PATTERN = r"^[a-z_][a-z0-9_]{0,62}$"
UTC_PATTERN = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z$"

Identifier = Annotated[str, StringConstraints(pattern=IDENTIFIER_PATTERN)]
CatalogId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.-]{0,63}$")]
OpaqueRef = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.:/-]{0,95}$")]
QualifiedName = Annotated[
    str, StringConstraints(pattern=r"^[a-z_][a-z0-9_]{0,62}\.[a-z_][a-z0-9_]{0,62}$")
]
UtcTimestamp = Annotated[str, StringConstraints(pattern=UTC_PATTERN)]
Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
FindingTarget = Annotated[
    str, StringConstraints(pattern=r"^[a-z_][a-z0-9_]{0,62}(\.[a-z_][a-z0-9_]{0,62}){0,2}$")
]

Sensitivity = Literal["public", "internal", "restricted", "pii", "sensitive_pii", "secret"]
Semantics = Literal[
    "opaque_id",
    "internal_pk",
    "external_ref",
    "money_minor_unit",
    "utc_timestamp",
    "civil_date",
    "closed_enum",
    "text_sanitized",
    "free_text",
    "boolean_flag",
    "count_integer",
    "policy_code",
    "secret_ciphertext",
    "json_structured",
    "other",
]
NullPolicy = Literal["honest_null", "forbidden", "explicit_sentinel_disallowed"]
LegalBasis = Literal[
    "consent",
    "legal_obligation",
    "contract_execution",
    "legitimate_interest",
    "credit_protection",
    "health_protection",
    "public_policy",
]
Safeguard = Literal[
    "encryption_at_rest",
    "segregated_access",
    "strict_minimization",
    "pseudonymization",
    "access_logging",
]
StorageLayer = Literal["ephemeral", "app_hot", "audit_append_only", "cold_worm"]
RlsClassification = Literal[
    "tenant_scoped", "tenant_append_only", "global_reference", "explicitly_exempt"
]
Direction = Literal["inbound", "outbound", "bidirectional"]
DpaStatus = Literal["signed", "pending", "not_applicable", "risk_accepted"]
MetricKind = Literal["effectiveness", "efficiency"]
TargetOperator = Literal["gte", "lte", "eq"]
ReviewCadence = Literal["daily", "weekly", "monthly", "quarterly"]
Severity = Literal["critical", "high", "medium", "low", "info"]
FindingCode = Literal[
    "UNCLASSIFIED_TABLE",
    "UNCLASSIFIED_COLUMN",
    "PHANTOM_CATALOG_TABLE",
    "PHANTOM_CATALOG_COLUMN",
    "PII_WITHOUT_GOVERNANCE",
    "SENSITIVE_PII_WITHOUT_SAFEGUARD",
    "PII_IN_APPEND_ONLY_LAYER",
    "FLOAT_MONEY_DETECTED",
    "NAIVE_TIMESTAMP_DETECTED",
    "NULLABILITY_MISMATCH",
    "IDENTITY_COLLISION",
    "EXTERNAL_PROCESSOR_DPA_GAP",
    "RISK_ACCEPTANCE_EXPIRED",
    "RLS_CLASSIFICATION_DRIFT",
    "TABLE_MISSING_IN_RLS_MANIFEST",
    "EXEMPT_REASON_MISMATCH",
    "METRIC_NOT_SMART",
    "METRIC_UNKNOWN_DATASET",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


class DataColumn(_Strict):
    name: Identifier
    sensitivity: Sensitivity
    semantics: Semantics
    nullable: StrictBool
    null_policy: NullPolicy
    source_ref: OpaqueRef | None = None
    public_label: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")] | None = None
    purpose: Annotated[str, StringConstraints(min_length=3, max_length=200)] | None = None
    legal_basis: LegalBasis | None = None
    legal_basis_justification: (
        Annotated[str, StringConstraints(min_length=10, max_length=500)] | None
    ) = None
    retention_ref: OpaqueRef | None = None
    safeguard: tuple[Safeguard, ...] | None = None


class Identities(_Strict):
    internal_key: Identifier
    external_ref: Identifier
    public_handle: Identifier


class Dataset(_Strict):
    schema_name: Identifier = Field(alias="schema")
    table: Identifier
    storage_layer: StorageLayer
    rls_classification: RlsClassification
    tenant_column: Identifier | None = None
    exempt_reason: Annotated[str, StringConstraints(min_length=10, max_length=500)] | None = None
    identities: Identities | None = None
    columns: tuple[DataColumn, ...] | None = None

    @property
    def column_list(self) -> tuple[DataColumn, ...]:
        return self.columns or ()

    @property
    def qualified(self) -> str:
        return f"{self.schema_name}.{self.table}"


class ExternalFlow(_Strict):
    flow_id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    partner_ref: OpaqueRef
    direction: Direction
    dataset: QualifiedName
    columns: tuple[Identifier, ...]
    carries_personal_data: StrictBool
    dpa_status: DpaStatus
    review_due_at: UtcTimestamp | None = None


class DataCatalog(_Strict):
    schema_version: Literal["btv.data.catalog.v1"]
    catalog_id: CatalogId
    managed_schemas: tuple[Identifier, ...]
    datasets: tuple[Dataset, ...]
    external_flows: tuple[ExternalFlow, ...] = ()


class TimeBoundWindow(_Strict):
    starts_at: UtcTimestamp
    ends_at: UtcTimestamp


class Metric(_Strict):
    metric_id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    business_question: Annotated[str, StringConstraints(min_length=10, max_length=300)]
    metric_kind: MetricKind
    formula: Annotated[str, StringConstraints(min_length=3, max_length=300)]
    source_datasets: tuple[QualifiedName, ...]
    unit: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
    target_value: StrictInt
    target_operator: TargetOperator
    review_cadence: ReviewCadence
    time_bound_window: TimeBoundWindow
    okr_ref: OpaqueRef | None = None


class MetricCatalog(_Strict):
    schema_version: Literal["btv.data.metric.v1"]
    catalog_id: CatalogId
    metrics: tuple[Metric, ...]


class DataFinding(_Strict):
    schema_version: Literal["btv.data.finding.v1"] = "btv.data.finding.v1"
    code: FindingCode
    severity: Severity
    target: FindingTarget
    message: Annotated[str, StringConstraints(min_length=5, max_length=300)]
    remediation: Annotated[str, StringConstraints(min_length=5, max_length=500)]


class LedgerTarget(_Strict):
    source_pillar: Literal["host"] = "host"
    actor_kind: Literal["system"] = "system"
    subsystem: Literal["btv-data"] = "btv-data"


class DataAuditReport(_Strict):
    schema_version: Literal["btv.data.audit.v1"] = "btv.data.audit.v1"
    catalog_id: CatalogId
    catalog_hash: Sha256Hex
    verdict: Literal["pass", "fail"]
    checked_at: UtcTimestamp
    tables_inspected: Annotated[StrictInt, Field(ge=0)]
    columns_inspected: Annotated[StrictInt, Field(ge=0)]
    findings_count: Annotated[StrictInt, Field(ge=0)]
    critical_or_high_count: Annotated[StrictInt, Field(ge=0)]
    db_inspected: StrictBool
    rls_bridge_checked: StrictBool
    metrics_checked: StrictBool
    limitations: tuple[Annotated[str, StringConstraints(min_length=5, max_length=300)], ...]
    findings: tuple[DataFinding, ...]
    ledger_target: LedgerTarget = LedgerTarget()


class DbColumnSnapshot(_Strict):
    name: str
    type_name: str
    formatted_type: str
    not_null: StrictBool


class DbConstraintSnapshot(_Strict):
    name: str
    kind: Literal["p", "u"]
    columns: tuple[str, ...]


class DbTableSnapshot(_Strict):
    schema_name: str
    name: str
    columns: tuple[DbColumnSnapshot, ...]
    constraints: tuple[DbConstraintSnapshot, ...] = ()


class DatabaseSchemaSnapshot(_Strict):
    tables: tuple[DbTableSnapshot, ...]
