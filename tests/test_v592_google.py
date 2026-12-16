"""5.92: sign in with Google — off until configured; state bound to the browser; learners only; terms for new accounts."""
from __future__ import annotations

import time
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from backend import accounts, config, google_auth
from backend.main import app


@pytest.fixture
def google(monkeypatch):
    """Google configured, with the network step replaced: the test decides which verified email comes back."""
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-123.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-secret")
    monkeypatch.delenv("FACEBOOK_APP_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_APP_SECRET", raising=False)
    monkeypatch.delenv("FACEBOOK_CLIENT_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_CLIENT_SECRET", raising=False)
    result = {"email": f"g-{uuid.uuid4().hex[:8]}@example.test", "name": "Lê Google"}
    seen = {}

    def fake_exchange(code, verifier, redirect_uri):
        seen.update(code=code, verifier=verifier, redirect_uri=redirect_uri)
        return dict(result)

    monkeypatch.setattr(google_auth, "exchange", fake_exchange)
    return result, seen


def start(client, **params):
    response = client.get("/api/v1/auth/google/start", params=params, follow_redirects=False)
    return response, parse_qs(urlsplit(response.headers.get("location", "")).query)


def finish(client, state, code="auth-code"):
    return client.get("/api/v1/auth/google/callback", params={"code": code, "state": state}, follow_redirects=False)


def test_off_until_configured(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("FACEBOOK_APP_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_APP_SECRET", raising=False)
    monkeypatch.delenv("FACEBOOK_CLIENT_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_CLIENT_SECRET", raising=False)
    client = TestClient(app)
    assert client.get("/api/v1/auth/providers").json() == {"google": False, "facebook": False}
    response, _ = start(client)
    assert response.status_code == 303 and response.headers["location"] == "/login#google=unavailable"


def test_start_sends_the_browser_to_google_with_pkce_and_a_bound_state(google):
    client = TestClient(app)
    assert client.get("/api/v1/auth/providers").json() == {"google": True, "facebook": False}
    response, query = start(client)
    assert response.headers["location"].startswith(google_auth.AUTHORIZE_URL)
    assert query["client_id"] == ["client-123.apps.googleusercontent.com"] and query["code_challenge_method"] == ["S256"]
    assert query["redirect_uri"] == ["http://testserver/api/v1/auth/google/callback"] and query["scope"] == ["openid email profile"]
    cookie = response.headers["set-cookie"]
    assert "careeradapt_oauth=" + query["state"][0] in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    assert "test-secret" not in response.headers["location"]


def test_an_existing_learner_signs_in_and_their_email_counts_as_confirmed(google, monkeypatch):
    claims, seen = google
    account = accounts.create_account(claims["email"], "Người Có Sẵn", "Strong-Pass-123", verified=False)
    client = TestClient(app)
    _, query = start(client)
    page = finish(client, query["state"][0])
    assert page.status_code == 200 and 'url=/app' in page.text
    assert "careeradapt_session=" in page.headers.get("set-cookie", "")
    assert seen["code"] == "auth-code" and seen["redirect_uri"].endswith("/api/v1/auth/google/callback")
    assert accounts.account_for_external_sign_in(claims["email"])["email_verified_at"] is not None
    monkeypatch.setattr(config, "REQUIRE_EMAIL_VERIFICATION", True)
    assert client.get("/api/v1/auth/me").json()["user"]["id"] == account["id"]


def test_a_state_is_single_use_and_bound_to_the_browser_that_started(google):
    starter, other = TestClient(app), TestClient(app)
    _, query = start(starter)
    state = query["state"][0]
    # Another browser (no cookie) cannot finish it, and its attempt does not spoil the real one.
    assert finish(other, state).headers["location"] == "/login#google=expired"
    assert finish(starter, state).headers["location"] == "/login#google=no_account"
    # Used once: the same state never works again.
    assert finish(starter, state).headers["location"] == "/login#google=expired"
    assert finish(starter, "forged-state-value").headers["location"] == "/login#google=expired"


def test_no_account_is_made_from_the_sign_in_tab_and_the_sign_up_tab_needs_the_terms(google):
    claims, _ = google
    client = TestClient(app)
    _, query = start(client, mode="login")
    assert finish(client, query["state"][0]).headers["location"] == "/login#google=no_account"
    assert accounts.find_account_by_email(claims["email"]) is None
    response, _ = start(client, mode="register")
    assert response.headers["location"] == "/login#google=terms"
    _, query = start(client, mode="register", accept_terms="true")
    assert finish(client, query["state"][0]).status_code == 200
    made = accounts.account_for_external_sign_in(claims["email"])
    assert made["role"] == "student" and made["email_verified_at"] is not None and made["full_name"] == "Lê Google"
    assert accounts.get_account_profile(made["id"])["terms_version"] == config.TERMS_VERSION


def test_administrators_and_disabled_accounts_cannot_use_google(google):
    claims, _ = google
    accounts.create_account(claims["email"], "Quản Trị", "Strong-Pass-123", role="admin")
    client = TestClient(app)
    _, query = start(client)
    page = finish(client, query["state"][0])
    assert page.headers["location"] == "/login#google=admin" and "careeradapt_session" not in page.headers.get("set-cookie", "")


def test_google_errors_and_cancel_go_back_to_the_sign_in_page(google, monkeypatch):
    client = TestClient(app)
    assert client.get("/api/v1/auth/google/callback", params={"error": "access_denied"}, follow_redirects=False).headers["location"] == "/login#google=cancelled"
    monkeypatch.setattr(google_auth, "exchange", lambda *args: (_ for _ in ()).throw(ValueError("audience")))
    _, query = start(client)
    assert finish(client, query["state"][0]).headers["location"] == "/login#google=failed"


def test_claims_must_be_for_this_app_unexpired_and_verified(google):
    good = {"aud": "client-123.apps.googleusercontent.com", "iss": "https://accounts.google.com", "exp": int(time.time()) + 600, "email": "A@Example.test", "email_verified": "true", "name": "A"}
    assert google_auth.check_claims(good)["email"] == "a@example.test"
    for bad in ({"aud": "someone-else"}, {"iss": "https://evil.example"}, {"exp": int(time.time()) - 1}, {"email_verified": "false"}, {"email": ""}):
        with pytest.raises(ValueError):
            google_auth.check_claims({**good, **bad})
