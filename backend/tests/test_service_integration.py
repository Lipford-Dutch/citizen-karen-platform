import io
import os

import pytest
from alembic.config import Config
from redis import Redis

from alembic import command
from app import main
from app.config import AppEnvironment, settings
from app.db import ALEMBIC_CONFIG_PATH, ComplaintStore

DATABASE_URL = os.getenv("TEST_DATABASE_URL")
REDIS_URL = os.getenv("TEST_REDIS_URL")

pytestmark = pytest.mark.skipif(
    not DATABASE_URL or not REDIS_URL,
    reason="requires TEST_DATABASE_URL and TEST_REDIS_URL",
)


@pytest.fixture
def service_client(monkeypatch, app_client):
    assert DATABASE_URL is not None
    config = Config(str(ALEMBIC_CONFIG_PATH))
    monkeypatch.setattr(settings, "database_url", DATABASE_URL)
    monkeypatch.setattr(settings, "app_env", AppEnvironment.TEST)
    command.upgrade(config, "head")
    command.current(config, check_heads=True)
    command.check(config)

    store = ComplaintStore(DATABASE_URL)
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(settings, "fcc_connector_mode", "simulate")
    monkeypatch.setattr(settings, "async_submissions", False)
    main._velocity.clear()
    try:
        yield app_client
    finally:
        main._velocity.clear()
        store.engine.dispose()


def test_redis_service_is_reachable():
    assert REDIS_URL is not None
    client = Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
    try:
        assert client.ping()
    finally:
        client.close()


def test_postgres_api_flow(service_client, complaint_payload):
    submitted = service_client.post("/api/complaints", json=complaint_payload)
    assert submitted.status_code == 201
    tracking_id = submitted.json()["tracking_id"]

    tracked = service_client.get(f"/api/complaints/{tracking_id}")
    assert tracked.status_code == 200
    assert tracked.json()["state"] == "submitted"

    retried = service_client.post(f"/api/complaints/{tracking_id}/retry")
    assert retried.status_code == 200
    assert retried.json()["state"] == "retrying"

    evidence = service_client.post(
        f"/api/complaints/{tracking_id}/evidence",
        files={
            "evidence": (
                "phase2-proof.txt",
                io.BytesIO(b"synthetic Phase 2 integration evidence"),
                "text/plain",
            )
        },
    )
    assert evidence.status_code == 200
    assert evidence.json()["scan_status"] == "clean"

    removed = service_client.delete(f"/api/complaints/{tracking_id}")
    assert removed.status_code == 200
    redacted = service_client.get(f"/api/complaints/{tracking_id}")
    assert redacted.json()["state"] == "deleted"
    assert redacted.json()["complaint_type"] == "[deleted]"
