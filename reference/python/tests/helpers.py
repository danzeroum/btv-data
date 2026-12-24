"""Shared helpers for tests: example loading, catalog mutation and synthetic snapshots."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from btv_data.models import DatabaseSchemaSnapshot, DataCatalog, MetricCatalog

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "examples"
SCHEMAS = ROOT / "schemas"
CONTRACTS = Path(__file__).resolve().parent / "contracts"
AS_OF = "2027-01-15T12:00:00Z"

TYPES = {
    "internal_pk": ("int8", "bigint"),
    "opaque_id": ("text", "text"),
    "external_ref": ("text", "text"),
    "money_minor_unit": ("int8", "bigint"),
    "utc_timestamp": ("timestamptz", "timestamp with time zone"),
    "civil_date": ("date", "date"),
    "closed_enum": ("text", "text"),
    "text_sanitized": ("text", "text"),
    "free_text": ("text", "text"),
    "boolean_flag": ("bool", "boolean"),
    "count_integer": ("int8", "bigint"),
    "policy_code": ("text", "text"),
    "secret_ciphertext": ("bytea", "bytea"),
    "json_structured": ("jsonb", "jsonb"),
    "other": ("text", "text"),
}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def raw_catalog() -> dict[str, Any]:
    return copy.deepcopy(load_json(EXAMPLES / "catalog.full.json"))


def raw_metrics() -> dict[str, Any]:
    return copy.deepcopy(load_json(EXAMPLES / "metric.smart.json"))


def base_catalog() -> DataCatalog:
    return DataCatalog.model_validate(raw_catalog())


def base_metrics() -> MetricCatalog:
    return MetricCatalog.model_validate(raw_metrics())


def mutated_catalog(change: Callable[[dict[str, Any]], None]) -> DataCatalog:
    raw = raw_catalog()
    change(raw)
    return DataCatalog.model_validate(raw)


def mutated_metrics(change: Callable[[dict[str, Any]], None]) -> MetricCatalog:
    raw = raw_metrics()
    change(raw)
    return MetricCatalog.model_validate(raw)


def find_dataset(raw: dict[str, Any], table: str) -> dict[str, Any]:
    return next(d for d in raw["datasets"] if d["table"] == table)


def find_column(raw: dict[str, Any], table: str, name: str) -> dict[str, Any]:
    return next(c for c in find_dataset(raw, table)["columns"] if c["name"] == name)


def snapshot_dict(catalog: DataCatalog) -> dict[str, Any]:
    tables = []
    for ds in catalog.datasets:
        if ds.rls_classification == "explicitly_exempt":
            cols = [
                {
                    "name": "version_num",
                    "type_name": "text",
                    "formatted_type": "text",
                    "not_null": True,
                }
            ]
        else:
            cols = [
                {
                    "name": c.name,
                    "type_name": TYPES[c.semantics][0],
                    "formatted_type": TYPES[c.semantics][1],
                    "not_null": not c.nullable,
                }
                for c in ds.column_list
            ]
        tables.append({"schema_name": ds.schema_name, "name": ds.table, "columns": cols})
    return {"tables": tables}


def snapshot_from(raw: dict[str, Any]) -> DatabaseSchemaSnapshot:
    return DatabaseSchemaSnapshot.model_validate(raw)


def snapshot_table(raw: dict[str, Any], table: str) -> dict[str, Any]:
    return next(t for t in raw["tables"] if t["name"] == table)


def snapshot_column(raw: dict[str, Any], table: str, name: str) -> dict[str, Any]:
    return next(c for c in snapshot_table(raw, table)["columns"] if c["name"] == name)
