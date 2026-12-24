from __future__ import annotations

import json
import os

import pytest
from helpers import (
    AS_OF,
    CONTRACTS,
    EXAMPLES,
    SCHEMAS,
    base_catalog,
    base_metrics,
    load_json,
    mutated_catalog,
    mutated_metrics,
    snapshot_dict,
    snapshot_from,
)
from jsonschema import Draft202012Validator
from test_evaluator import (
    add_column,
    add_table,
    change_reason,
    codes,
    collide_identity,
    drift_class,
    drop_column,
    drop_legal_basis,
    drop_manifest_table,
    drop_safeguard,
    drop_table,
    expired_risk,
    flip_not_null,
    invert_window,
    manifest_for,
    pending_dpa,
    secret_in_audit,
    set_float,
    set_naive,
    unknown_source,
)

from btv_data.auditor import (
    AuditorError,
    PgSchemaInspector,
    audit_database,
    open_readonly_connection,
)
from btv_data.cli import main
from btv_data.evaluator import evaluate_catalog

try:
    import psycopg
except ImportError:
    psycopg = None

DSN_VAR = "BTV_DATA_TEST_PG_DSN"
CLI_DSN_VAR = "BTV_DATA_CLI_TEST_DSN"


def _unavailable(reason: str):
    if os.environ.get("BTV_REQUIRE_POSTGRES") == "1":
        pytest.fail(reason, pytrace=False)
    pytest.skip(reason)


@pytest.fixture(scope="module")
def pg_dsn() -> str:
    if psycopg is None:
        _unavailable("psycopg is not installed")
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        _unavailable(f"{DSN_VAR} is not set")
    return dsn


def provision(dsn: str, snap: dict, extra_sql: tuple[str, ...] = ()) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS app CASCADE")
        conn.execute("DROP SCHEMA IF EXISTS other_schema CASCADE")
        conn.execute("CREATE SCHEMA app")
        for table in snap["tables"]:
            columns = ", ".join(
                f'"{c["name"]}" {c["formatted_type"]}{" NOT NULL" if c["not_null"] else ""}'
                for c in table["columns"]
            )
            conn.execute(f'CREATE TABLE "{table["schema_name"]}"."{table["name"]}" ({columns})')
        for statement in extra_sql:
            conn.execute(statement)


def pg_run(dsn, catalog=None, snap_change=None, manifest_change=None, metrics=None):
    cat = catalog or base_catalog()
    snap = snapshot_dict(cat)
    if snap_change:
        snap_change(snap)
    manifest = manifest_for(cat)
    if manifest_change:
        manifest_change(manifest)
    provision(dsn, snap)
    return audit_database(
        dsn,
        cat,
        metrics=metrics or base_metrics(),
        rls_manifest_dict=manifest,
        as_of=AS_OF,
    )


PG_SCENARIOS = {
    "UNCLASSIFIED_TABLE": {"snap_change": add_table},
    "UNCLASSIFIED_COLUMN": {"snap_change": add_column},
    "PHANTOM_CATALOG_TABLE": {"snap_change": drop_table},
    "PHANTOM_CATALOG_COLUMN": {"snap_change": drop_column},
    "PII_WITHOUT_GOVERNANCE": {"catalog": lambda: mutated_catalog(drop_legal_basis)},
    "SENSITIVE_PII_WITHOUT_SAFEGUARD": {"catalog": lambda: mutated_catalog(drop_safeguard)},
    "PII_IN_APPEND_ONLY_LAYER": {"catalog": lambda: mutated_catalog(secret_in_audit)},
    "FLOAT_MONEY_DETECTED": {"snap_change": set_float},
    "NAIVE_TIMESTAMP_DETECTED": {"snap_change": set_naive},
    "NULLABILITY_MISMATCH": {"snap_change": flip_not_null},
    "IDENTITY_COLLISION": {"catalog": lambda: mutated_catalog(collide_identity)},
    "EXTERNAL_PROCESSOR_DPA_GAP": {"catalog": lambda: mutated_catalog(pending_dpa)},
    "RISK_ACCEPTANCE_EXPIRED": {"catalog": lambda: mutated_catalog(expired_risk)},
    "RLS_CLASSIFICATION_DRIFT": {"manifest_change": drift_class},
    "TABLE_MISSING_IN_RLS_MANIFEST": {"manifest_change": drop_manifest_table},
    "EXEMPT_REASON_MISMATCH": {"manifest_change": change_reason},
    "METRIC_NOT_SMART": {"metrics": lambda: mutated_metrics(invert_window)},
    "METRIC_UNKNOWN_DATASET": {"metrics": lambda: mutated_metrics(unknown_source)},
}


