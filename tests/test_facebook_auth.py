"""Sign in with Facebook: OAuth 2.0 + PKCE, browser-bound single-use state, student-only, 5.99 claim."""
from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from backend import accounts, config, facebook_auth, google_auth
from backend.main import app
from backend.store import store


@pytest.fixture
def facebook(monkeypatch):
    monkeypatch.setenv("FACEBOOK_APP_ID", "fb-app-123")
    monkeypatch.setenv("FACEBOOK_APP_SECRET", "fb-secret-xyz")
    result = {"email": f"fb-{uuid.uuid4().hex[:8]}@example.test", "name": "Trần Facebook"}
    seen = {}

    def fake_exchange(code, verifier, redirect_uri):
        seen.update(code=code, verifier=verifier, redirect_uri=redirect_uri)
        return dict(result)

    monkeypatch.setattr(facebook_auth, "exchange", fake_exchange)
    return result, seen


def start(client: TestClient, **params):
    response = client.get("/api/v1/auth/facebook/start", params=params, follow_redirects=False)
    return response, parse_qs(urlsplit(response.headers.get("location", "")).query)


def finish(client: TestClient, state: str, code: str = "fb-code"):
    return client.get("/api/v1/auth/facebook/callback", params={"code": code, "state": state}, follow_redirects=False)


def test_off_until_configured(monkeypatch):
    monkeypatch.delenv("FACEBOOK_APP_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_APP_SECRET", raising=False)
    monkeypatch.delenv("FACEBOOK_CLIENT_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_CLIENT_SECRET", raising=False)
    client = TestClient(app)
    assert client.get("/api/v1/auth/providers").json()["facebook"] is False
    response, _ = start(client)
    assert response.status_code == 303 and response.headers["location"] == "/login#facebook=unavailable"


