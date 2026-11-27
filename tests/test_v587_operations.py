"""5.87 operations: request ids and logged errors, readiness check, verified backups, deployment files."""
from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import observability
from backend.main import app

ROOT = Path(__file__).resolve().parents[1]


def test_every_response_carries_a_request_id():
    client = TestClient(app)
    response = client.get("/health")
    assert len(response.headers["x-request-id"]) == 16
    # A well-formed id from the proxy is kept; anything else is replaced.
    assert client.get("/health", headers={"X-Request-ID": "abc-123_XYZ"}).headers["x-request-id"] == "abc-123_XYZ"
    assert client.get("/health", headers={"X-Request-ID": "bad id <script>"}).headers["x-request-id"] != "bad id <script>"


def test_an_unexpected_error_is_logged_with_its_id_and_the_learner_sees_only_the_id(caplog):
    @app.get("/__test_boom")
    def boom():
        raise RuntimeError("secret internal detail")

    try:
        client = TestClient(app, raise_server_exceptions=False)
        with caplog.at_level(logging.ERROR, logger="careeradapt.errors"):
            response = client.get("/__test_boom")
        body = response.json()
        rid = response.headers["x-request-id"]
        assert response.status_code == 500 and body["error"]["code"] == "INTERNAL_ERROR"
        assert body["error"]["details"] == {"request_id": rid} and rid in body["error"]["message"]
        assert "secret internal detail" not in response.text
        logged = [record for record in caplog.records if rid in record.getMessage()]
        assert logged and logged[0].exc_info and "secret internal detail" in str(logged[0].exc_info[1])
    finally:
        app.router.routes[:] = [route for route in app.router.routes if getattr(route, "path", "") != "/__test_boom"]


def test_logs_go_to_a_rotating_file_only_when_a_folder_is_set(tmp_path, monkeypatch):
    monkeypatch.setattr(observability, "_configured", False)
    monkeypatch.delenv("CAREERADAPT_LOG_DIR", raising=False)
    assert observability.setup_logging() is None
    monkeypatch.setattr(observability, "_configured", False)
    monkeypatch.setenv("CAREERADAPT_LOG_DIR", str(tmp_path / "logs"))
    root = logging.getLogger("careeradapt")
    before = list(root.handlers)
    try:
        path = observability.setup_logging()
        logging.getLogger("careeradapt.test").warning("hello log")
        for handler in root.handlers:
            handler.flush()
        assert path == tmp_path / "logs" / "careeradapt.log" and "hello log" in path.read_text(encoding="utf-8")
    finally:
        for handler in root.handlers[len(before):]:
            handler.close()
        root.handlers[:] = before


def test_readiness_reports_both_databases():
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"] == {"learning_db": "ok", "accounts_db": "ok"}


# --- Backups ---

