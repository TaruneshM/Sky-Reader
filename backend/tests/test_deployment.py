import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import AsyncMock
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend import conversation_store as store, database, deployment, main


@pytest.fixture
def hosted(monkeypatch, tmp_path):
    for key in ("NEON_DATABASE_URL", "DATABASE_URL", "POSTGRES_URL", "SKYREADER_CORS_ORIGINS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "unexpected.sqlite"))
    with TestClient(main.app) as client:
        yield client
    assert not Path(database.DB_PATH).exists()


def test_backend_service_root_imports_without_repository_parent():
    env = {**os.environ, "VERCEL": "1", "PYTHONPATH": "", "PYTHON_DOTENV_DISABLED": "1"}
    root = Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable, "-c", "from main import app; assert app.openapi()['paths']['/api/health']"],
                   cwd=root, env=env, check=True, timeout=12)


def test_public_routes_and_health_during_database_outage(hosted):
    for path in ("/api/health", "/health"):
        assert hosted.get(path).json() == {"status": "ok", "service": "Sky Reader backend"}
    for path in ("/api", "/api/unknown", "/api/api/health", "/api/diag"):
        response = hosted.get(path)
        assert response.status_code == 404 and response.json() == {"detail": "Not Found"}
    assert hosted.post("/api/health").status_code == 405


@pytest.mark.parametrize("failure", ["missing", "driver", "malformed", "tls", "socket", "offline"])
def test_database_failure_is_redacted_and_never_creates_sqlite(hosted, monkeypatch, failure, caplog):
    if failure != "missing":
        url = "postgresql://fixture:redaction-sentinel@pg.test/weather?sslmode=require"
        if failure == "malformed":
            url = "file:///redaction-sentinel"
        if failure == "tls":
            url = url.replace("require", "disable")
        if failure == "socket":
            url += "&host=/tmp/local-postgres"
        monkeypatch.setenv("DATABASE_URL", url)
    if failure == "driver":
        monkeypatch.setattr(database, "PSYCOPG2_AVAILABLE", False)
    elif failure in ("tls", "socket", "offline"):
        pg = pytest.importorskip("psycopg2")

        def connect(*args, **kwargs):
            assert failure == "offline" and kwargs["connect_timeout"] == 5
            raise pg.OperationalError("redaction-sentinel")

        monkeypatch.setattr(pg, "connect", connect)
    for path, body in (("/api/guest/session", {}), ("/api/auth/register", {
        "email": "tester@example.org", "password": "offline-fixture",
    })):
        response = hosted.post(path, json=body)
        assert response.status_code == 503
        assert response.json() == {"detail": "Database temporarily unavailable."}
        assert response.headers["cache-control"] == "no-store"
    assert "redaction-sentinel" not in caplog.text


def test_hosted_origins_and_demo_are_explicit(hosted, monkeypatch):
    monkeypatch.setenv("SKYREADER_ENABLE_DEMO", "1")
    assert not database.demo_enabled()
    assert deployment.cors_origins() == []
    r = hosted.get("/api/health", headers={"Origin": "https://untrusted.vercel.app"})
    assert "access-control-allow-origin" not in r.headers
    monkeypatch.setenv("SKYREADER_CORS_ORIGINS", "https://reader.example/")
    assert deployment.cors_origins() == ["https://reader.example"]
    monkeypatch.setenv("SKYREADER_CORS_ORIGINS", "https://*.vercel.app")
    with pytest.raises(ValueError):
        deployment.cors_origins()


def test_invalid_rate_setting_reports_name_without_echoing_value(monkeypatch):
    name = "SKYREADER_CHAT_REQUESTS_PER_MINUTE"
    monkeypatch.setenv(name, "redaction-sentinel")
    with pytest.raises(ValueError) as exc:
        deployment.positive_int_setting(name, 60)
    assert str(exc.value) == f"{name} requires a positive integer."


