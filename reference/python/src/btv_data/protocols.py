"""Structural protocols for database inspection and report sinks."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from btv_data.models import DataAuditReport, DatabaseSchemaSnapshot


@runtime_checkable
class SchemaInspector(Protocol):
    """Reads catalog metadata of the managed schemas. Never reads business rows."""

    def inspect(self, managed_schemas: Sequence[str]) -> DatabaseSchemaSnapshot: ...


@runtime_checkable
class AuditSink(Protocol):
    """Receives an audit report, for example to append it to a ledger."""

    def emit(self, report: DataAuditReport) -> None: ...
