"""Read-only PostgreSQL schema inspector and database audit entrypoint.

Only catalog metadata is read (pg_class, pg_namespace, pg_attribute, pg_type, pg_constraint).
Rows of business tables are never selected. The psycopg driver is imported lazily.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from btv_data.evaluator import evaluate_catalog
from btv_data.models import (
    DataAuditReport,
    DatabaseSchemaSnapshot,
    DataCatalog,
    DbColumnSnapshot,
    DbConstraintSnapshot,
    DbTableSnapshot,
    MetricCatalog,
)

IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

TABLES_SQL = """
SELECT n.nspname::text AS schema_name, c.relname::text AS table_name
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p')
  AND n.nspname = ANY(%(schemas)s)
ORDER BY n.nspname, c.relname
"""

COLUMNS_SQL = """
SELECT n.nspname::text AS schema_name,
       c.relname::text AS table_name,
       a.attname::text AS column_name,
       t.typname::text AS type_name,
       format_type(a.atttypid, a.atttypmod) AS formatted_type,
       NOT a.attnotnull AS is_nullable
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_type t ON t.oid = a.atttypid
WHERE c.relkind IN ('r', 'p')
  AND a.attnum > 0
  AND NOT a.attisdropped
  AND n.nspname = ANY(%(schemas)s)
ORDER BY n.nspname, c.relname, a.attnum
"""

CONSTRAINTS_SQL = """
SELECT n.nspname::text AS schema_name,
       c.relname::text AS table_name,
       con.conname::text AS constraint_name,
       con.contype::text AS kind,
       array_agg(a.attname::text ORDER BY k.ord) AS column_names
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
CROSS JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord)
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.attnum
WHERE con.contype IN ('p', 'u')
  AND n.nspname = ANY(%(schemas)s)
GROUP BY n.nspname, c.relname, con.conname, con.contype
ORDER BY n.nspname, c.relname, con.conname
"""


class AuditorError(RuntimeError):
    """Raised when the database cannot be inspected."""


def open_readonly_connection(dsn: str) -> Any:
    """Open an autocommit connection whose sessions are read-only by default."""
    try:
        import psycopg
    except ImportError as exc:
        raise AuditorError("psycopg is required; install btv-data[postgres]") from exc
    try:
        conn = psycopg.connect(dsn, options="-c default_transaction_read_only=on", autocommit=True)
        conn.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
    except psycopg.Error as exc:
        raise AuditorError(f"database connection failed ({type(exc).__name__})") from exc
    return conn


class PgSchemaInspector:
    """Reads catalog metadata of the managed schemas. Never reads business rows."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def inspect(self, managed_schemas: Sequence[str]) -> DatabaseSchemaSnapshot:
        schemas = list(managed_schemas)
        for name in schemas:
            if not IDENTIFIER_RE.match(name):
                raise AuditorError("invalid schema identifier")
        params = {"schemas": schemas}
        conn = open_readonly_connection(self._dsn)
        try:
            with conn.cursor() as cur:
                cur.execute(TABLES_SQL, params)
                table_rows = cur.fetchall()
                cur.execute(COLUMNS_SQL, params)
                column_rows = cur.fetchall()
                cur.execute(CONSTRAINTS_SQL, params)
                constraint_rows = cur.fetchall()
        finally:
            conn.close()
        columns: dict[tuple[str, str], list[DbColumnSnapshot]] = {}
        for schema, table, name, type_name, formatted, nullable in column_rows:
            columns.setdefault((schema, table), []).append(
                DbColumnSnapshot(
                    name=name,
                    type_name=type_name,
                    formatted_type=formatted,
                    not_null=not nullable,
                )
            )
        constraints: dict[tuple[str, str], list[DbConstraintSnapshot]] = {}
        for schema, table, name, kind, cols in constraint_rows:
            constraints.setdefault((schema, table), []).append(
                DbConstraintSnapshot(name=name, kind=kind, columns=tuple(cols))
            )
        tables = tuple(
            DbTableSnapshot(
                schema_name=schema,
                name=table,
                columns=tuple(columns.get((schema, table), ())),
                constraints=tuple(constraints.get((schema, table), ())),
            )
            for schema, table in table_rows
        )
        return DatabaseSchemaSnapshot(tables=tables)


def audit_database(
    dsn: str,
    catalog: DataCatalog,
    *,
    metrics: MetricCatalog | None = None,
    rls_manifest_dict: dict[str, Any] | None = None,
    as_of: str | datetime | None = None,
) -> DataAuditReport:
    """Inspect the database catalog metadata and evaluate it against the data catalog."""
    snapshot = PgSchemaInspector(dsn).inspect(catalog.managed_schemas)
    return evaluate_catalog(
        catalog,
        db_snapshot=snapshot,
        metrics=metrics,
        rls_manifest_dict=rls_manifest_dict,
        as_of=as_of,
    )
