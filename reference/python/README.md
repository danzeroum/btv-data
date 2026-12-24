# btv-data (reference package)

Pure Python reference implementation of BTV-DATA-STD-001.

- Runtime dependency: `pydantic>=2,<3` only.
- Extras: `dev` (pytest, ruff, jsonschema) and `postgres` (psycopg).
- `btv_data.models`: strict Pydantic mirror of the four JSON Schemas and the database snapshot.
- `btv_data.canonical`: canonical JSON without float, and `sha256_hex`.
- `btv_data.evaluator`: pure evaluation of a catalog, with an optional database snapshot, metrics and RLS manifest.
- `btv_data.bridges`: RLS manifest export and sync check, plus a plain JSON summary. No code is imported from other pillars.
- `btv_data.protocols`: `SchemaInspector` and `AuditSink` protocols.

The package gives a technical verification of catalog, schema and contracts. It is not a legal, LGPD, ISO or DPA certification.
