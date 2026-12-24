"""Command line interface: validate, audit, export-rls-manifest and check-rls-sync.

Exit codes: 0 = pass, 1 = fail, 2 = usage, input or connection error.
The database DSN is read from an environment variable and never from an argument.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from btv_data import __version__
from btv_data.auditor import AuditorError, audit_database
from btv_data.bridges import DEFAULT_CONTEXT_FUNCTION, check_rls_sync, export_rls_manifest
from btv_data.evaluator import evaluate_catalog
from btv_data.models import DataAuditReport, DataCatalog, DataFinding, MetricCatalog

EXIT_PASS = 0
EXIT_FAIL = 1
EXIT_ERROR = 2


class CliError(Exception):
    """A user-facing error that maps to exit code 2."""


def _load_json(path: str, label: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise CliError(f"cannot read {label}: {type(exc).__name__}") from exc
    except ValueError as exc:
        raise CliError(f"{label} is not valid JSON") from exc


def _load_model(path: str, label: str, model: Any) -> Any:
    data = _load_json(path, label)
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        locations = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})
        raise CliError(f"{label} is invalid at: {', '.join(locations[:10])}") from exc


def _dump(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2)


def _print_report(report: DataAuditReport, as_json: bool) -> None:
    if as_json:
        print(_dump(report.to_dict()))
        return
    print(f"verdict: {report.verdict}")
    print(f"tables_inspected: {report.tables_inspected}")
    print(f"columns_inspected: {report.columns_inspected}")
    print(f"findings: {report.findings_count} (critical_or_high: {report.critical_or_high_count})")
    for finding in report.findings:
        print(f"  [{finding.severity}] {finding.code} {finding.target}")
    for item in report.limitations:
        print(f"limitation: {item}")


def _exit_for(report: DataAuditReport) -> int:
    return EXIT_PASS if report.verdict == "pass" else EXIT_FAIL


def _cmd_validate(args: argparse.Namespace) -> int:
    catalog = _load_model(args.catalog, "catalog", DataCatalog)
    metrics = _load_model(args.metrics, "metrics", MetricCatalog) if args.metrics else None
    report = evaluate_catalog(catalog, metrics=metrics, as_of=args.as_of)
    _print_report(report, args.json)
    return _exit_for(report)


def _cmd_audit(args: argparse.Namespace) -> int:
    dsn = os.environ.get(args.dsn_env)
    if not dsn:
        raise CliError(f"environment variable {args.dsn_env} is not set")
    catalog = _load_model(args.catalog, "catalog", DataCatalog)
    metrics = _load_model(args.metrics, "metrics", MetricCatalog) if args.metrics else None
    manifest = _load_json(args.rls_manifest, "rls manifest") if args.rls_manifest else None
    report = audit_database(
        dsn, catalog, metrics=metrics, rls_manifest_dict=manifest, as_of=args.as_of
    )
    _print_report(report, args.json)
    return _exit_for(report)


def _cmd_export(args: argparse.Namespace) -> int:
    catalog = _load_model(args.catalog, "catalog", DataCatalog)
    manifest = export_rls_manifest(
        catalog,
        manifest_id=args.manifest_id,
        guc_name=args.guc,
        tenant_id_type=args.tenant_id_type,
        owner_role=args.owner_role,
        app_role=args.app_role,
        service_role=args.service_role,
        context_function=args.context_function,
    )
    try:
        Path(args.out).write_text(_dump(manifest) + "\n", encoding="utf-8")
    except OSError as exc:
        raise CliError(f"cannot write output: {type(exc).__name__}") from exc
    return EXIT_PASS


def _print_findings(findings: list[DataFinding], as_json: bool) -> None:
    if as_json:
        print(_dump({"findings": [f.to_dict() for f in findings]}))
        return
    print(f"findings: {len(findings)}")
    for finding in findings:
        print(f"  [{finding.severity}] {finding.code} {finding.target}")


def _cmd_check_sync(args: argparse.Namespace) -> int:
    catalog = _load_model(args.catalog, "catalog", DataCatalog)
    manifest = _load_json(args.rls_manifest, "rls manifest")
    findings = check_rls_sync(catalog, manifest)
    _print_findings(findings, args.json)
    return EXIT_FAIL if findings else EXIT_PASS


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="btv-data", description="BTV data governance tools")
    parser.add_argument("--version", action="version", version=f"btv-data {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate", help="evaluate a catalog without a database")
    validate.add_argument("--catalog", required=True)
    validate.add_argument("--metrics")
    validate.add_argument("--as-of")
    validate.add_argument("--json", action="store_true")
    validate.set_defaults(func=_cmd_validate)

    audit = sub.add_parser("audit", help="audit a PostgreSQL database, read-only")
    audit.add_argument("--catalog", required=True)
    audit.add_argument("--dsn-env", required=True, help="environment variable holding the DSN")
    audit.add_argument("--rls-manifest")
    audit.add_argument("--metrics")
    audit.add_argument("--as-of")
    audit.add_argument("--json", action="store_true")
    audit.set_defaults(func=_cmd_audit)

    export = sub.add_parser("export-rls-manifest", help="write a btv.rls.manifest.v1 file")
    export.add_argument("--catalog", required=True)
    export.add_argument("--manifest-id", required=True)
    export.add_argument("--guc", required=True)
    export.add_argument("--tenant-id-type", required=True, choices=["text", "uuid"])
    export.add_argument("--owner-role", required=True)
    export.add_argument("--app-role", required=True)
    export.add_argument("--service-role")
    export.add_argument("--context-function", default=DEFAULT_CONTEXT_FUNCTION)
    export.add_argument("--out", required=True)
    export.set_defaults(func=_cmd_export)

    sync = sub.add_parser("check-rls-sync", help="compare a catalog with an RLS manifest")
    sync.add_argument("--catalog", required=True)
    sync.add_argument("--rls-manifest", required=True)
    sync.add_argument("--json", action="store_true")
    sync.set_defaults(func=_cmd_check_sync)
    parser.allow_abbrev = False
    for subparser in sub.choices.values():
        subparser.allow_abbrev = False
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (CliError, AuditorError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