def _load_backup():
    import importlib.util

    spec = importlib.util.spec_from_file_location("careeradapt_backup", ROOT / "scripts" / "backup.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def live(tmp_path, monkeypatch):
    learning, accounts_db, overrides = tmp_path / "live" / "careeradapt.sqlite3", tmp_path / "live" / "accounts.sqlite3", tmp_path / "live" / "overrides.json"
    learning.parent.mkdir()
    with closing(sqlite3.connect(learning)) as conn:
        conn.execute("CREATE TABLE career_runs(id INTEGER)")
        conn.executemany("INSERT INTO career_runs VALUES (?)", [(i,) for i in range(5)])
        conn.commit()
    with closing(sqlite3.connect(accounts_db)) as conn:
        conn.execute("CREATE TABLE accounts(id INTEGER)")
        conn.execute("INSERT INTO accounts VALUES (1)")
        conn.commit()
    overrides.write_text('{"version": 3}', encoding="utf-8")
    monkeypatch.setenv("CAREERADAPT_DB", str(learning))
    monkeypatch.setenv("CAREERADAPT_ACCOUNTS_DB", str(accounts_db))
    monkeypatch.setenv("CAREERADAPT_QUESTION_BANK_OVERRIDES_PATH", str(overrides))
    return learning, accounts_db


def test_a_backup_copies_checks_and_can_be_verified(tmp_path, live):
    backup = _load_backup()
    folder = backup.backup(tmp_path / "backups")
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ok"] is True
    assert manifest["files"]["careeradapt.sqlite3"]["rows"] == {"career_runs": 5}
    assert manifest["files"]["accounts.sqlite3"]["rows"] == {"accounts": 1}
    assert backup.verify(folder) == []
    # A changed copy no longer matches its manifest.
    with closing(sqlite3.connect(folder / "careeradapt.sqlite3")) as conn:
        conn.execute("DELETE FROM career_runs")
        conn.commit()
    assert any("checksum" in problem for problem in backup.verify(folder))


def test_a_missing_database_fails_the_backup_loudly(tmp_path, live, monkeypatch):
    backup = _load_backup()
    monkeypatch.setenv("CAREERADAPT_DB", str(tmp_path / "nowhere.sqlite3"))
    with pytest.raises(RuntimeError):
        backup.backup(tmp_path / "backups")
    assert [item.name.endswith(".FAILED") for item in (tmp_path / "backups").iterdir()] == [True]
    assert backup.main(["--dest", str(tmp_path / "backups2")]) == 1


def test_old_backups_are_pruned_but_the_newest_is_always_kept(tmp_path, live):
    backup = _load_backup()
    dest = tmp_path / "backups"
    now = datetime(2026, 11, 28, 2, 0, 0)
    for days in (30, 20, 10, 1):
        backup.backup(dest, now - timedelta(days=days))
    removed = backup.prune(dest, keep_days=14, now=now)
    assert sorted(path.name for path in removed) == sorted((now - timedelta(days=d)).strftime(backup.STAMP) for d in (30, 20))
    # Even when every backup is old, the newest stays.
    assert len(backup.prune(dest, keep_days=0, now=now + timedelta(days=100))) == 1 and len(list(dest.iterdir())) == 1


def test_restore_puts_the_backup_back_and_keeps_what_it_replaced(tmp_path, live):
    backup = _load_backup()
    learning, _ = live
    dest = tmp_path / "backups"
    saved = backup.backup(dest, datetime(2026, 11, 28, 1, 0, 0))
    with closing(sqlite3.connect(learning)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("INSERT INTO career_runs VALUES (99)")
        conn.commit()
    assert backup.main(["--restore", str(saved), "--dest", str(dest)]) == 2  # needs --yes
    assert backup.main(["--restore", str(saved), "--dest", str(dest), "--yes"]) == 0
    with closing(sqlite3.connect(learning)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM career_runs").fetchone()[0] == 5
    # The replaced data (6 rows) was saved first, so the restore can be undone.
    safety = sorted(path for path in dest.iterdir() if path != saved)[-1]
    with closing(sqlite3.connect(safety / "careeradapt.sqlite3")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM career_runs").fetchone()[0] == 6


def test_a_damaged_backup_is_never_restored(tmp_path, live):
    backup = _load_backup()
    saved = backup.backup(tmp_path / "backups")
    (saved / "accounts.sqlite3").write_bytes(b"not a database")
    assert backup.main(["--restore", str(saved), "--dest", str(tmp_path / "backups"), "--yes"]) == 1
    with closing(sqlite3.connect(live[1])) as conn:
        assert conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1


# --- Deployment files ---

def test_images_never_contain_secrets_or_user_data():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    for pattern in (".env", "data/*.sqlite3", "data/*.sqlite3-*", "backups/", "logs/", "data/learner_state_v1.json"):
        assert pattern in ignored
    git_ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "backups/" in git_ignored and "logs/" in git_ignored
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY .env" not in dockerfile and "USER careeradapt" in dockerfile and "CAREERADAPT_ENV=production" in dockerfile
    assert "/health/ready" in dockerfile


def test_compose_runs_hardened_and_keeps_data_in_a_volume():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert compose.count("read_only: true") == 2 and compose.count("no-new-privileges:true") == 2
    assert "careeradapt-data:/var/lib/careeradapt" in compose and "scripts/backup.py" in compose
    # The server is only reachable through the HTTPS proxy.
    app_block = compose.split("  proxy:")[0]
    assert "ports:" not in app_block and ':-443}:443"' in compose


def test_health_checks_answer_on_internal_addresses_while_other_hosts_are_refused(monkeypatch):
    """Found running docker compose: with CAREERADAPT_ALLOWED_HOSTS set, the container health check (127.0.0.1) and
    Caddy's (app:8000) were refused, so the server never became healthy. Only the two health paths are exempt."""
    import importlib
    import sys

    from backend import config

    monkeypatch.setattr(config, "ALLOWED_HOSTS", ["careeradapt.example.vn"])
    main = importlib.reload(sys.modules["backend.main"])
    try:
        client = TestClient(main.app, base_url="http://127.0.0.1:8000")
        assert client.get("/health").status_code == 200
        assert client.get("/health/ready").status_code == 200
        assert client.get("/health/ready", headers={"host": "app:8000"}).status_code == 200
        assert client.get("/login").status_code == 400
        assert client.get("/api/v1/auth/csrf").status_code == 400
        assert client.post("/health").status_code == 400
        assert TestClient(main.app, base_url="https://careeradapt.example.vn").get("/login").status_code == 200
    finally:
        monkeypatch.setattr(config, "ALLOWED_HOSTS", [])
        importlib.reload(sys.modules["backend.main"])
