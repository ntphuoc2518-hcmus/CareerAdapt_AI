"""5.93 security review: erasure and export cover every learner table, account deletion, terms for older accounts."""
from __future__ import annotations

import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from backend import accounts, config
from backend.database import USER_TABLES
from backend.main import app
from backend.store import store

ROOT = Path(__file__).resolve().parents[1]
PASSWORD = "Strong-Pass-123"


def setup_function():
    store.reset()


def signed_in(role="student", terms=True):
    """A real account with a browser session (cookies + CSRF header)."""
    email = f"sec-{uuid.uuid4().hex[:8]}@example.test"
    account = accounts.create_account(email, "Học Viên Bảo Mật", PASSWORD, role=role, terms_version=config.TERMS_VERSION if terms else None)
    client = TestClient(app)
    client.get("/api/v1/auth/csrf")
    headers = {"Origin": "http://testserver", "X-CSRF-Token": client.cookies.get("careeradapt_csrf")}
    assert client.post("/api/v1/auth/login", headers=headers, json={"email": email, "password": PASSWORD}).status_code == 200
    headers["X-CSRF-Token"] = client.cookies.get("careeradapt_csrf")
    return account, client, headers


def share_and_feedback(client, headers):
    token = client.post("/api/v1/me/public-profile", headers=headers, json={}).json()["path"].rsplit("/", 1)[1]
    assert client.post("/api/v1/feedback", headers=headers, json={"kind": "IDEA", "message": "Thêm chế độ tối nhé"}).status_code == 201
    assert TestClient(app).get(f"/api/v1/public/profile/{token}").status_code == 200
    return token


def test_every_table_with_a_user_id_is_erased():
    """Guard for the future: a new table holding learner rows must be added to the erasure list."""
    owned = {row["name"] for row in store.db.query("SELECT name FROM sqlite_master WHERE type = 'table'")
             if any(col["name"] == "user_id" for col in store.db.query(f"PRAGMA table_info({row['name']})"))}
    # user_locks: removed on release; contributors: erased separately in purge_user; security_events: kept on purpose as
    # the security audit trail (refused access, the erasure itself), as the privacy policy says.
    shared = {"user_locks", "contributors", "security_events"}
    assert owned - shared <= {table for table, _ in USER_TABLES}, sorted(owned - shared - {table for table, _ in USER_TABLES})


def test_erasing_learning_data_stops_the_shared_link_and_removes_feedback():
    account, client, headers = signed_in()
    token = share_and_feedback(client, headers)
    assert client.delete("/api/v1/me/data", headers=headers).status_code == 200
    assert TestClient(app).get(f"/api/v1/public/profile/{token}").status_code == 404
    for table in ("feedback", "public_profiles", "reminder_emails"):
        assert store.db.one(f"SELECT COUNT(*) AS n FROM {table} WHERE user_id = ?", (account["id"],))["n"] == 0


def test_the_export_includes_everything_the_learner_owns():
    account, client, headers = signed_in()
    share_and_feedback(client, headers)
    data = client.get("/api/v1/me/export", headers=headers).json()
    for key in ("lesson_notes", "study_sessions", "reminder_preferences", "reminders", "feedback", "public_profile_links", "reminder_emails"):
        assert key in data
    assert data["feedback"][0]["message"] == "Thêm chế độ tối nhé" and len(data["public_profile_links"]) == 1
    assert "token_hash" not in str(data["public_profile_links"])


def test_a_learner_deletes_the_account_after_typing_its_email():
    account, client, headers = signed_in()
    token = share_and_feedback(client, headers)
    wrong = client.request("DELETE", "/api/v1/auth/me", headers=headers, json={"confirm_email": "someone@else.test"})
    assert wrong.status_code == 422 and wrong.json()["error"]["code"] == "CONFIRM_EMAIL_MISMATCH"
    done = client.request("DELETE", "/api/v1/auth/me", headers=headers, json={"confirm_email": account["email"].upper()})
    assert done.status_code == 200 and done.json() == {"ok": True}
    assert accounts.find_account_by_email(account["email"]) is None
    assert client.get("/api/v1/auth/me").status_code == 401
    assert TestClient(app).get(f"/api/v1/public/profile/{token}").status_code == 404
    again = TestClient(app)
    again.get("/api/v1/auth/csrf")
    login = again.post("/api/v1/auth/login", headers={"Origin": "http://testserver", "X-CSRF-Token": again.cookies.get("careeradapt_csrf")},
                       json={"email": account["email"], "password": PASSWORD})
    assert login.status_code == 401


def test_an_administrator_cannot_delete_their_own_account_here():
    account, client, headers = signed_in(role="admin")
    refused = client.request("DELETE", "/api/v1/auth/me", headers=headers, json={"confirm_email": account["email"]})
    assert refused.status_code == 403 and accounts.find_account_by_email(account["email"]) is not None


def test_an_older_account_is_asked_to_accept_the_current_terms():
    account, client, headers = signed_in(terms=False)
    user = client.get("/api/v1/auth/me").json()["user"]
    assert user["terms_version"] is None and user["terms_current"] == config.TERMS_VERSION
    accepted = client.post("/api/v1/auth/me/accept-terms", headers=headers).json()["user"]
    assert accepted["terms_version"] == config.TERMS_VERSION and accepted["terms_accepted_at"]
    assert TestClient(app).post("/api/v1/auth/me/accept-terms", headers={"Origin": "http://testserver"}).status_code in (401, 403)


def test_the_terms_dialog_cannot_be_dismissed_except_by_accepting_or_signing_out():
    core = (ROOT / "frontend" / "js" / "core.js").read_text(encoding="utf-8")
    main = (ROOT / "frontend" / "js" / "main.js").read_text(encoding="utf-8")
    assert 'if (root.dataset.locked === "true") return;' in core
    assert 'root.dataset.locked = "true";' in main and 'user.role !== "student"' in main and "/auth/me/accept-terms" in main


def test_servers_started_by_tests_never_read_the_developers_env_file():
    """Found while testing 5.93: a test server (its own process, so not "pytest") loaded the real .env, used the
    developer's SMTP and required email verification. Every test server environment now sets the switch."""
    config_text = (ROOT / "backend" / "config.py").read_text(encoding="utf-8")
    assert 'os.getenv("CAREERADAPT_SKIP_DOTENV") != "1"' in config_text
    for name in ("test_multiprocess.py", "test_ui_e2e.py"):
        source = (ROOT / "tests" / name).read_text(encoding="utf-8")
        assert source.count('"CAREERADAPT_SKIP_DOTENV": "1"') == source.count('if not key.startswith("CAREERADAPT_")'), name
