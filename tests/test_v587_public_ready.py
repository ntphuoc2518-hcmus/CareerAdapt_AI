"""5.87 public readiness: email confirmation, consent to the terms, the terms page, learner view of resources."""
from __future__ import annotations

import re
import sqlite3
import uuid
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from backend import accounts, config
from backend.api import auth_routes
from backend.main import app

ORIGIN = {"Origin": "http://testserver"}
STRONG = "Strong-Pass-123"


@pytest.fixture(autouse=True)
def reset_throttles():
    with closing(accounts._connect()) as conn:
        conn.execute("DELETE FROM registration_attempts")
        conn.execute("DELETE FROM login_attempts")


@pytest.fixture
def mails(monkeypatch):
    """Capture confirmation links instead of sending them."""
    sent = []
    monkeypatch.setattr(auth_routes, "send_email_verification", lambda email, name, link, language="vi": sent.append((email, link)))
    return sent


@pytest.fixture
def required(monkeypatch):
    monkeypatch.setattr(config, "REQUIRE_EMAIL_VERIFICATION", True)


def _client():
    client = TestClient(app)
    client.get("/api/v1/auth/csrf")
    return client


def _headers(client):
    return {**ORIGIN, "X-CSRF-Token": client.cookies.get("careeradapt_csrf")}


def _email():
    return f"verify-{uuid.uuid4().hex[:10]}@example.test"


def _register(client, email, **extra):
    body = {"email": email, "full_name": "Kiểm Thử Xác Nhận", "password": STRONG, "confirm_password": STRONG, "accept_terms": True, **extra}
    return client.post("/api/v1/auth/register", headers=_headers(client), json=body)


def _login(client, email, password=STRONG):
    return client.post("/api/v1/auth/login", headers=_headers(client), json={"email": email, "password": password})


def _token(link: str) -> str:
    match = re.search(r"/login#verify=([A-Za-z0-9_-]+)$", link)
    assert match, link
    return match.group(1)


def test_no_account_without_agreeing_to_the_terms():
    client, email = _client(), _email()
    response = _register(client, email, accept_terms=False)
    assert response.status_code == 422 and response.json()["error"]["code"] == "TERMS_REQUIRED"
    assert accounts.find_account_by_email(email) is None
    assert _register(client, email, accept_terms=None).status_code == 422


def test_the_accepted_terms_version_is_recorded(mails):
    client, email = _client(), _email()
    assert _register(client, email).status_code == 201
    user = _login(client, email).json()["user"]
    assert user["terms_version"] == config.TERMS_VERSION and user["terms_accepted_at"]


def test_without_the_requirement_a_new_account_signs_in_but_is_still_sent_a_link(mails):
    client, email = _client(), _email()
    body = _register(client, email).json()
    assert body["next"] == "login" and [address for address, _ in mails] == [email]
    response = _login(client, email)
    assert response.status_code == 200 and response.json()["user"]["email_verified"] is False


def test_with_the_requirement_sign_in_waits_for_the_link(mails, required):
    client, email = _client(), _email()
    assert _register(client, email).json()["next"] == "verify_email"
    blocked = _login(client, email)
    assert blocked.status_code == 403 and blocked.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"
    assert "careeradapt_session" not in blocked.cookies
    # A wrong password says nothing about the confirmation state.
    assert _login(client, email, "Wrong-Pass-123").json()["error"]["code"] == "INVALID_CREDENTIALS"
    token = _token(mails[-1][1])
    assert client.post("/api/v1/auth/email/verify", headers=_headers(client), json={"token": token}).json() == {"ok": True}
    signed_in = _login(client, email)
    assert signed_in.status_code == 200 and signed_in.json()["user"]["email_verified"] is True
    # Single use.
    again = client.post("/api/v1/auth/email/verify", headers=_headers(client), json={"token": token})
    assert again.status_code == 400 and again.json()["error"]["code"] == "VERIFY_TOKEN_INVALID"