def test_start_sends_browser_to_facebook_with_pkce_and_bound_state(facebook):
    client = TestClient(app)
    assert client.get("/api/v1/auth/providers").json()["facebook"] is True
    response, query = start(client)
    assert response.headers["location"].startswith(facebook_auth.AUTHORIZE_URL)
    assert query["client_id"] == ["fb-app-123"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["http://testserver/api/v1/auth/facebook/callback"]
    assert query["scope"] == ["email,public_profile"]
    cookie = response.headers["set-cookie"]
    assert "careeradapt_fb_oauth=" + query["state"][0] in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    assert "fb-secret-xyz" not in response.headers["location"]


def test_existing_learner_signs_in_and_email_becomes_verified(facebook, monkeypatch):
    claims, seen = facebook
    account = accounts.create_account(claims["email"], "Học Viên Facebook", "Strong-Pass-123", verified=False)
    client = TestClient(app)
    _, query = start(client)
    page = finish(client, query["state"][0])
    assert page.status_code == 200 and "url=/app" in page.text
    assert "careeradapt_session=" in page.headers.get("set-cookie", "")
    assert seen["code"] == "fb-code" and seen["redirect_uri"].endswith("/api/v1/auth/facebook/callback")
    assert accounts.account_for_external_sign_in(claims["email"])["email_verified_at"] is not None
    monkeypatch.setattr(config, "REQUIRE_EMAIL_VERIFICATION", True)
    assert client.get("/api/v1/auth/me").json()["user"]["id"] == account["id"]


def test_state_is_single_use_browser_bound_and_isolated_from_google(facebook, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "g-client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "g-secret")
    starter, other = TestClient(app), TestClient(app)
    _, query = start(starter)
    state = query["state"][0]
    assert finish(other, state).headers["location"] == "/login#facebook=expired"
    # A Google state cannot cross into Facebook, nor a Facebook state into Google.
    assert google_auth.take_state(state, state) is None
    g_start = starter.get("/api/v1/auth/google/start", follow_redirects=False)
    g_state = parse_qs(urlsplit(g_start.headers["location"]).query)["state"][0]
    assert facebook_auth.take_state(g_state, g_state) is None

    assert finish(starter, state).headers["location"] == "/login#facebook=no_account"
    assert finish(starter, state).headers["location"] == "/login#facebook=expired"
    assert finish(starter, "forged-state").headers["location"] == "/login#facebook=expired"


def test_sign_in_tab_requires_existing_account_and_sign_up_requires_terms(facebook):
    claims, _ = facebook
    client = TestClient(app)
    _, query = start(client, mode="login")
    assert finish(client, query["state"][0]).headers["location"] == "/login#facebook=no_account"
    assert accounts.find_account_by_email(claims["email"]) is None

    response, _ = start(client, mode="register")
    assert response.headers["location"] == "/login#facebook=terms"

    _, query = start(client, mode="register", accept_terms="true")
    assert finish(client, query["state"][0]).status_code == 200
    made = accounts.account_for_external_sign_in(claims["email"])
    assert made["role"] == "student" and made["email_verified_at"] is not None and made["full_name"] == "Trần Facebook"
    assert accounts.get_account_profile(made["id"])["terms_version"] == config.TERMS_VERSION


def test_admins_disabled_and_no_email_accounts_are_refused(facebook, monkeypatch):
    claims, _ = facebook
    accounts.create_account(claims["email"], "Quản Trị", "Strong-Pass-123", role="admin")
    client = TestClient(app)
    _, query = start(client)
    page = finish(client, query["state"][0])
    assert page.headers["location"] == "/login#facebook=admin" and "careeradapt_session" not in page.headers.get("set-cookie", "")

    disabled_mail = f"disabled-{uuid.uuid4().hex[:8]}@example.test"
    acc = accounts.create_account(disabled_mail, "Bị Khóa", "Strong-Pass-123", role="student")
    with accounts._connect() as conn:
        conn.execute("UPDATE accounts SET disabled = 1 WHERE id = ?", (acc["id"],))
    claims["email"] = disabled_mail
    _, query = start(client)
    assert finish(client, query["state"][0]).headers["location"] == "/login#facebook=failed"

    monkeypatch.setattr(facebook_auth, "exchange", lambda *args: (_ for _ in ()).throw(ValueError("no_email")))
    _, query = start(client)
    assert finish(client, query["state"][0]).headers["location"] == "/login#facebook=no_email"


def test_errors_and_cancel_redirect_back_to_login(facebook, monkeypatch):
    client = TestClient(app)
    assert client.get("/api/v1/auth/facebook/callback", params={"error": "access_denied"}, follow_redirects=False).headers["location"] == "/login#facebook=cancelled"
    monkeypatch.setattr(facebook_auth, "exchange", lambda *args: (_ for _ in ()).throw(ValueError("audience")))
    _, query = start(client)
    assert finish(client, query["state"][0]).headers["location"] == "/login#facebook=failed"


def test_unconfirmed_account_claim_security(facebook):
    claims, _ = facebook
    made = accounts.create_account(claims["email"], "Người Khác", "Other-Pass-123", verified=False)
    other_session, other_csrf = accounts.create_session(made["id"])
    assert accounts.authenticate(claims["email"], "Other-Pass-123") is not None

    owner = TestClient(app)
    _, query = start(owner)
    page = finish(owner, query["state"][0])
    assert page.status_code == 200 and "url=/app" in page.text
    assert accounts.authenticate(claims["email"], "Other-Pass-123") is None
    assert accounts.get_session(other_session, other_csrf) is None
    assert owner.get("/api/v1/auth/me").json()["user"]["id"] == made["id"]
    events = store.db.query("SELECT event FROM security_events WHERE user_id = ?", (made["id"],))
    assert {"event": "UNCONFIRMED_ACCOUNT_CLAIMED"} in events


def test_check_claims_and_appsecret_proof(facebook):
    token = "EAA-sample-token"
    expected_proof = hmac.new(b"fb-secret-xyz", token.encode("utf-8"), hashlib.sha256).hexdigest()
    assert facebook_auth.appsecret_proof(token) == expected_proof

    good_info = {"app_id": "fb-app-123", "is_valid": True, "expires_at": int(time.time()) + 600, "user_id": "101010"}
    good_profile = {"id": "101010", "name": "FB Learner", "email": "FB@Example.test"}
    assert facebook_auth.check_claims(good_info, good_profile) == {"email": "fb@example.test", "name": "FB Learner"}

    for bad_info in ({"app_id": "other"}, {"is_valid": False}, {"expires_at": int(time.time()) - 1}, {"user_id": "999999"}):
        with pytest.raises(ValueError):
            facebook_auth.check_claims({**good_info, **bad_info}, good_profile)
    for bad_profile, err in (({"id": ""}, "profile"), ({"email": ""}, "no_email"), ({"email": "no-at-sign"}, "no_email")):
        with pytest.raises(ValueError, match=err):
            facebook_auth.check_claims(good_info, {**good_profile, **bad_profile})


def test_loopback_127_redirects_to_localhost_public_url_before_setting_state_cookie(facebook, monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", "http://localhost:8000")
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    response = client.get("/api/v1/auth/facebook/start?mode=login", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "http://localhost:8000/api/v1/auth/facebook/start?mode=login"
    assert "careeradapt_fb_oauth=" not in response.headers.get("set-cookie", "")

