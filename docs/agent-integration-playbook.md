# Agent integration playbook

How a host application or an agent wires `btv-data` into its repository and pipeline. All names in this document are synthetic.

## 1. Install

```bash
pip install ./reference/python              # runtime only
pip install "./reference/python[postgres]"  # adds the read-only database auditor
```

The only runtime dependency is `pydantic>=2,<3`. The `psycopg` driver is imported lazily, so `import btv_data.auditor` works without it.

## 2. Write and validate the catalog

1. Declare every dataset and column of the managed schemas in a `btv.data.catalog.v1` document.
2. Run `btv-data validate --catalog catalog.json --json`. This needs no database.
3. Fix every finding of severity `critical` or `high`. They set the verdict to `fail`.

## 3. Audit a database

```bash
export BTV_DATA_DSN="<dsn kept in the environment>"
btv-data audit --catalog catalog.json --dsn-env BTV_DATA_DSN --json
```

- The DSN is read from the named environment variable only.
- The session is read-only (`default_transaction_read_only=on`). The auditor reads `pg_class`, `pg_namespace`, `pg_attribute`, `pg_type` and `pg_constraint`, and never selects business rows.
- Use a database role with catalog read access only. The auditor never needs write privileges.
- Exit codes: `0` pass, `1` fail, `2` usage, input or connection error.
- Read `limitations[]` in the report: it lists what was not checked, such as a missing RLS manifest or metric catalog.

## 4. RLS manifest bridge (`btv-rls-kit`)

The bridge is a JSON contract only. No code is shared between pillars.

```bash
btv-data export-rls-manifest --catalog catalog.json --manifest-id my_app \
  --guc app.tenant_id --tenant-id-type text --owner-role app_owner \
  --app-role app_user --context-function public.app_current_tenant --out rls.manifest.json
btv-data check-rls-sync --catalog catalog.json --rls-manifest rls.manifest.json
```

Pass `--rls-manifest` to `audit` to add classification drift and missing-table findings to the report. When `--context-function` is omitted, the default is `btv_rls.current_tenant_id`.

## 5. Hand the report to a ledger

Every audit report carries `ledger_target` (`source_pillar=host`, `actor_kind=system`, `subsystem=btv-data`). A host can append the report summary to `btv-ledger` through its own adapter.

- Keep `metadata` at 31 keys or fewer.
- Never put the key `subsystem` in `metadata`; the ledger injects it.
- Findings are Zero-PII: targets are `schema.table`, `schema.table.column`, a flow id or a metric id.

## 6. Run it in CI

1. Run `btv-data validate` on every pull request.
2. Run `btv-data audit` against an ephemeral PostgreSQL 16 database migrated from the same migrations as production.
3. Fail the job on exit code `1` or `2`.

## Scope

`btv-data` gives a technical verification of the catalog, the schema and the contracts. It does not execute DDL or DML, does not certify legal compliance, and does not approve a data processing agreement.
