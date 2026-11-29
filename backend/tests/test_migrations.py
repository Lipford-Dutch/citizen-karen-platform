import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

import anyio
import pytest
from alembic.config import Config
from sqlalchemy import MetaData, Table, create_engine, event, inspect, select, text

from alembic import command
from app import main
from app.config import AppEnvironment, settings
from app.db import ALEMBIC_CONFIG_PATH, Base, ComplaintStore

RC3_REVISION = "0001_postgres_sot"
RC3_DIRECT_SCHEMA = Path(__file__).with_name("fixtures") / "rc3_direct_startup.sql"


@pytest.fixture
def migrated_database(tmp_path, monkeypatch):
    database_path = tmp_path / "data" / "migration.db"
    database_url = f"sqlite:///{database_path.as_posix()}"
    monkeypatch.setattr(settings, "app_env", AppEnvironment.TEST)
    monkeypatch.setattr(settings, "database_url", database_url)
    engine = create_engine(database_url)
    yield Config(str(ALEMBIC_CONFIG_PATH)), engine
    engine.dispose()


def create_unversioned_rc3_database(path):
    with closing(sqlite3.connect(path)) as db:
        db.executescript(RC3_DIRECT_SCHEMA.read_text(encoding="utf-8"))
        db.executescript("""
            PRAGMA foreign_keys=ON;
            INSERT INTO complaints
                (id, tracking_id, agency, complaint_type, payload_json, consent_version,
                 consented_at, status, submitted_at, last_updated, retry_count)
            VALUES ('rc3', 'CK-RC3', 'fcc', 'Test', '{"synthetic":true}', 'test',
                    CURRENT_TIMESTAMP, 'received', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 2);
            INSERT INTO events VALUES
                (27, 'CK-RC3', 'received', CURRENT_TIMESTAMP, '{"synthetic":true}');
            INSERT INTO evidence VALUES
                ('rc3-evidence', 'CK-RC3', 'sample.bin', 'application/octet-stream',
                 4, 'clean', CURRENT_TIMESTAMP, X'00FF0102', CURRENT_TIMESTAMP);
        """)


def test_unversioned_rc3_adoption_preserves_all_rows(migrated_database, tmp_path):
    config, target = migrated_database
    source_path = tmp_path / "rc3.db"
    backup_path = tmp_path / "backup.db"
    create_unversioned_rc3_database(source_path)
    with (
        closing(sqlite3.connect(source_path)) as source,
        closing(sqlite3.connect(backup_path)) as backup,
    ):
        source.backup(backup)
        assert backup.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert backup.execute("PRAGMA foreign_key_check").fetchall() == []

    command.upgrade(config, "head")
    with target.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        connection.exec_driver_sql("ATTACH DATABASE ? AS legacy", (str(backup_path),))
        for table in ("complaints", "events", "evidence"):
            columns = ", ".join(
                column["name"]
                for column in inspect(connection).get_columns(table, schema="legacy")
            )
            connection.exec_driver_sql(
                f"INSERT INTO main.{table} ({columns}) SELECT {columns} FROM legacy.{table}"
            )
            source_rows = connection.exec_driver_sql(
                f"SELECT {columns} FROM legacy.{table} ORDER BY id"
            ).all()
            target_rows = connection.exec_driver_sql(
                f"SELECT {columns} FROM main.{table} ORDER BY id"
            ).all()
            assert len(source_rows) == 1
            assert target_rows == source_rows
        assert connection.exec_driver_sql(
            "SELECT count(*), count(DISTINCT tracking_id) FROM complaints"
        ).one() == (1, 1)
    command.current(config, check_heads=True)
    command.check(config)