def test_scenarios_cover_all_eighteen_codes():
    assert len(PG_SCENARIOS) == 18


def test_clean_database_passes(pg_dsn):
    report = pg_run(pg_dsn)
    assert report.verdict == "pass"
    assert report.findings == ()
    assert report.db_inspected is True
    assert report.rls_bridge_checked is True
    assert report.metrics_checked is True
    assert (report.tables_inspected, report.columns_inspected) == (4, 18)
    schema = load_json(SCHEMAS / "btv.data.audit.v1.schema.json")
    assert not list(Draft202012Validator(schema).iter_errors(report.to_dict()))


def test_real_database_report_matches_in_memory_evaluation(pg_dsn):
    catalog = base_catalog()
    report = pg_run(pg_dsn, catalog=catalog)
    expected = evaluate_catalog(
        catalog,
        db_snapshot=snapshot_from(snapshot_dict(catalog)),
        metrics=base_metrics(),
        rls_manifest_dict=manifest_for(catalog),
        as_of=AS_OF,
    )
    assert report.to_dict() == expected.to_dict()


@pytest.mark.parametrize("code", sorted(PG_SCENARIOS))
def test_each_finding_code_is_detected_in_real_postgres(pg_dsn, code):
    spec = dict(PG_SCENARIOS[code])
    for key in ("catalog", "metrics"):
        if key in spec:
            spec[key] = spec[key]()
    report = pg_run(pg_dsn, **spec)
    assert code in codes(report)


def test_nullability_drift_is_low_severity_and_passes(pg_dsn):
    report = pg_run(pg_dsn, snap_change=flip_not_null)
    assert report.verdict == "pass"
    assert report.findings_count == 1


def test_inspector_reads_constraints_and_ignores_other_schemas(pg_dsn):
    snap = snapshot_dict(base_catalog())
    provision(
        pg_dsn,
        snap,
        (
            "ALTER TABLE app.items ADD PRIMARY KEY (id)",
            "ALTER TABLE app.items ADD CONSTRAINT items_tenant_slug_key UNIQUE (tenant_id, slug)",
            "ALTER TABLE app.items DROP COLUMN status",
            "CREATE SCHEMA other_schema",
            "CREATE TABLE other_schema.stray (id bigint)",
        ),
    )
    result = PgSchemaInspector(pg_dsn).inspect(["app"])
    assert {t.schema_name for t in result.tables} == {"app"}
    items = next(t for t in result.tables if t.name == "items")
    assert "status" not in {c.name for c in items.columns}
    found = {(c.kind, c.name): c.columns for c in items.constraints}
    assert found[("p", "items_pkey")] == ("id",)
    assert found[("u", "items_tenant_slug_key")] == ("tenant_id", "slug")


def test_inspector_rejects_invalid_schema_identifier(pg_dsn):
    with pytest.raises(AuditorError):
        PgSchemaInspector(pg_dsn).inspect(["app; DROP SCHEMA app"])


def test_auditor_session_is_read_only(pg_dsn):
    provision(pg_dsn, snapshot_dict(base_catalog()))
    conn = open_readonly_connection(pg_dsn)
    try:
        assert conn.execute("SHOW default_transaction_read_only").fetchone()[0] == "on"
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction) as raised:
            conn.execute("CREATE TABLE app.must_not_exist (id bigint)")
        assert raised.value.sqlstate == "25006"
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("DROP TABLE app.items")
    finally:
        conn.close()
    with psycopg.connect(pg_dsn, autocommit=True) as check:
        names = {
            row[0]
            for row in check.execute(
                "SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'app' AND c.relkind = 'r'"
            )
        }
    assert "must_not_exist" not in names
    assert "items" in names


