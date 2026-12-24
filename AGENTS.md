# AGENTS.md

Rules for agents working in this repository. The normative source is `spec/BTV-DATA-STD-001.md`.

## MUST

- Use `pydantic>=2,<3` as the only runtime dependency. `psycopg` lives only in the `postgres` extra and is imported lazily. `pytest`, `ruff` and `jsonschema` live only in the `dev` extra.
- Keep the PostgreSQL auditor strictly read-only: open sessions with `default_transaction_read_only=on`, read only catalog metadata (`pg_class`, `pg_namespace`, `pg_attribute`, `pg_type`, `pg_constraint`) and never read rows of business tables.
- Pass the database DSN through an environment variable, never as a command-line argument.
- Reject `float` in money, targets and canonical serialization (including `NaN` and `Inf`). Use integers. Keep `bool` distinct from `int`.
- Serialize canonically: recursively sorted keys, Unicode NFC, compact separators, UTF-8.
- Keep the standard, the schemas and the models in strict parity: a change to one is a change to the others in the same pull request.
- Keep findings and reports Zero-PII: targets are `schema.table`, `schema.table.column`, a flow id or a metric id.
- Keep `metadata` sent to `btv-ledger` at 31 keys or fewer and never use the key `subsystem`, so the ledger limit of 32 keys holds after injecting `subsystem`.
- Validate every identifier against `^[a-z_][a-z0-9_]{0,62}$` before it reaches any generated output.
- Report what could not be checked in `limitations[]`. Never claim a database inspection that did not happen.
- Write all files in English, concise, with no placeholders.
- Use only synthetic examples (`app`, `items`, `contacts`, `audit_events`, `partner_messaging_api`).
- State only technical verification claims for the inspected scope, and declare what is out of scope.

## MUST NOT

- Import code from `btv_rls_kit`, `btv_ledger`, `btv_sync`, `btv_guard`, `btv_qr` or any other pillar. Interoperate only through JSON contracts.
- Execute DDL or DML against an audited database.
- Select rows from business tables.
- Claim legal, LGPD, ISO or any other certification, or approval of a DPA.
- Include real client or tenant names, slugs, hostnames, IP addresses or credentials.
- Commit `build/`, `dist/`, `.venv/`, `.pytest_cache/` or `*.egg-info`.
- Merge pull requests, create tags, create releases or change repository visibility without an explicit owner decision.

## Workflow

One stage per pull request, stacked in order. Open the pull request without merging and wait for green CI.