def test_dashboard_weather_alias_uses_same_weather_handler(hosted, monkeypatch):
    monkeypatch.setattr(main, "geocode_location", AsyncMock(return_value={
        "name": "Lisbon", "country": "Portugal", "latitude": 38.72, "longitude": -9.14,
    }))
    monkeypatch.setattr(main, "get_current_weather", AsyncMock(return_value={
        "current": {"time": "2026-12-01T10:00", "temperature_2m": 15},
    }))
    monkeypatch.setattr(main, "get_hourly_forecast", AsyncMock(return_value={"hourly": {"time": []}}))
    lookup = hosted.get("/api/weather", params={"location": "Lisbon"})
    assert lookup.status_code == 200
    assert lookup.json() == hosted.get("/weather", params={"location": "Lisbon"}).json()
    assert lookup.json()["current"]["temperature"] == 15
    main.get_current_weather.assert_awaited_with(38.72, -9.14)


def test_disposable_postgres_session_thread_and_concurrent_commit(monkeypatch):
    # Opt in only with the Unix socket of a disposable local PostgreSQL cluster.
    socket = os.environ.get("SKYREADER_TEST_PG_SOCKET")
    if not socket:
        pytest.skip("requires a disposable local PostgreSQL socket")
    assert Path(socket).is_absolute() and (Path(socket) / ".s.PGSQL.5432").is_socket()
    import psycopg2
    from psycopg2 import sql
    from contextlib import closing

    schema = "test_" + uuid4().hex
    with closing(psycopg2.connect(host=socket, dbname="postgres", user="postgres")) as setup, setup:
        setup.cursor().execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    params = urlencode({"host": socket, "options": f"-csearch_path={schema}"})
    monkeypatch.setenv("NEON_DATABASE_URL", f"postgresql://postgres@/postgres?{params}")
    monkeypatch.setattr(database, "_pg_schema_ready", False)
    with TestClient(main.app) as client:
        user = {"email": "reader@example.org", "password": "offline-fixture"}
        with monkeypatch.context() as patch:
            def fail_session(*args):
                raise database.DatabaseUnavailable()
            patch.setattr(database, "_insert_session", fail_session)
            assert client.post("/api/auth/register", json=user).status_code == 503
        assert database.get_user_by_email(user["email"]) is None
        assert client.post("/api/auth/register", json=user).status_code == 200
        assert client.post("/api/auth/register", json=user).status_code == 400
        token = client.post("/api/auth/login", json=user).json()["token"]
        account = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/auth/me", headers=account).status_code == 200
        guest = client.post("/api/guest/session").json()["credential"]
        headers = {"X-Guest-Session": guest}
        thread = client.post("/api/chat/threads", headers=headers).json()["thread_id"]
        turn = {"thread_id": thread, "thread_revision": 0, "message": "thanks"}
        assert client.post("/api/agent/chat", headers=account, json=turn).status_code == 404
        reply = client.post("/api/agent/chat", headers=headers, json=turn)
        assert reply.status_code == 200 and reply.headers["x-thread-revision"] == "1"
        assert client.post("/api/agent/chat", headers=headers, json=turn).status_code == 409

        owner = store.Credentials(guest=guest)
        state = store.load_thread(owner, thread, 1)
        barrier = Barrier(2)
        original = store._thread

        def simultaneous_reads(*args):
            row = original(*args)
            if row["revision"] == 1:
                barrier.wait(timeout=5)
            return row

        def write():
            try:
                return store.save_thread(owner, thread, 1, state)
            except store.ThreadConflict as conflict:
                assert conflict.revision == 2
                return "conflict"

        with monkeypatch.context() as patch, ThreadPoolExecutor(2) as pool:
            patch.setattr(store, "_thread", simultaneous_reads)
            assert set(pool.map(lambda _: write(), range(2))) == {2, "conflict"}
        assert store.load_thread(owner, thread, 2).scope == state.scope
        assert client.delete("/api/guest/session", headers=headers).status_code == 204
        assert client.post("/api/chat/threads", headers=headers).status_code == 401
        assert client.post("/api/auth/logout", headers=account).status_code == 200
        assert client.get("/api/auth/me", headers=account).status_code == 401
