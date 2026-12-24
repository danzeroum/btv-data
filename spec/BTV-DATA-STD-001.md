# BTV-DATA-STD-001 - Data Governance Grammar

Status: Draft `0.1.0`.

This standard defines a closed, verifiable grammar for describing data in a system and for detecting drift between that description and a real PostgreSQL 16 database. It gives a technical verification of catalog, schema and contracts. It does not confer legal certification, LGPD compliance, ISO conformity or approval of a data processing agreement (DPA).

## Terms

The words MUST, MUST NOT and SHOULD are used as in RFC 2119. A catalog is a JSON document of type `btv.data.catalog.v1`. A finding is a document of type `btv.data.finding.v1`. An audit report is of type `btv.data.audit.v1`. A metric catalog is of type `btv.data.metric.v1`.

A catalog declares `managed_schemas[]` and `datasets[]`. Each dataset has a `schema`, a `table`, a `storage_layer`, an `rls_classification` and `columns[]`.

## D1 - Closed dataset and column inventory (anti-drift)

Every table and every column present in a managed schema MUST be declared in `datasets[]`.

- A table in the database that is not in the catalog yields `UNCLASSIFIED_TABLE`.
- A column in the database that is not in the catalog yields `UNCLASSIFIED_COLUMN`.
- A table in the catalog that is not in the database yields `PHANTOM_CATALOG_TABLE`.
- A column in the catalog that is not in the database yields `PHANTOM_CATALOG_COLUMN`.
- A table out of scope (for example `alembic_version`) MAY be declared with `rls_classification = "explicitly_exempt"`. It then MUST carry `exempt_reason`, and its column detail MAY be omitted.
- The pair `(schema, table)` MUST be unique, and column names MUST be unique inside a dataset.

## D2 - Closed sensitivity taxonomy

Every column MUST have exactly one `sensitivity` from the closed set: `public`, `internal`, `restricted`, `pii`, `sensitive_pii`, `secret`.

- A `sensitive_pii` column MUST declare a non-empty `safeguard` from the closed set `encryption_at_rest`, `segregated_access`, `strict_minimization`, `pseudonymization`, `access_logging` and a reinforced `legal_basis_justification`. A missing safeguard yields `SENSITIVE_PII_WITHOUT_SAFEGUARD`.
- The class is a declaration. The standard does not detect personal data by inspecting values.

## D3 - LGPD governance and the `btv-retention` hook

Every `pii` or `sensitive_pii` column MUST declare:

- `purpose`: a short, non-empty statement of why the data is processed.
- `legal_basis`: one of `consent`, `legal_obligation`, `contract_execution`, `legitimate_interest`, `credit_protection`, `health_protection`, `public_policy`.
- `legal_basis_justification`: a non-empty text.
- `retention_ref`: an opaque reference to a retention policy, reserved for a future `btv-retention` pillar.

A missing field yields `PII_WITHOUT_GOVERNANCE`. This rule checks that the declaration exists and is complete. It does not judge whether the chosen legal basis is legally correct.

## D4 - Data quality and safe semantics (ETL contract)

Every column declares `semantics` from the closed set: `opaque_id`, `internal_pk`, `external_ref`, `money_minor_unit`, `utc_timestamp`, `civil_date`, `closed_enum`, `text_sanitized`, `free_text`, `boolean_flag`, `count_integer`, `policy_code`, `secret_ciphertext`, `json_structured`, `other`.

- A `money_minor_unit` column MUST NOT use a floating-point physical type (`real`, `float4`, `double precision`, `float8`). A violation yields `FLOAT_MONEY_DETECTED`.
- A `utc_timestamp` column MUST use `timestamp with time zone`. `timestamp without time zone` yields `NAIVE_TIMESTAMP_DETECTED`.
- `null_policy` is one of `honest_null`, `forbidden`, `explicit_sentinel_disallowed`.
- `nullable` is a boolean and MUST match the `NOT NULL` state in PostgreSQL 16. A difference yields `NULLABILITY_MISMATCH`.
- `source_ref` is optional and gives an opaque origin reference for traceability.

## D5 - Three-identity split and surface labeling

An externally exposed dataset MAY declare `identities` with `internal_key`, `external_ref` and `public_handle`.

- If `internal_key` or `external_ref` equals `public_handle`, the finding is `IDENTITY_COLLISION`.
- A `public` column MAY declare `public_label`, a stable label for public surfaces. It feeds information architecture reviews. This standard does not review interface navigation or visual design.

## D6 - Temperature layers, RLS classification and the Zero-PII barrier

Each dataset declares:

- `storage_layer`: one of `ephemeral`, `app_hot`, `audit_append_only`, `cold_worm`.
- `rls_classification`: one of `tenant_scoped`, `tenant_append_only`, `global_reference`, `explicitly_exempt`.
- `tenant_column`: optional, default `tenant_id`.

A column classified `pii`, `sensitive_pii` or `secret` in a dataset with layer `audit_append_only` is a critical error: `PII_IN_APPEND_ONLY_LAYER`.

When an RLS manifest is supplied, the catalog and the manifest MUST agree:

