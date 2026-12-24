from __future__ import annotations

import re
from pathlib import Path

import pytest

from btv_data.auditor import COLUMNS_SQL, CONSTRAINTS_SQL, TABLES_SQL

SQL_DIR = Path(__file__).resolve().parents[3] / "sql" / "introspection"
QUERIES = {
    "tables.sql": TABLES_SQL,
    "columns.sql": COLUMNS_SQL,
    "constraints.sql": CONSTRAINTS_SQL,
}
FORBIDDEN = re.compile(
    r"\b(insert|update|delete|create|drop|alter|truncate|grant|revoke|copy|call|do)\b",
    re.IGNORECASE,
)
SOURCES = re.compile(r"\b(?:from|join)\s+(?!lateral\b)(\w+)", re.IGNORECASE)


def normalized(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.parametrize("name", sorted(QUERIES))
def test_sql_file_matches_the_embedded_query(name):
    text = (SQL_DIR / name).read_text(encoding="utf-8")
    assert normalized(text) == normalized(QUERIES[name])


@pytest.mark.parametrize("name", sorted(QUERIES))
def test_queries_are_read_only_and_touch_only_catalog_tables(name):
    text = (SQL_DIR / name).read_text(encoding="utf-8")
    assert not FORBIDDEN.search(text)
    sources = SOURCES.findall(text)
    assert sources
    assert all(source.startswith("pg_") for source in sources)


def test_there_are_exactly_three_introspection_queries():
    assert sorted(p.name for p in SQL_DIR.glob("*.sql")) == sorted(QUERIES)