@pytest.fixture
def cli_env(pg_dsn, monkeypatch):
    monkeypatch.setenv(CLI_DSN_VAR, pg_dsn)
    return pg_dsn


CATALOG = str(EXAMPLES / "catalog.full.json")
METRICS = str(EXAMPLES / "metric.smart.json")


def export_manifest(tmp_path, *extra):
    out = tmp_path / "manifest.json"
    code = main(
        [
            "export-rls-manifest",
            "--catalog",
            CATALOG,
            "--manifest-id",
            "synthetic_app",
            "--guc",
            "app.tenant_id",
            "--tenant-id-type",
            "text",
            "--owner-role",
            "app_owner",
            "--app-role",
            "app_user",
            "--out",
            str(out),
            *extra,
        ]
    )
    assert code == 0
    return out


def test_cli_validate_exit_codes(capsys):
    assert main(["validate", "--catalog", CATALOG, "--metrics", METRICS, "--as-of", AS_OF]) == 0
    assert main(["validate", "--catalog", "missing.json"]) == 2
    capsys.readouterr()
    code = main(["validate", "--catalog", CATALOG, "--as-of", AS_OF, "--json"])
    assert code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["db_inspected"] is False


def test_cli_audit_end_to_end(cli_env, tmp_path, capsys):
    provision(cli_env, snapshot_dict(base_catalog()))
    manifest = export_manifest(tmp_path)
    argv = [
        "audit",
        "--catalog",
        CATALOG,
        "--dsn-env",
        CLI_DSN_VAR,
        "--rls-manifest",
        str(manifest),
        "--metrics",
        METRICS,
        "--as-of",
        AS_OF,
        "--json",
    ]
    capsys.readouterr()
    assert main(argv) == 0
    report = json.loads(capsys.readouterr().out)
    schema = load_json(SCHEMAS / "btv.data.audit.v1.schema.json")
    assert not list(Draft202012Validator(schema).iter_errors(report))
    assert report["verdict"] == "pass"
    assert report["db_inspected"] and report["rls_bridge_checked"]

    broken = snapshot_dict(base_catalog())
    set_float(broken)
    provision(cli_env, broken)
    assert main(argv) == 1
    failing = json.loads(capsys.readouterr().out)
    assert "FLOAT_MONEY_DETECTED" in {f["code"] for f in failing["findings"]}
    assert not list(Draft202012Validator(schema).iter_errors(failing))


def test_cli_audit_usage_and_connection_errors(monkeypatch, capsys):
    if psycopg is None:
        _unavailable("psycopg is not installed")
    monkeypatch.delenv(CLI_DSN_VAR, raising=False)
    assert main(["audit", "--catalog", CATALOG, "--dsn-env", CLI_DSN_VAR]) == 2
    monkeypatch.setenv(CLI_DSN_VAR, "host=localhost port=1 dbname=none connect_timeout=2")
    assert main(["audit", "--catalog", CATALOG, "--dsn-env", CLI_DSN_VAR]) == 2
    capsys.readouterr()
    with pytest.raises(SystemExit) as raised:
        main(["audit", "--catalog", CATALOG, "--dsn", "postgresql://example"])
    assert raised.value.code == 2


@pytest.mark.parametrize("context", [None, "public.app_current_tenant"])
def test_cli_export_manifest_matches_the_rls_contract(tmp_path, context):
    extra = ("--context-function", context) if context else ()
    manifest = json.loads(export_manifest(tmp_path, *extra).read_text(encoding="utf-8"))
    expected = context or "btv_rls.current_tenant_id"
    assert manifest["context_function"] == expected
    schema = load_json(CONTRACTS / "btv.rls.manifest.v1.schema.json")
    assert not list(Draft202012Validator(schema).iter_errors(manifest))


def test_cli_check_rls_sync(tmp_path):
    manifest = export_manifest(tmp_path)
    argv = ["check-rls-sync", "--catalog", CATALOG, "--rls-manifest", str(manifest)]
    assert main(argv) == 0
    data = json.loads(manifest.read_text(encoding="utf-8"))
    next(t for t in data["tables"] if t["table"] == "items")["classification"] = "global_reference"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    assert main(argv) == 1
