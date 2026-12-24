# btv-data

Data governance grammar for the Build to Value (BTV) suite. Draft standard `BTV-DATA-STD-001`, version `0.1.0`. No tag yet.

## Purpose

`btv-data` is a verifiable grammar for data. A declarative catalog states every dataset and column that a system owns, how sensitive each column is, why personal data is processed, which layer stores it, and which external parties receive it. The package then checks that this catalog and a real PostgreSQL 16 database agree.

The analogy is a building floor plan. The catalog is the plan, the database is the building, and the auditor walks the building and reports every wall that is not on the plan, and every wall on the plan that does not exist.

What it provides:

- A closed grammar (rules D1-D8) for datasets, columns, sensitivity, legal basis, semantics, identities, storage layers, external flows and SMART metrics.
- Four JSON Schemas (Draft 2020-12): catalog, metric, finding, audit.
- Drift control between the declarative catalog and a live PostgreSQL 16 schema, using catalog metadata only.
- A contract-only bridge to `btv-rls-kit` (`v0.1.2`): export and check of an RLS manifest.
- A contract-only bridge to `btv-ledger` (`v0.1.1`): audit reports carry a `ledger_target` that a host can append as an entry.
- A simple JSON summary that a `pse-suite` style catalog can consume.
- Declarative hooks for future `btv-retention` (`retention_ref`) and `btv-meter` (SMART metrics).

## What `btv-data` is NOT

- Not an ORM.
- Not a migration tool. It never executes DDL or DML.
- Not an ETL engine. Data movement belongs to `btv-sync`.
- Not a disposal or retention engine. Discarding data belongs to a future `btv-retention`.
- Not a BI dashboard.
- Not a visual review of UX or interface navigation.
- Not agile management (OKR, WIP, lead time, Monte Carlo).
- Not a legal certification. It gives a technical verification of catalog, schema and contracts only. It does not confirm LGPD, ISO or any other certification, and it does not approve a data processing agreement (DPA).

## Safety model

- The PostgreSQL auditor reads catalog metadata only (`pg_class`, `pg_namespace`, `pg_attribute`, `pg_type`, `pg_constraint`) in a read-only session. It never selects rows from business tables.
- Findings are Zero-PII: a target is a `schema.table`, `schema.table.column`, a flow id or a metric id.
- Canonical serialization rejects `float`, including `NaN` and `Inf`.
- The only runtime dependency is `pydantic>=2,<3`. `psycopg` is an optional extra.
- No code is imported from other BTV pillars. Interoperation is by JSON contracts.

## Target layout

```text
btv-data/
  README.md
  AGENTS.md
  llms.txt
  LICENSE
  spec/
    BTV-DATA-STD-001.md
    HOST-OPERATIONS-CHECKLIST.md
  schemas/
    btv.data.catalog.v1.schema.json
    btv.data.metric.v1.schema.json
    btv.data.finding.v1.schema.json
    btv.data.audit.v1.schema.json
  examples/
    invalid/
  scripts/
    validate_examples.py
  docs/
    PROVENANCE_AND_DECISIONS.md
    agent-integration-playbook.md
  sql/
    introspection/
  reference/python/
    pyproject.toml
    src/btv_data/
    tests/
  .github/workflows/ci.yml
```

## Status

Stage 1 (this document set) defines the standard. Schemas, the Python package and the PostgreSQL auditor arrive in later stacked pull requests.
