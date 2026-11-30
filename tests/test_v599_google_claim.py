"""5.99 (security): signing in with Google into an account whose email was never confirmed.

Someone can sign up with another person's address and choose the password; the account stays unconfirmed because they
cannot open that inbox. When the real owner later signs in with Google (which proves the address), the account must
become theirs alone: the password chosen by the other person stops working, their sessions end, and links already
issued are spent. A normal Google sign-in into a confirmed account changes nothing."""
from __future__ import annotations

import uuid
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from backend import accounts, google_auth
from backend.main import app
from backend.store import store

OTHER_PASSWORD = "Chosen-By-Other-123"


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "client-123.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-secret")
    claims = {"email": f"owner-{uuid.uuid4().hex[:8]}@example.test", "name": "Chủ Email"}
    monkeypatch.setattr(google_auth, "exchange", lambda code, verifier, redirect_uri: dict(claims))
    return claims


def google_sign_in(client: TestClient):
    started = client.get("/api/v1/auth/google/start", follow_redirects=False)
    state = parse_qs(urlsplit(started.headers["location"]).query)["state"][0]
    page = client.get("/api/v1/auth/google/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert page.status_code == 200 and "url=/app" in page.text
    return page


def test_the_address_owner_takes_back_an_account_someone_else_made(google):
    made = accounts.create_account(google["email"], "Người Khác", OTHER_PASSWORD, verified=False)
    other_session, other_csrf = accounts.create_session(made["id"])  # e.g. a server that does not require confirmation
    reset = accounts.create_password_reset(google["email"])
    assert accounts.authenticate(google["email"], OTHER_PASSWORD) is not None

    owner = TestClient(app)
    google_sign_in(owner)

    # The password the other person chose no longer opens the account, and their session is gone.
    assert accounts.authenticate(google["email"], OTHER_PASSWORD) is None
    assert accounts.get_session(other_session, other_csrf) is None
    # A reset link issued before cannot be used to set a password now.
    if reset:
        assert accounts.reset_password(reset[0], "Another-Pass-456") is False
    # The owner is signed in to the same account, now confirmed.
    assert owner.get("/api/v1/auth/me").json()["user"]["id"] == made["id"]
    assert accounts.account_for_external_sign_in(google["email"])["email_verified_at"] is not None
    events = store.db.query("SELECT event FROM security_events WHERE user_id = ?", (made["id"],))
    assert {"event": "UNCONFIRMED_ACCOUNT_CLAIMED"} in events


def test_a_confirmed_learner_keeps_their_password_and_other_sessions(google):
    made = accounts.create_account(google["email"], "Chủ Email", "Own-Strong-Pass-1", verified=True)
    phone_session, phone_csrf = accounts.create_session(made["id"])
    google_sign_in(TestClient(app))
    assert accounts.authenticate(google["email"], "Own-Strong-Pass-1") is not None
    assert accounts.get_session(phone_session, phone_csrf) is not None
    assert accounts.claim_unconfirmed_account(made["id"]) is False


def test_claiming_happens_once():
    made = accounts.create_account(f"once-{uuid.uuid4().hex[:8]}@example.test", "Một Lần", OTHER_PASSWORD, verified=False)
    assert accounts.claim_unconfirmed_account(made["id"]) is True
    assert accounts.claim_unconfirmed_account(made["id"]) is False
    assert accounts.claim_unconfirmed_account(str(uuid.uuid4())) is False
