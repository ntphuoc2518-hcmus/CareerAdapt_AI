"""Sign in with Facebook, OAuth 2.0 authorization code flow with PKCE and Graph API verification.

Off unless FACEBOOK_APP_ID and FACEBOOK_APP_SECRET are set (also accepts FACEBOOK_CLIENT_ID /
FACEBOOK_CLIENT_SECRET). Only learner accounts may use it; administrators keep signing in with
their password. Access tokens are verified via Graph API /debug_token and /me with appsecret_proof.
A new account is only made from the sign-up tab after the learner ticked the terms box.

The one-time state and the PKCE verifier are kept server-side (accounts database, 10 minutes,
single use) using domain-separated state hashes so Facebook and Google states cannot cross; the
browser only holds an HttpOnly SameSite=Lax cookie with the state.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import sys
import time
from contextlib import closing
from typing import Optional
from urllib.parse import urlencode

import httpx
from dotenv import dotenv_values

from backend import config
from backend.accounts import _connect, _digest

AUTHORIZE_URL = "https://www.facebook.com/v21.0/dialog/oauth"
TOKEN_URL = "https://graph.facebook.com/v21.0/oauth/access_token"
DEBUG_TOKEN_URL = "https://graph.facebook.com/v21.0/debug_token"
ME_URL = "https://graph.facebook.com/v21.0/me"
STATE_SECONDS = 10 * 60
STATE_COOKIE = "careeradapt_fb_oauth"


def _env(*keys: str) -> str:
    for key in keys:
        value = os.getenv(key, "").strip()
        if value:
            return value
    if "pytest" in sys.modules or os.getenv("CAREERADAPT_SKIP_DOTENV") == "1":
        return ""
    env_file = config.BASE_DIR / ".env"
    if not env_file.exists():
        return ""
    values = dotenv_values(env_file)
    for key in keys:
        value = str(values.get(key) or "").strip()
        if value:
            return value
    return ""


def client_id() -> str:
    return _env("FACEBOOK_APP_ID", "FACEBOOK_CLIENT_ID")


def client_secret() -> str:
    return _env("FACEBOOK_APP_SECRET", "FACEBOOK_CLIENT_SECRET")


def enabled() -> bool:
    return bool(client_id() and client_secret())


def _state_key(state: str) -> str:
    return _digest("facebook:" + state)


def _ensure_table() -> None:
    with closing(_connect()) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS oauth_states (
            state_hash TEXT PRIMARY KEY, verifier TEXT NOT NULL, mode TEXT NOT NULL, accept_terms INTEGER NOT NULL,
            created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL)"""
        )


def begin(mode: str, accept_terms: bool, redirect_uri: str) -> tuple[str, str]:
    """Returns (Facebook authorize URL to send the browser to, state for the browser cookie)."""
    _ensure_table()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    now = int(time.time())
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM oauth_states WHERE expires_at <= ?", (now,))
        conn.execute(
            "INSERT INTO oauth_states(state_hash, verifier, mode, accept_terms, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
            (_state_key(state), verifier, mode, 1 if accept_terms else 0, now, now + STATE_SECONDS),
        )
    query = urlencode(
        {
            "client_id": client_id(),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "email,public_profile",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "auth_type": "rerequest",
        }
    )
    return f"{AUTHORIZE_URL}?{query}", state


def take_state(state: str, cookie_state: Optional[str]) -> Optional[dict]:
    """The stored request for this state, once, if it is fresh and started in this browser."""
    if not state or not cookie_state or not secrets.compare_digest(state, cookie_state):
        return None
    _ensure_table()
    hashed = _state_key(state)
    with closing(_connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM oauth_states WHERE state_hash = ? AND expires_at > ?", (hashed, int(time.time()))).fetchone()
        conn.execute("DELETE FROM oauth_states WHERE state_hash = ?", (hashed,))
        conn.commit()
    return dict(row) if row else None


def appsecret_proof(access_token: str) -> str:
    return hmac.new(client_secret().encode("utf-8"), access_token.encode("utf-8"), hashlib.sha256).hexdigest()


def exchange(code: str, verifier: str, redirect_uri: str) -> dict:
    """Trade code for an access token, validate via /debug_token, and read verified profile from /me."""
    with httpx.Client(timeout=10) as http:
        token = http.get(
            TOKEN_URL,
            params={
                "client_id": client_id(),
                "client_secret": client_secret(),
                "redirect_uri": redirect_uri,
                "code": code,
                "code_verifier": verifier,
            },
        )
        if token.status_code != 200 or "access_token" not in token.json():
            raise ValueError("token")
        access_token = str(token.json()["access_token"])
        debug_resp = http.get(
            DEBUG_TOKEN_URL,
            params={"input_token": access_token, "access_token": f"{client_id()}|{client_secret()}"},
        )
        if debug_resp.status_code != 200:
            raise ValueError("debug_token")
        me_resp = http.get(
            ME_URL,
            params={"fields": "id,name,email", "access_token": access_token, "appsecret_proof": appsecret_proof(access_token)},
        )
    if me_resp.status_code != 200:
        raise ValueError("profile")
    return check_claims(debug_resp.json().get("data") or {}, me_resp.json())


def check_claims(token_info: dict, profile: dict) -> dict:
    if token_info.get("is_valid") is not True or str(token_info.get("app_id") or "") != client_id():
        raise ValueError("audience")
    expires_at = int(token_info.get("expires_at") or 0)
    if expires_at > 0 and expires_at <= int(time.time()):
        raise ValueError("expired")
    fb_id = str(profile.get("id") or "").strip()
    if not fb_id:
        raise ValueError("profile")
    if token_info.get("user_id") and str(token_info.get("user_id")) != fb_id:
        raise ValueError("subject")
    email = str(profile.get("email") or "").strip().casefold()
    if not email or "@" not in email:
        raise ValueError("no_email")
    return {"email": email, "name": str(profile.get("name") or "").strip()[:100]}
