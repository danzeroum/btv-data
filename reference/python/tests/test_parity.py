"""Parity between JSON Schemas, Pydantic models, the evaluator and the examples."""

from __future__ import annotations

import pytest
from helpers import AS_OF, EXAMPLES, SCHEMAS, base_catalog, load_json
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from btv_data.evaluator import evaluate_catalog
from btv_data.models import DataAuditReport, DataCatalog, DataFinding, MetricCatalog

MODELS = {
    "catalog": DataCatalog,
    "metric": MetricCatalog,
    "finding": DataFinding,
    "audit": DataAuditReport,
}
VALID = sorted(EXAMPLES.glob("*.json"))
INVALID = sorted((EXAMPLES / "invalid").glob("*.json"))

SCHEMA_REJECTED = {
    "audit.bad_hash.json",
    "audit.naive_timestamp.json",
    "catalog.exempt_without_reason.json",
    "catalog.extra_property.json",
    "catalog.pii_without_legal_basis.json",
    "catalog.risk_without_review_due.json",
    "catalog.sensitive_without_safeguard.json",
    "finding.unknown_code.json",
    "metric.missing_window.json",
}
MODEL_REJECTED = {
    "audit.bad_hash.json",
    "audit.naive_timestamp.json",
    "catalog.extra_property.json",
    "finding.unknown_code.json",
    "metric.float_target.json",
    "metric.missing_window.json",
}
EVALUATOR_FINDING = {
    "catalog.exempt_without_reason.json": "EXEMPT_REASON_MISMATCH",
    "catalog.identity_collision.json": "IDENTITY_COLLISION",
    "catalog.pii_without_legal_basis.json": "PII_WITHOUT_GOVERNANCE",
    "catalog.risk_without_review_due.json": "RISK_ACCEPTANCE_EXPIRED",
    "catalog.sensitive_without_safeguard.json": "SENSITIVE_PII_WITHOUT_SAFEGUARD",
    "metric.inverted_window.json": "METRIC_NOT_SMART",
}
VALIDATOR_ONLY = {
    "audit.counter_mismatch.json",
    "catalog.duplicate_column.json",
    "catalog.duplicate_table.json",
}


def validator(kind: str) -> Draft202012Validator:
    return Draft202012Validator(load_json(SCHEMAS / f"btv.data.{kind}.v1.schema.json"))


def kind_of(path) -> str:
    return path.name.split(".")[0]


def test_every_invalid_example_is_classified():
    classified = SCHEMA_REJECTED | MODEL_REJECTED | set(EVALUATOR_FINDING) | VALIDATOR_ONLY
    assert {p.name for p in INVALID} <= classified
    assert len(INVALID) >= 15


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.name)
def test_valid_example_matches_schema_and_model(path):
    kind = kind_of(path)
    raw = load_json(path)
    assert not list(validator(kind).iter_errors(raw))
    model = MODELS[kind].model_validate(raw)
    assert not list(validator(kind).iter_errors(model.to_dict()))


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.name)
def test_invalid_example_is_rejected_where_expected(path):
    kind = kind_of(path)
    raw = load_json(path)
    if path.name in SCHEMA_REJECTED:
        assert list(validator(kind).iter_errors(raw))
    if path.name in MODEL_REJECTED:
        with pytest.raises(ValidationError):
            MODELS[kind].model_validate(raw)
    code = EVALUATOR_FINDING.get(path.name)
    if code is None:
        return
    if kind == "catalog":
        report = evaluate_catalog(DataCatalog.model_validate(raw), as_of=AS_OF)
    else:
        report = evaluate_catalog(
            base_catalog(), metrics=MetricCatalog.model_validate(raw), as_of=AS_OF
        )
    assert code in {f.code for f in report.findings}


def test_finding_codes_match_between_schemas_and_model():
    from typing import get_args

    from btv_data.models import FindingCode

    finding = load_json(SCHEMAS / "btv.data.finding.v1.schema.json")
    audit = load_json(SCHEMAS / "btv.data.audit.v1.schema.json")
    codes = finding["properties"]["code"]["enum"]
    assert codes == audit["$defs"]["finding"]["properties"]["code"]["enum"]
    assert set(codes) == set(get_args(FindingCode))
    assert len(codes) == 18
