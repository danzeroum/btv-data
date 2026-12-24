# Provenance and decisions

All content in this repository is synthetic. Examples use names such as `app`, `items`, `contacts`, `audit_events` and `partner_messaging_api`. No real client, tenant, hostname, address or credential appears anywhere.

## Provenance

`btv-data` is the seventh pillar of the Build to Value suite. It follows the layout and conventions of its sibling pillars: a draft standard, strict JSON Schemas, synthetic examples, a parity validator, a pure Python reference package and CI. It reads sibling contracts as references only and imports no sibling code.

## Closed decisions

- D1: The catalog is closed. Every table and column in a managed schema must be declared, and every declaration must exist.
- D2: Sensitivity is a closed taxonomy of six classes. `sensitive_pii` requires a non-empty `safeguard`.
- D3: `pii` and `sensitive_pii` require purpose, legal basis, justification and `retention_ref`. The legal basis set is closed to seven values.
- D4: Semantics are a closed set of fifteen values. Money has no floating-point physical type. UTC timestamps use `timestamptz`. Nullability is checked against `NOT NULL`.
- D5: Identities are split into `internal_key`, `external_ref` and `public_handle`. Collisions are findings.
- D6: Datasets declare a storage layer and an RLS classification. Personal or secret columns are forbidden in `audit_append_only`.
- D7: External flows declare a DPA status. A dated risk acceptance is required for `risk_accepted` and expires.
- D8: Metrics are SMART contracts with integer targets.
- D9: The auditor reads catalog metadata only, in a read-only session, and never reads business rows.
- D10: Canonical JSON rejects `float`. `catalog_hash` is SHA-256 over canonical bytes.
- D11: The RLS bridge is JSON only and matches `btv.rls.manifest.v1` of `btv-rls-kit` `v0.1.2`, including `context_function`.
- D12: The ledger bridge is a `ledger_target` with `source_pillar` `host`, `actor_kind` `system` and `subsystem` `btv-data`. Metadata sent to the ledger has at most 31 keys and never the key `subsystem`.
- D13: The schema requires `time_bound_window` on every metric. An absent window is rejected by the schema. An inconsistent window (end not after start) yields `METRIC_NOT_SMART`.
- D14: The only runtime dependency is `pydantic>=2,<3`. `psycopg` is an optional extra and is imported lazily.
- D15: Claims are technical only. The package makes no legal, LGPD, ISO or DPA approval claim.
- D16: The database DSN is read only from the environment variable named by `--dsn-env`. There is no option that takes a DSN value, so a credential never appears in a process listing or a shell history.
- D17: The command line parsers disable `argparse` option abbreviations. Otherwise a mistyped `--dsn` would be accepted as `--dsn-env` and treat a DSN as a variable name.

## Open decisions

- O1: A direct exporter to a `pse-suite` style `catalog.yaml`. Stage 3 ships a plain JSON summary instead, to keep the runtime free of a YAML dependency.
- O2: A dedicated `source_pillar` value for this pillar in `btv-ledger`. Until then the ledger target uses `host` plus `subsystem`.
- O3: How `retention_ref` is resolved once `btv-retention` exists.
- O4: How metric contracts are consumed by `btv-meter`, including how a time window rolls forward.
