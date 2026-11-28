"""Sign in with Google (5.92), OAuth 2.0 authorization code flow with PKCE.

Off unless GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are set. Only learner accounts may use it; administrators keep
signing in with their password. Google must report the address as verified. A new account is only made from the
sign-up tab, after the learner ticked the terms box, and counts as email-confirmed (Google confirmed it).

The one-time state and the PKCE verifier are kept server-side (accounts database, 10 minutes, single use); the
browser only holds a cookie with the state, so a callback that did not start in this browser is refused.
"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
from contextlib import closing
from typing import Optional
from urllib.parse import urlencode

import httpx

from backend.accounts import _connect, _digest

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
STATE_SECONDS = 10 * 60
STATE_COOKIE = "careeradapt_oauth"


def client_id() -> str:
    return os.getenv("GOOGLE_CLIENT_ID", "").strip()


def enabled() -> bool:
    return bool(client_id() and os.getenv("GOOGLE_CLIENT_SECRET", "").strip())


def _ensure_table() -> None:
    with closing(_connect()) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS oauth_states (
            state_hash TEXT PRIMARY KEY, verifier TEXT NOT NULL, mode TEXT NOT NULL, accept_terms INTEGER NOT NULL,
            created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL)""")


def begin(mode: str, accept_terms: bool, redirect_uri: str) -> tuple[str, str]:
    """Returns (Google URL to send the browser to, state for the browser cookie)."""
    _ensure_table()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    now = int(time.time())
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM oauth_states WHERE expires_at <= ?", (now,))
        conn.execute("INSERT INTO oauth_states(state_hash, verifier, mode, accept_terms, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (_digest(state), verifier, mode, 1 if accept_terms else 0, now, now + STATE_SECONDS))
    query = urlencode({"client_id": client_id(), "redirect_uri": redirect_uri, "response_type": "code", "scope": "openid email profile",
                       "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account"})
    return f"{AUTHORIZE_URL}?{query}", state


def take_state(state: str, cookie_state: Optional[str]) -> Optional[dict]:
    """The stored request for this state, once, if it is fresh and started in this browser."""
    if not state or not cookie_state or not secrets.compare_digest(state, cookie_state):
        return None
    _ensure_table()
    with closing(_connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM oauth_states WHERE state_hash = ? AND expires_at > ?", (_digest(state), int(time.time()))).fetchone()
        conn.execute("DELETE FROM oauth_states WHERE state_hash = ?", (_digest(state),))
        conn.commit()
    return dict(row) if row else None


def exchange(code: str, verifier: str, redirect_uri: str) -> dict:
    """Trade the code for an ID token and have Google check it. Returns the verified claims; raises ValueError."""
    with httpx.Client(timeout=10) as http:
        token = http.post(TOKEN_URL, data={"code": code, "client_id": client_id(), "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", ""),
                                           "redirect_uri": redirect_uri, "grant_type": "authorization_code", "code_verifier": verifier})
        if token.status_code != 200 or "id_token" not in token.json():
            raise ValueError("token")
        info = http.get(TOKENINFO_URL, params={"id_token": token.json()["id_token"]})
    if info.status_code != 200:
        raise ValueError("tokeninfo")
    return check_claims(info.json())


def check_claims(claims: dict) -> dict:
    if claims.get("aud") != client_id() or claims.get("iss") not in ISSUERS:
        raise ValueError("audience")
    if int(claims.get("exp", 0)) <= int(time.time()):
        raise ValueError("expired")
    if str(claims.get("email_verified")).lower() != "true" or not claims.get("email"):
        raise ValueError("unverified")
    return {"email": str(claims["email"]).strip().casefold(), "name": str(claims.get("name") or "").strip()[:100]}
