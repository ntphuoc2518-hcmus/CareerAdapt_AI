"""Gmail OTP sign-in with real mailbox delivery check.

Sends a 6-digit one-time verification code to a @gmail.com / @googlemail.com address.
If the mail server refuses delivery (or Gmail bounces the address as non-existent), the
challenge is discarded/marked bounced and the endpoint reports that the Gmail account does not exist.
"""
from __future__ import annotations

import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from typing import Optional

from backend.accounts import _connect, _digest

OTP_DIGITS = 6
OTP_TTL_SECONDS = 5 * 60
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN_SECONDS = 8
OTP_RATE_WINDOW_SECONDS = 15 * 60
OTP_MAX_REQUESTS_PER_IP = 12
BOUNCE_CACHE_SECONDS = 24 * 60 * 60

# RFC-compatible Gmail local-part (letters, digits, dot, plus, hyphen, underscore; no leading/trailing/double dots).
_GMAIL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._+-]{0,62}[a-z0-9])?@(?:gmail|googlemail)\.com$")

_EXTRA_COLUMNS = {
    "prev_code_hash": "TEXT",
    "prev_expires_at": "INTEGER",
    "delivery_state": "TEXT NOT NULL DEFAULT 'SENT'",
    "message_id": "TEXT",
}


def normalize_gmail(raw: str) -> Optional[str]:
    """Return lowercased Gmail address if valid, else None."""
    email = (raw or "").strip().casefold()
    if not email or len(email) > 254 or ".." in email.split("@")[0]:
        return None
    if not _GMAIL_RE.fullmatch(email):
        return None
    return email


