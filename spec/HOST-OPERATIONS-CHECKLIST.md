# Host operations checklist

One page for the team that runs `btv-data` in a host system. The package defines contracts and verification. The host owns credentials, storage, retention and legal decisions.

## Living catalog

- [ ] Every migration pull request updates the catalog in the same pull request.
- [ ] New tables and columns get sensitivity, semantics, `null_policy` and storage layer before merge.
- [ ] Personal data columns carry purpose, legal basis, justification and `retention_ref`.
- [ ] Out-of-scope tables (for example migration bookkeeping) are `explicitly_exempt` with a reason.

## External flows and DPAs

- [ ] Every flow that carries personal data has `dpa_status` `signed`, or `risk_accepted` with a `review_due_at`.
- [ ] A calendar owner reviews every `risk_accepted` flow before `review_due_at`.
- [ ] `btv-data` records the declared status only. The host keeps and approves the real agreements.

## Read-only execution in CI

- [ ] The audit role is read-only and has no `SELECT` grant on business tables.
- [ ] The DSN comes from an environment variable or a secret store, never from a command-line argument or a file in the repository.
- [ ] The audit uses an ephemeral or non-production target when possible.
- [ ] A failed audit (exit code `1`) blocks the pipeline. Exit code `2` is an operational error and is investigated.
- [ ] Audit reports are stored without any row data. They contain only names and codes.

## Synchronization

- [ ] `rls-manifest.json` is regenerated with `export-rls-manifest` or checked with `check-rls-sync` on every schema change.
- [ ] The `pse-suite` summary is regenerated when datasets, legal bases or external flows change.
- [ ] Audit reports can be appended to `btv-ledger` using `ledger_target`, with at most 31 metadata keys and no `subsystem` key.

## Boundaries

The result is a technical verification of the inspected catalog scope. It is not legal advice, an LGPD or ISO certification, or approval of any DPA.