def test_empty_database_upgrades_to_head_and_round_trips(migrated_database):
    config, engine = migrated_database

    command.upgrade(config, "head")
    command.current(config, check_heads=True)
    assert set(inspect(engine).get_table_names()) == {
        "alembic_version",
        "complaints",
        "events",
        "evidence",
    }

    command.downgrade(config, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    command.upgrade(config, "head")
    command.current(config, check_heads=True)


def test_rc3_database_upgrades_to_head_with_data(migrated_database):
    config, engine = migrated_database
    command.upgrade(config, RC3_REVISION)
    complaints = Table("complaints", MetaData(), autoload_with=engine)
    now = datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(
            complaints.insert().values(
                id="rc3-complaint",
                tracking_id="CK-RC3-TEST",
                agency="fcc",
                complaint_type="Migration test",
                payload_json={"synthetic": True},
                consent_version="test",
                consented_at=now,
                status="received",
                submitted_at=now,
                last_updated=now,
            )
        )

    command.upgrade(config, "head")
    command.current(config, check_heads=True)
    with engine.connect() as connection:
        complaint = connection.execute(
            select(complaints.c.tracking_id, complaints.c.retry_count)
        ).one()
    assert complaint == ("CK-RC3-TEST", 0)


def test_migrated_schema_matches_orm_metadata(migrated_database):
    config, _ = migrated_database
    command.upgrade(config, "head")
    command.check(config)


@pytest.mark.parametrize("app_env", [AppEnvironment.STAGING, AppEnvironment.PRODUCTION])
@pytest.mark.parametrize(
    ("state", "expected_status"),
    [
        ("empty", 503),
        ("unversioned", 503),
        ("behind", 503),
        ("empty_version", 503),
        ("unknown", 503),
        ("multiple_heads", 503),
        ("missing_table", 503),
        ("missing_column", 503),
        ("current", 200),
    ],
)
def test_shared_readiness_requires_migrated_schema(
    migrated_database, app_env, state, expected_status, monkeypatch, app_client
):
    config, engine = migrated_database
    database_path = Path(engine.url.database)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    database_path.touch()
    if state == "unversioned":
        create_unversioned_rc3_database(database_path)
    elif state != "empty":
        command.upgrade(config, "head")
        if state == "behind":
            command.downgrade(config, "base")
        changes = {
            "empty_version": "DELETE FROM alembic_version",
            "unknown": "UPDATE alembic_version SET version_num = '0002_unknown'",
            "multiple_heads": "INSERT INTO alembic_version VALUES ('unexpected_head')",
            "missing_table": "DROP TABLE evidence",
            "missing_column": "ALTER TABLE evidence DROP COLUMN content",
        }
        if state in changes:
            with engine.begin() as connection:
                connection.execute(text(changes[state]))

    store = ComplaintStore()
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(settings, "app_env", app_env)
    monkeypatch.setattr(settings, "async_submissions", False)

    @event.listens_for(store.engine, "connect")
    def require_read_only(connection, _record):
        connection.execute("PRAGMA query_only=ON")

    try:
        response = app_client.get("/health/ready")
        assert response.status_code == expected_status

        @event.listens_for(store.engine, "before_cursor_execute")
        def fail_on_liveness_query(*_args):
            pytest.fail("Liveness touched the database")

        assert app_client.get("/health/live").json() == {"status": "alive"}
    finally:
        store.engine.dispose()


@pytest.mark.parametrize("locked_table", ["alembic_version", "evidence"])
def test_postgres_readiness_during_ddl(locked_table, monkeypatch, app_client):
    url = os.getenv("TEST_MIGRATED_POSTGRES_URL")
    if not url:
        pytest.skip("Set TEST_MIGRATED_POSTGRES_URL to a disposable migrated database")
    store = ComplaintStore(url)
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(settings, "app_env", AppEnvironment.STAGING)
    monkeypatch.setattr(settings, "async_submissions", False)

    try:
        with store.engine.connect() as holder:
            # Release the lock even if a regression removes the probe's timeouts.
            holder.exec_driver_sql(
                "SET LOCAL idle_in_transaction_session_timeout = '8s'"
            )
            holder.exec_driver_sql(
                f"LOCK TABLE public.{locked_table} IN ACCESS EXCLUSIVE MODE"
            )
            started = monotonic()
            assert app_client.get("/health/ready").status_code == 503
            assert monotonic() - started < 3
            assert store.engine.pool.checkedout() == 1
        assert app_client.get("/health/ready").status_code == 200
        assert store.engine.pool.checkedout() == 0
    finally:
        store.engine.dispose()


@pytest.mark.parametrize("app_env", [AppEnvironment.STAGING, AppEnvironment.PRODUCTION])
def test_shared_app_startup_never_creates_tables(app_env, tmp_path, monkeypatch):
    database_path = tmp_path / "no-startup-schema.db"
    store = ComplaintStore(database_path)
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(settings, "app_env", app_env)

    def fail_on_create_all(*args, **kwargs):
        pytest.fail("Shared runtime attempted to create the database schema")

    monkeypatch.setattr(Base.metadata, "create_all", fail_on_create_all)

    async def start_app():
        async with main.app.router.lifespan_context(main.app):
            assert not database_path.exists()

    try:
        anyio.run(start_app)
    finally:
        store.engine.dispose()