def _ensure_tables() -> None:
    with closing(_connect()) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS gmail_login_codes (
                email TEXT PRIMARY KEY,
                code_hash TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                used_at INTEGER,
                prev_code_hash TEXT,
                prev_expires_at INTEGER,
                delivery_state TEXT NOT NULL DEFAULT 'SENT',
                message_id TEXT
            );
            CREATE TABLE IF NOT EXISTS gmail_otp_requests (
                key_hash TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS gmail_otp_requests_window ON gmail_otp_requests(key_hash, created_at);
            CREATE TABLE IF NOT EXISTS bounced_emails (
                email TEXT PRIMARY KEY,
                bounced_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS password_reset_codes (
                email TEXT PRIMARY KEY,
                code_hash TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                used_at INTEGER,
                prev_code_hash TEXT,
                prev_expires_at INTEGER
            );
        """)
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(gmail_login_codes)")}
        for col, ddl in _EXTRA_COLUMNS.items():
            if col not in existing:
                try:
                    conn.execute(f"ALTER TABLE gmail_login_codes ADD COLUMN {col} {ddl}")
                except sqlite3.OperationalError:
                    pass


def begin_otp_request(ip: str) -> bool:
    """Rate limit OTP sends per IP address."""
    _ensure_tables()
    now = int(time.time())
    cutoff = now - OTP_RATE_WINDOW_SECONDS
    key = _digest(f"gmail_otp_ip:{ip or 'unknown'}")
    limit = 60 if (ip in ("127.0.0.1", "::1", "localhost") and os.getenv("CAREERADAPT_ENV", "development").lower() != "production") else OTP_MAX_REQUESTS_PER_IP
    with closing(_connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM gmail_otp_requests WHERE created_at <= ?", (cutoff,))
        count = conn.execute(
            "SELECT COUNT(*) AS c FROM gmail_otp_requests WHERE key_hash = ? AND created_at > ?",
            (key, cutoff),
        ).fetchone()["c"]
        if count >= limit:
            conn.commit()
            return False
        conn.execute("INSERT INTO gmail_otp_requests(key_hash, created_at) VALUES (?, ?)", (key, now))
        conn.commit()
    return True


def resend_wait_seconds(email: str) -> int:
    """Seconds left before another OTP can be requested for this Gmail address."""
    _ensure_tables()
    now = int(time.time())
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT created_at, used_at, delivery_state FROM gmail_login_codes WHERE email = ?",
            (email,),
        ).fetchone()
    if not row or row["used_at"] is not None or row["delivery_state"] == "BOUNCED":
        return 0
    elapsed = now - int(row["created_at"])
    return max(0, OTP_RESEND_COOLDOWN_SECONDS - elapsed)


def issue_code(email: str) -> str:
    """Create and store a fresh 6-digit OTP, preserving any still-unexpired previous code."""
    _ensure_tables()
    code = f"{secrets.randbelow(10 ** OTP_DIGITS):0{OTP_DIGITS}d}"
    now = int(time.time())
    code_hash = _digest(f"gmail_otp:{email}:{code}")
    with closing(_connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM gmail_login_codes WHERE expires_at <= ?", (now,))
        prev = conn.execute(
            "SELECT code_hash, expires_at, used_at, delivery_state FROM gmail_login_codes WHERE email = ?",
            (email,),
        ).fetchone()
        keep_prev_hash = None
        keep_prev_exp = None
        if prev and prev["used_at"] is None and prev["delivery_state"] != "BOUNCED" and int(prev["expires_at"]) > now:
            keep_prev_hash = prev["code_hash"]
            keep_prev_exp = int(prev["expires_at"])
        conn.execute(
            """INSERT INTO gmail_login_codes(
                   email, code_hash, created_at, expires_at, attempts, used_at,
                   prev_code_hash, prev_expires_at, delivery_state, message_id
               )
               VALUES (?, ?, ?, ?, 0, NULL, ?, ?, 'SENT', NULL)
               ON CONFLICT(email) DO UPDATE SET
                   code_hash = excluded.code_hash,
                   created_at = excluded.created_at,
                   expires_at = excluded.expires_at,
                   attempts = 0,
                   used_at = NULL,
                   prev_code_hash = excluded.prev_code_hash,
                   prev_expires_at = excluded.prev_expires_at,
                   delivery_state = 'SENT',
                   message_id = NULL""",
            (email, code_hash, now, now + OTP_TTL_SECONDS, keep_prev_hash, keep_prev_exp),
        )
        conn.commit()
    return code


def attach_message_id(email: str, message_id: str) -> None:
    """Record the outbound Message-ID for async bounce matching."""
    _ensure_tables()
    with closing(_connect()) as conn:
        conn.execute(
            "UPDATE gmail_login_codes SET message_id = ? WHERE email = ? AND used_at IS NULL",
            (message_id, email),
        )


def record_known_bounce(email: str) -> None:
    """Remember a bounced/non-existent email address so repeat attempts fail in <1ms."""
    if not email:
        return
    _ensure_tables()
    now = int(time.time())
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM bounced_emails WHERE bounced_at <= ?", (now - BOUNCE_CACHE_SECONDS,))
        conn.execute(
            """INSERT INTO bounced_emails(email, bounced_at) VALUES (?, ?)
               ON CONFLICT(email) DO UPDATE SET bounced_at = excluded.bounced_at""",
            (email.strip().casefold(), now),
        )


def is_known_bounced(email: str) -> bool:
    """Return True if this email bounced within the cache TTL."""
    if not email:
        return False
    _ensure_tables()
    cutoff = int(time.time()) - BOUNCE_CACHE_SECONDS
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT 1 FROM bounced_emails WHERE email = ? AND bounced_at > ?",
            (email.strip().casefold(), cutoff),
        ).fetchone()
    return row is not None


def mark_bounced(email: str, message_id: Optional[str] = None) -> bool:
    """Mark an active OTP as bounced (non-existent Gmail mailbox) and cache it."""
    _ensure_tables()
    record_known_bounce(email)
    with closing(_connect()) as conn:
        if message_id:
            cur = conn.execute(
                "UPDATE gmail_login_codes SET delivery_state = 'BOUNCED' WHERE email = ? AND message_id = ? AND used_at IS NULL",
                (email, message_id),
            )
        else:
            cur = conn.execute(
                "UPDATE gmail_login_codes SET delivery_state = 'BOUNCED' WHERE email = ? AND used_at IS NULL",
                (email,),
            )
        return cur.rowcount > 0


def delivery_status(email: str) -> str:
    """Return 'BOUNCED', 'SENT', or 'NONE' for the latest OTP of this Gmail address."""
    _ensure_tables()
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT delivery_state, used_at, expires_at FROM gmail_login_codes WHERE email = ?",
            (email,),
        ).fetchone()
    if not row:
        return "NONE"
    if row["delivery_state"] == "BOUNCED":
        return "BOUNCED"
    if row["used_at"] is not None or int(row["expires_at"]) <= int(time.time()):
        return "NONE"
    return row["delivery_state"] or "SENT"


def discard_code(email: str) -> None:
    """Remove an active OTP (used when synchronous delivery fails so the user can retry immediately)."""
    _ensure_tables()
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM gmail_login_codes WHERE email = ?", (email,))


def verify_code(email: str, code: str) -> str:
    """Validate and consume a 6-digit OTP.

    Returns:
        "OK"                - valid code (now consumed)
        "BOUNCED"           - mailbox bounced as non-existent
        "TOO_MANY_ATTEMPTS" - exceeded max wrong guesses
        "INVALID"           - missing, expired, already used, or wrong code
    """
    _ensure_tables()
    cleaned = (code or "").strip()
    if not re.fullmatch(rf"\d{{{OTP_DIGITS}}}", cleaned):
        return "INVALID"
    now = int(time.time())
    candidate = _digest(f"gmail_otp:{email}:{cleaned}")
    with closing(_connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """SELECT code_hash, expires_at, attempts, used_at,
                      prev_code_hash, prev_expires_at, delivery_state
               FROM gmail_login_codes WHERE email = ?""",
            (email,),
        ).fetchone()
        if not row:
            conn.commit()
            return "INVALID"
        if row["delivery_state"] == "BOUNCED":
            conn.commit()
            return "BOUNCED"
        if row["used_at"] is not None or int(row["expires_at"]) <= now:
            conn.commit()
            return "INVALID"
        attempts = int(row["attempts"])
        if attempts >= OTP_MAX_ATTEMPTS:
            conn.commit()
            return "TOO_MANY_ATTEMPTS"

        matches_current = secrets.compare_digest(row["code_hash"], candidate)
        matches_prev = bool(
            row["prev_code_hash"]
            and row["prev_expires_at"]
            and int(row["prev_expires_at"]) > now
            and secrets.compare_digest(row["prev_code_hash"], candidate)
        )
        if not (matches_current or matches_prev):
            new_attempts = attempts + 1
            conn.execute(
                "UPDATE gmail_login_codes SET attempts = ? WHERE email = ?",
                (new_attempts, email),
            )
            conn.commit()
            return "TOO_MANY_ATTEMPTS" if new_attempts >= OTP_MAX_ATTEMPTS else "INVALID"
        conn.execute(
            "UPDATE gmail_login_codes SET used_at = ?, prev_code_hash = NULL, prev_expires_at = NULL WHERE email = ?",
            (now, email),
        )
        conn.commit()
    return "OK"


RESET_OTP_TTL_SECONDS = 10 * 60


def reset_otp_wait_seconds(email: str) -> int:
    """Seconds left before another password-reset OTP can be requested for this email."""
    _ensure_tables()
    now = int(time.time())
    key = email.strip().casefold()
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT created_at, used_at FROM password_reset_codes WHERE email = ?",
            (key,),
        ).fetchone()
    if not row or row["used_at"] is not None:
        return 0
    return max(0, OTP_RESEND_COOLDOWN_SECONDS - (now - int(row["created_at"])))


def issue_reset_otp(email: str) -> str:
    """Create and store a 6-digit password-reset OTP, keeping any still-valid previous code."""
    _ensure_tables()
    key = email.strip().casefold()
    code = f"{secrets.randbelow(10 ** OTP_DIGITS):0{OTP_DIGITS}d}"
    now = int(time.time())
    code_hash = _digest(f"pw_reset_otp:{key}:{code}")
    with closing(_connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM password_reset_codes WHERE expires_at <= ?", (now,))
        prev = conn.execute(
            "SELECT code_hash, expires_at, used_at FROM password_reset_codes WHERE email = ?",
            (key,),
        ).fetchone()
        keep_prev_hash = None
        keep_prev_exp = None
        if prev and prev["used_at"] is None and int(prev["expires_at"]) > now:
            keep_prev_hash = prev["code_hash"]
            keep_prev_exp = int(prev["expires_at"])
        conn.execute(
            """INSERT INTO password_reset_codes(
                   email, code_hash, created_at, expires_at, attempts, used_at, prev_code_hash, prev_expires_at
               )
               VALUES (?, ?, ?, ?, 0, NULL, ?, ?)
               ON CONFLICT(email) DO UPDATE SET
                   code_hash = excluded.code_hash,
                   created_at = excluded.created_at,
                   expires_at = excluded.expires_at,
                   attempts = 0,
                   used_at = NULL,
                   prev_code_hash = excluded.prev_code_hash,
                   prev_expires_at = excluded.prev_expires_at""",
            (key, code_hash, now, now + RESET_OTP_TTL_SECONDS, keep_prev_hash, keep_prev_exp),
        )
        conn.commit()
    return code


def discard_reset_otp(email: str) -> None:
    _ensure_tables()
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM password_reset_codes WHERE email = ?", (email.strip().casefold(),))


def verify_reset_otp(email: str, code: str) -> str:
    """Validate and consume a 6-digit password-reset OTP ('OK' | 'TOO_MANY_ATTEMPTS' | 'INVALID')."""
    _ensure_tables()
    key = email.strip().casefold()
    cleaned = (code or "").strip()
    if not re.fullmatch(rf"\d{{{OTP_DIGITS}}}", cleaned):
        return "INVALID"
    now = int(time.time())
    candidate = _digest(f"pw_reset_otp:{key}:{cleaned}")
    with closing(_connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT code_hash, expires_at, attempts, used_at, prev_code_hash, prev_expires_at FROM password_reset_codes WHERE email = ?",
            (key,),
        ).fetchone()
        if not row or row["used_at"] is not None or int(row["expires_at"]) <= now:
            conn.commit()
            return "INVALID"
        attempts = int(row["attempts"])
        if attempts >= OTP_MAX_ATTEMPTS:
            conn.commit()
            return "TOO_MANY_ATTEMPTS"
        matches_current = secrets.compare_digest(row["code_hash"], candidate)
        matches_prev = bool(
            row["prev_code_hash"]
            and row["prev_expires_at"]
            and int(row["prev_expires_at"]) > now
            and secrets.compare_digest(row["prev_code_hash"], candidate)
        )
        if not (matches_current or matches_prev):
            new_attempts = attempts + 1
            conn.execute("UPDATE password_reset_codes SET attempts = ? WHERE email = ?", (new_attempts, key))
            conn.commit()
            return "TOO_MANY_ATTEMPTS" if new_attempts >= OTP_MAX_ATTEMPTS else "INVALID"
        conn.execute(
            "UPDATE password_reset_codes SET used_at = ?, prev_code_hash = NULL, prev_expires_at = NULL WHERE email = ?",
            (now, key),
        )
        conn.commit()
    return "OK"