- A catalog table missing from the manifest yields `TABLE_MISSING_IN_RLS_MANIFEST`.
- A different classification or tenant column yields `RLS_CLASSIFICATION_DRIFT`.
- A different or missing `exempt_reason` on an exempt table yields `EXEMPT_REASON_MISMATCH`.

The manifest contract is `btv.rls.manifest.v1` as defined by `btv-rls-kit` `v0.1.2`, including `context_function`. The bridge uses JSON only and no shared code.

## D7 - Ecosystem and external processor flows

`external_flows[]` declares exchanges with partners, vendors and external services. Each flow has:

- `flow_id` and `partner_ref` (opaque references).
- `direction`: `inbound`, `outbound` or `bidirectional`.
- `dataset` and `columns[]`, which MUST exist in the catalog.
- `carries_personal_data`: boolean.
- `dpa_status`: `signed`, `pending`, `not_applicable` or `risk_accepted`.
- `review_due_at`: RFC 3339 UTC, required when `dpa_status` is `risk_accepted`.

Rules:

- `carries_personal_data` true with `dpa_status` `pending` or `not_applicable` yields `EXTERNAL_PROCESSOR_DPA_GAP`.
- `dpa_status` `risk_accepted` with `review_due_at` earlier than the evaluation time `as_of` yields `RISK_ACCEPTANCE_EXPIRED`.

`dpa_status` records a declared state. The standard does not read, validate or approve any contract.

## D8 - SMART metrics contract

A metric catalog (`btv.data.metric.v1`) lists metrics. Each metric declares:

- `metric_id` and `business_question`.
- `metric_kind`: `effectiveness` or `efficiency`.
- `formula`: a deterministic expression text.
- `source_datasets[]`: non-empty, each present in the catalog. An unknown dataset yields `METRIC_UNKNOWN_DATASET`.
- `unit`: exact and integer based, never a float.
- `target_value`: an `integer`, never a `float`.
- `target_operator`: `gte`, `lte` or `eq`.
- `review_cadence`: `daily`, `weekly`, `monthly` or `quarterly`.
- `time_bound_window`: required, with `starts_at` and `ends_at` in UTC. The schema rejects a missing window. A window whose end is not later than its start yields `METRIC_NOT_SMART`.
- `okr_ref`: optional opaque reference.

The metric catalog is a contract for a future `btv-meter`. This standard does not compute, store or visualize metric values.

## Findings

Every finding has a `code`, a `severity` (`critical`, `high`, `medium`, `low`, `info`), a `target`, a `message` and a `remediation`. The closed set of codes is:

`UNCLASSIFIED_TABLE`, `UNCLASSIFIED_COLUMN`, `PHANTOM_CATALOG_TABLE`, `PHANTOM_CATALOG_COLUMN`, `PII_WITHOUT_GOVERNANCE`, `SENSITIVE_PII_WITHOUT_SAFEGUARD`, `PII_IN_APPEND_ONLY_LAYER`, `FLOAT_MONEY_DETECTED`, `NAIVE_TIMESTAMP_DETECTED`, `NULLABILITY_MISMATCH`, `IDENTITY_COLLISION`, `EXTERNAL_PROCESSOR_DPA_GAP`, `RISK_ACCEPTANCE_EXPIRED`, `RLS_CLASSIFICATION_DRIFT`, `TABLE_MISSING_IN_RLS_MANIFEST`, `EXEMPT_REASON_MISMATCH`, `METRIC_NOT_SMART`, `METRIC_UNKNOWN_DATASET`.

A `target` is Zero-PII: only `schema.table`, `schema.table.column`, a `flow_id` or a `metric_id`.

## Audit report

An audit report (`btv.data.audit.v1`) has `schema_version`, `catalog_id`, `catalog_hash` (SHA-256 hex of the canonical catalog), `verdict` (`pass` or `fail`), `checked_at` (RFC 3339 UTC), counters, flags `db_inspected`, `rls_bridge_checked` and `metrics_checked`, `limitations[]`, `findings[]` and `ledger_target`.

- The verdict is `fail` when any finding has severity `critical` or `high`.
- When no database snapshot was inspected, `db_inspected` is false and `limitations[]` says so. An evaluation never pretends to have inspected a database.
- `ledger_target` is `source_pillar` `host`, `actor_kind` `system`, `subsystem` `btv-data`. Any metadata a host sends to `btv-ledger` has at most 31 keys and never the key `subsystem`.

## Canonical serialization

The catalog hash uses canonical JSON: keys sorted recursively, Unicode NFC, compact separators, UTF-8. `float` is rejected, including `NaN` and `Inf`. A `bool` is not an `int`.

## Read-only auditor

The PostgreSQL auditor reads only catalog metadata from `pg_class`, `pg_namespace`, `pg_attribute`, `pg_type` and `pg_constraint`, in a session with `default_transaction_read_only=on`. It MUST NOT select rows from business tables and MUST NOT run DDL or DML.

## Out of scope

Migrations, ORM mapping, ETL, data disposal, BI dashboards, interface review, agile management, and any legal, LGPD, ISO or DPA certification.