def test_only_the_newest_link_works_and_resend_never_reveals_accounts(mails, required):
    client, email = _client(), _email()
    _register(client, email)
    first = _token(mails[-1][1])
    unknown = client.post("/api/v1/auth/email/resend", headers=_headers(client), json={"email": _email()})
    known = client.post("/api/v1/auth/email/resend", headers=_headers(client), json={"email": email})
    assert unknown.json() == known.json() == {"ok": True, "expires_in_hours": 24} and len(mails) == 2
    assert client.post("/api/v1/auth/email/verify", headers=_headers(client), json={"token": first}).status_code == 400
    assert client.post("/api/v1/auth/email/verify", headers=_headers(client), json={"token": _token(mails[-1][1])}).status_code == 200
    # A confirmed address gets no more links.
    client.post("/api/v1/auth/email/resend", headers=_headers(client), json={"email": email})
    assert len(mails) == 2


def test_resend_is_rate_limited(mails):
    client = _client()
    codes = [client.post("/api/v1/auth/email/resend", headers=_headers(client), json={"email": _email()}).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


def test_a_used_password_reset_link_also_confirms_the_email(mails, required, monkeypatch):
    resets = []
    monkeypatch.setattr(auth_routes, "send_password_reset", lambda email, name, link, language="vi": resets.append(link))
    client, email = _client(), _email()
    _register(client, email)
    client.post("/api/v1/auth/password/forgot", headers=_headers(client), json={"email": email})
    token = resets[-1].split("#reset=")[1]
    new = "Another-Pass-456"
    assert client.post("/api/v1/auth/password/reset", headers=_headers(client), json={"token": token, "new_password": new, "confirm_password": new}).status_code == 200
    assert _login(client, email, new).status_code == 200


def test_accounts_made_by_an_administrator_are_trusted(required):
    email = _email()
    accounts.create_account(email, "Quản Trị Thử", STRONG, role="admin")
    assert _login(_client(), email).status_code == 200


def test_accounts_from_before_the_upgrade_count_as_confirmed(tmp_path, monkeypatch):
    """The migration only adds columns and a table; existing accounts keep signing in."""
    path = tmp_path / "old_accounts.sqlite3"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript("""
            CREATE TABLE accounts (id TEXT PRIMARY KEY, email TEXT NOT NULL COLLATE NOCASE UNIQUE, full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('student', 'admin')), password_hash TEXT NOT NULL, created_at INTEGER NOT NULL,
                disabled INTEGER NOT NULL DEFAULT 0 CHECK(disabled IN (0, 1)));
        """)
        conn.execute("INSERT INTO accounts VALUES ('u1', 'old@example.test', 'Người Cũ', 'student', ?, 1700000000, 0)", (accounts.PASSWORD_HASH.hash(STRONG),))
        conn.commit()
    monkeypatch.setattr(accounts, "DB_PATH", path)
    accounts.initialize_database()
    accounts.initialize_database()  # running it again changes nothing
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute("SELECT email_verified_at, terms_version FROM accounts WHERE id = 'u1'").fetchone() == (1700000000, None)
        assert conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name = 'email_verifications'").fetchone()[0] == 1
    monkeypatch.setattr(config, "REQUIRE_EMAIL_VERIFICATION", True)
    assert accounts.authenticate("old@example.test", STRONG)["email_verified"] is True


def test_the_terms_page_is_public_bilingual_and_matches_the_accepted_version():
    client = TestClient(app)
    page = client.get("/chinh-sach")
    assert page.status_code == 200 and "script-src 'self'" in page.headers["content-security-policy"]
    html = page.text
    assert 'data-legal="vi"' in html and 'data-legal="en"' in html
    assert 'id="dieu-khoan"' in html and 'id="quyen-rieng-tu"' in html and 'id="terms"' in html and 'id="privacy"' in html
    assert html.count(f"Version {config.TERMS_VERSION}") == 1 and html.count(f"Phiên bản {config.TERMS_VERSION}") == 1
    sign_up = client.get("/login").text
    assert 'id="register-terms"' in sign_up and "/chinh-sach#dieu-khoan" in sign_up and "/chinh-sach#quyen-rieng-tu" in sign_up


def test_learners_do_not_see_the_reviewers_source_note():
    from v4_helpers import ADMIN, STUDENT, client

    items = client.get("/api/v1/learning-resources", headers=STUDENT).json()["items"]
    assert items and all("source_note" not in item for item in items)
    admin_items = client.get("/api/v1/admin/resources", headers=ADMIN).json()
    admin_items = admin_items.get("items", admin_items) if isinstance(admin_items, dict) else admin_items
    assert any(item.get("source_note") for item in admin_items)
