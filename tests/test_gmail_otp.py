"""Gmail OTP sign-in: mailbox existence check on send, 6-digit verification, single-use & security rules."""
from __future__ import annotations

import smtplib
import uuid

import pytest
from fastapi.testclient import TestClient

from backend import accounts, config, gmail_otp, mailer
from backend.api import auth_routes
from backend.main import app


def _client_with_csrf() -> tuple[TestClient, dict[str, str]]:
    client = TestClient(app)
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, {"X-CSRF-Token": token, "Origin": "http://testserver"}


def _unique_gmail(prefix: str = "learner") -> str:
    return f"{prefix}.{uuid.uuid4().hex[:8]}@gmail.com"


def test_rejects_non_gmail_addresses():
    client, headers = _client_with_csrf()
    for bad in ("user@yahoo.com", "user@example.com", "not-an-email", "a..b@gmail.com", ".abc@gmail.com"):
        res = client.post("/api/v1/auth/gmail/send-code", json={"email": bad}, headers=headers)
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "INVALID_GMAIL"


def test_reports_account_not_found_when_delivery_fails_or_bounces(monkeypatch):
    email = _unique_gmail("missing")
    client, headers = _client_with_csrf()

    # Case 1: mailer reports NOT_FOUND (e.g., SMTP 550 or Gmail bounce).
    monkeypatch.setattr(auth_routes, "send_gmail_otp", lambda *args, **kwargs: (False, "NOT_FOUND"))
    res = client.post("/api/v1/auth/gmail/send-code", json={"email": email}, headers=headers)
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "GMAIL_NOT_FOUND"
    # Failed delivery must discard the OTP so there is no cooldown blocking retry.
    assert gmail_otp.resend_wait_seconds(email) == 0


def test_mailer_detects_smtp_recipient_refused_and_gmail_bounce(monkeypatch):
    email = _unique_gmail("ghost")
    monkeypatch.setenv("CAREERADAPT_SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("CAREERADAPT_SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("CAREERADAPT_SMTP_PASSWORD", "app-pass")

    class RefusingSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self, context=None):
            pass

        def login(self, user, password):
            pass

        def send_message(self, msg):
            raise smtplib.SMTPRecipientsRefused({email: (550, b"5.1.1 The email account does not exist")})

    monkeypatch.setattr(mailer.smtplib, "SMTP", RefusingSMTP)
    ok, reason = mailer.send_gmail_otp(email, "123456")
    assert ok is False and reason == "NOT_FOUND"

    # Case 2: SMTP accepts, then Gmail bounce detector sees mailer-daemon bounce.
    class AcceptingSMTP(RefusingSMTP):
        def send_message(self, msg):
            return {}

    monkeypatch.setattr(mailer.smtplib, "SMTP", AcceptingSMTP)
    monkeypatch.setattr(mailer, "_check_gmail_bounce", lambda *args, **kwargs: True)
    ok2, reason2 = mailer.send_gmail_otp(email, "123456")
    assert ok2 is False and reason2 == "NOT_FOUND"


def test_existing_learner_signs_in_with_gmail_otp_and_code_is_single_use(monkeypatch):
    email = _unique_gmail("existing")
    account = accounts.create_account(email, "Học Viên Gmail", "Strong-Pass-123!", verified=False)
    sent = {}

    def fake_send(recipient, code, expires_minutes=5, language="vi", **_kwargs):
        sent["email"] = recipient
        sent["code"] = code
        return True, "OK"

    monkeypatch.setattr(auth_routes, "send_gmail_otp", fake_send)
    client, headers = _client_with_csrf()

    res = client.post("/api/v1/auth/gmail/send-code", json={"email": email}, headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True and body["is_new_account"] is False
    assert sent["email"] == email and len(sent["code"]) == 6

    # Wrong code fails.
    bad = client.post("/api/v1/auth/gmail/verify-code", json={"email": email, "code": "000000" if sent["code"] != "000000" else "999999"}, headers=headers)
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "GMAIL_OTP_INVALID"

    # Correct code signs in and marks email verified.
    ok = client.post("/api/v1/auth/gmail/verify-code", json={"email": email, "code": sent["code"]}, headers=headers)
    assert ok.status_code == 200
    assert ok.json()["user"]["id"] == account["id"]
    assert "careeradapt_session=" in ok.headers.get("set-cookie", "")
    assert accounts.account_for_external_sign_in(email)["email_verified_at"] is not None

    # Reusing the same code fails.
    client2, headers2 = _client_with_csrf()
    reuse = client2.post("/api/v1/auth/gmail/verify-code", json={"email": email, "code": sent["code"]}, headers=headers2)
    assert reuse.status_code == 400 and reuse.json()["error"]["code"] == "GMAIL_OTP_INVALID"


def test_new_gmail_learner_must_accept_terms_and_gets_verified_account(monkeypatch):
    email = _unique_gmail("newuser")
    sent = {}
    monkeypatch.setattr(auth_routes, "send_gmail_otp", lambda r, c, *a, **kw: (sent.update(code=c) or True, "OK"))
    client, headers = _client_with_csrf()

    res = client.post("/api/v1/auth/gmail/send-code", json={"email": email}, headers=headers)
    assert res.status_code == 200 and res.json()["is_new_account"] is True

    # Missing terms returns 422 WITHOUT burning the valid OTP.
    no_terms = client.post("/api/v1/auth/gmail/verify-code", json={"email": email, "code": sent["code"], "accept_terms": False}, headers=headers)
    assert no_terms.status_code == 422 and no_terms.json()["error"]["code"] == "TERMS_REQUIRED"

    # Accepting terms with the same OTP succeeds and creates a verified student account.
    ok = client.post(
        "/api/v1/auth/gmail/verify-code",
        json={"email": email, "code": sent["code"], "full_name": "Nguyễn Gmail", "accept_terms": True},
        headers=headers,
    )
    assert ok.status_code == 200
    created = accounts.account_for_external_sign_in(email)
    assert created is not None and created["role"] == "student" and created["full_name"] == "Nguyễn Gmail"
    assert created["email_verified_at"] is not None
    assert accounts.get_account_profile(created["id"])["terms_version"] == config.TERMS_VERSION


def test_admin_cannot_use_gmail_otp_and_brute_force_locks_code(monkeypatch):
    admin_email = _unique_gmail("admin")
    accounts.create_account(admin_email, "Quản Trị", "Strong-Pass-123!", role="admin")
    client, headers = _client_with_csrf()
    res = client.post("/api/v1/auth/gmail/send-code", json={"email": admin_email}, headers=headers)
    assert res.status_code == 403 and res.json()["error"]["code"] == "GMAIL_ADMIN_FORBIDDEN"

    learner_email = _unique_gmail("brute")
    accounts.create_account(learner_email, "Học Viên", "Strong-Pass-123!", verified=True)
    sent = {}
    monkeypatch.setattr(auth_routes, "send_gmail_otp", lambda r, c, *a, **kw: (sent.update(code=c) or True, "OK"))
    assert client.post("/api/v1/auth/gmail/send-code", json={"email": learner_email}, headers=headers).status_code == 200
    wrong = "000000" if sent["code"] != "000000" else "999999"
    for attempt in range(gmail_otp.OTP_MAX_ATTEMPTS - 1):
        r = client.post("/api/v1/auth/gmail/verify-code", json={"email": learner_email, "code": wrong}, headers=headers)
        assert r.status_code == 400
    locked = client.post("/api/v1/auth/gmail/verify-code", json={"email": learner_email, "code": wrong}, headers=headers)
    assert locked.status_code == 429 and locked.json()["error"]["code"] == "GMAIL_OTP_TOO_MANY_ATTEMPTS"


def test_register_form_verifies_gmail_with_otp_and_blocks_duplicate(monkeypatch):
    email = _unique_gmail("regotp")
    sent = {}
    monkeypatch.setattr(auth_routes, "send_gmail_otp", lambda r, c, *a, **kw: (sent.update(code=c) or True, "OK"))
    client, headers = _client_with_csrf()

    # Step 1: send OTP with purpose="register"
    res = client.post("/api/v1/auth/gmail/send-code", json={"email": email, "purpose": "register"}, headers=headers)
    assert res.status_code == 200 and res.json()["is_new_account"] is True

    # Wrong OTP during register fails
    wrong = "000000" if sent["code"] != "000000" else "999999"
    bad = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Học Viên Mới",
            "email": email,
            "password": "Strong-Pass-123!",
            "confirm_password": "Strong-Pass-123!",
            "accept_terms": True,
            "gmail_code": wrong,
        },
        headers=headers,
    )
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "GMAIL_OTP_INVALID"

    # Correct OTP creates an immediately verified account
    ok = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Học Viên Mới",
            "email": email,
            "password": "Strong-Pass-123!",
            "confirm_password": "Strong-Pass-123!",
            "accept_terms": True,
            "gmail_code": sent["code"],
        },
        headers=headers,
    )
    assert ok.status_code == 201
    body = ok.json()
    assert body["email_verified"] is True and body["next"] == "login"
    assert accounts.account_for_external_sign_in(email)["email_verified_at"] is not None

    # Requesting a register OTP for an already-registered Gmail returns 409 EMAIL_ALREADY_REGISTERED
    dup = client.post("/api/v1/auth/gmail/send-code", json={"email": email, "purpose": "register"}, headers=headers)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


def test_previous_unexpired_code_stays_valid_after_resend_until_one_is_used():
    email = _unique_gmail("dualcode")
    first_code = gmail_otp.issue_code(email)
    second_code = gmail_otp.issue_code(email)
    assert first_code != second_code or len(first_code) == 6
    # Even after resending, if the first email arrives first, its code still works once:
    assert gmail_otp.verify_code(email, first_code) == "OK"
    # Once consumed, neither code can be used again:
    assert gmail_otp.verify_code(email, second_code) == "INVALID"
    assert gmail_otp.verify_code(email, first_code) == "INVALID"


def test_async_bounce_marks_status_and_blocks_verify():
    email = _unique_gmail("asyncbounce")
    code = gmail_otp.issue_code(email)
    gmail_otp.attach_message_id(email, "<msg-123@gmail.com>")
    client, headers = _client_with_csrf()
    assert client.get("/api/v1/auth/gmail/delivery-status", params={"email": email}).json()["status"] == "SENT"

    assert gmail_otp.mark_bounced(email, "<msg-123@gmail.com>") is True
    poll = client.get("/api/v1/auth/gmail/delivery-status", params={"email": email})
    assert poll.status_code == 400 and poll.json()["error"]["code"] == "GMAIL_NOT_FOUND"
    assert gmail_otp.resend_wait_seconds(email) == 0

    verify = client.post(
        "/api/v1/auth/gmail/verify-code",
        json={"email": email, "code": code, "full_name": "Test", "accept_terms": True},
        headers=headers,
    )
    assert verify.status_code == 400 and verify.json()["error"]["code"] == "GMAIL_NOT_FOUND"


def test_smtp_pool_retries_on_first_transient_disconnect_and_sets_rfc_headers(monkeypatch):
    email = _unique_gmail("firsttry")
    monkeypatch.setenv("CAREERADAPT_SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("CAREERADAPT_SMTP_USER", "sender@gmail.com")
    monkeypatch.setenv("CAREERADAPT_SMTP_PASSWORD", "app-pass")
    monkeypatch.setenv("CAREERADAPT_MAIL_FROM", "CareerAdapt AI <sender@gmail.com>")
    monkeypatch.setenv("CAREERADAPT_GMAIL_BOUNCE_CHECK", "false")

    attempts = {"count": 0, "msg": None}

    class FlakyOnceSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def starttls(self, context=None):
            pass

        def login(self, user, password):
            pass

        def noop(self):
            return (250, b"OK")

        def quit(self):
            pass

        def close(self):
            pass

        def send_message(self, msg):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
            attempts["msg"] = msg
            return {}

    monkeypatch.setattr(mailer, "_ORIG_SMTP", FlakyOnceSMTP)
    monkeypatch.setattr(mailer.smtplib, "SMTP", FlakyOnceSMTP)
    mailer._close_smtp_unlocked()

    ok, reason = mailer.send_gmail_otp(email, "654321")
    assert ok is True and reason == "OK"
    assert attempts["count"] == 2
    msg = attempts["msg"]
    assert msg["Date"] is not None
    assert msg["Message-ID"].endswith("@gmail.com>")
    assert msg.is_multipart()
    mailer._close_smtp_unlocked()


def test_fast_email_precheck_catches_fake_domains_short_gmails_and_cached_bounces(monkeypatch):
    from backend import email_validator

    client, headers = _client_with_csrf()

    # 1. Impossible Gmail (<6 chars or underscore) rejected immediately with GMAIL_NOT_FOUND
    for impossible in ("abc@gmail.com", "test@gmail.com", "a_b_c_d_e_f@gmail.com"):
        r = client.post("/api/v1/auth/email/check", json={"email": impossible, "purpose": "register"}, headers=headers)
        assert r.status_code == 400 and r.json()["error"]["code"] == "GMAIL_NOT_FOUND"

    # 2. Typo & disposable domains rejected immediately with EMAIL_DOMAIN_NOT_FOUND
    for fake_dom in ("phuoc@gmial.com", "user@tempmail.com", "user@10minutemail.com"):
        r = client.post("/api/v1/auth/email/check", json={"email": fake_dom, "purpose": "register"}, headers=headers)
        assert r.status_code == 400 and r.json()["error"]["code"] == "EMAIL_DOMAIN_NOT_FOUND"

    # 3. Domain with no MX record rejected with EMAIL_DOMAIN_NOT_FOUND
    monkeypatch.setattr(email_validator, "_udp_mx_query", lambda domain, server, timeout=1.0: False)
    r_nomx = client.post("/api/v1/auth/email/check", json={"email": "someone@nonexistent-domain-9999.org", "purpose": "register"}, headers=headers)
    assert r_nomx.status_code == 400 and r_nomx.json()["error"]["code"] == "EMAIL_DOMAIN_NOT_FOUND"

    # 4. Known bounced Gmail cached -> rejected instantly without calling send_gmail_otp
    bounced_gmail = _unique_gmail("cachedbounce")
    gmail_otp.record_known_bounce(bounced_gmail)
    called = {"sent": 0}
    monkeypatch.setattr(auth_routes, "send_gmail_otp", lambda *a, **kw: (called.__setitem__("sent", called["sent"] + 1) or True, "OK"))
    r_cached = client.post("/api/v1/auth/gmail/send-code", json={"email": bounced_gmail, "purpose": "register"}, headers=headers)
    assert r_cached.status_code == 400 and r_cached.json()["error"]["code"] == "GMAIL_NOT_FOUND"
    assert called["sent"] == 0


def test_forgot_password_otp_flow_verifies_in_page_and_resets_password(monkeypatch):
    email = _unique_gmail("forgototp")
    acct = accounts.create_account(email, "Quên Mật Khẩu", "Old-Pass-123!", verified=False)
    old_session, _ = accounts.create_session(acct["id"])
    sent = {}

    def fake_reset_otp(recipient, name, code, expires_minutes=10, language="vi"):
        sent["email"] = recipient
        sent["code"] = code
        return True

    monkeypatch.setattr(auth_routes, "send_password_reset_otp", fake_reset_otp)
    client, headers = _client_with_csrf()

    # Unknown email gets clear 404 ACCOUNT_NOT_FOUND
    missing = client.post("/api/v1/auth/password/forgot/send-code", json={"email": _unique_gmail("noaccount")}, headers=headers)
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "ACCOUNT_NOT_FOUND"

    # Registered email receives 6-digit OTP
    ok_send = client.post("/api/v1/auth/password/forgot/send-code", json={"email": email}, headers=headers)
    assert ok_send.status_code == 200 and len(sent["code"]) == 6

    # Wrong OTP fails
    wrong = "000000" if sent["code"] != "000000" else "999999"
    bad = client.post("/api/v1/auth/password/forgot/verify-code", json={"email": email, "code": wrong}, headers=headers)
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "GMAIL_OTP_INVALID"

    # Valid OTP issues single-use reset_token
    ok_verify = client.post("/api/v1/auth/password/forgot/verify-code", json={"email": email, "code": sent["code"]}, headers=headers)
    assert ok_verify.status_code == 200
    reset_token = ok_verify.json()["reset_token"]
    assert len(reset_token) >= 20

    # OTP cannot be reused
    reuse = client.post("/api/v1/auth/password/forgot/verify-code", json={"email": email, "code": sent["code"]}, headers=headers)
    assert reuse.status_code == 400 and reuse.json()["error"]["code"] == "GMAIL_OTP_INVALID"

    # Complete password reset with reset_token -> revokes old sessions and allows login with new password
    reset_res = client.post(
        "/api/v1/auth/password/reset",
        json={"token": reset_token, "new_password": "BrandNew#Pass99", "confirm_password": "BrandNew#Pass99"},
        headers=headers,
    )
    assert reset_res.status_code == 200
    assert accounts.get_session(old_session) is None
    assert accounts.authenticate(email, "BrandNew#Pass99") is not None


def test_login_supports_username_gmail_prefix_and_profile_username_update():
    uname = f"phuoc_{uuid.uuid4().hex[:6]}"
    email = _unique_gmail("unameuser")
    acct = accounts.create_account(email, "Người Dùng Username", "Strong-Pass-123!", verified=True, username=uname)
    client, headers = _client_with_csrf()

    # 0. Entering an @email in the username login form is rejected with 422 USERNAME_ONLY_LOGIN
    rejected_email = client.post("/api/v1/auth/login", json={"username": email, "password": "Strong-Pass-123!"}, headers=headers)
    assert rejected_email.status_code == 422 and rejected_email.json()["error"]["code"] == "USERNAME_ONLY_LOGIN"

    # 1. Login using custom username + password (case-insensitive)
    res = client.post("/api/v1/auth/login", json={"username": uname.upper(), "password": "Strong-Pass-123!"}, headers=headers)
    assert res.status_code == 200
    assert res.json()["user"]["id"] == acct["id"]
    assert res.json()["user"]["username"] == uname

    # 2. Update username via PATCH /api/v1/auth/me
    new_uname = f"new_{uuid.uuid4().hex[:6]}"
    csrf = client.cookies.get("careeradapt_csrf")
    patch = client.patch(
        "/api/v1/auth/me",
        json={"full_name": "Người Dùng Username", "phone": "", "preferred_language": "vi", "username": new_uname},
        headers={"Origin": "http://testserver", "X-CSRF-Token": csrf},
    )
    assert patch.status_code == 200 and patch.json()["user"]["username"] == new_uname

    # 3. Account created without explicit username gets auto-derived unique username and signs in with it
    prefix = f"prefix.{uuid.uuid4().hex[:8]}"
    email2 = f"{prefix}@gmail.com"
    acct2 = accounts.create_account(email2, "Prefix User", "Strong-Pass-123!", verified=True)
    assert acct2["username"] == prefix
    client2, headers2 = _client_with_csrf()
    res2 = client2.post("/api/v1/auth/login", json={"username": prefix, "password": "Strong-Pass-123!"}, headers=headers2)
    assert res2.status_code == 200 and res2.json()["user"]["id"] == acct2["id"]

    # 4. Duplicate username on registration is rejected with 409 USERNAME_TAKEN
    client3, headers3 = _client_with_csrf()
    dup = client3.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Trùng Tên",
            "username": new_uname,
            "email": f"dup-{uuid.uuid4().hex[:8]}@example.test",
            "password": "Strong-Pass-123!",
            "confirm_password": "Strong-Pass-123!",
            "accept_terms": True,
        },
        headers=headers3,
    )
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "USERNAME_TAKEN"


def test_username_policy_enforces_common_web_rules_and_availability():
    client, headers = _client_with_csrf()

    # Valid usernames pass /username/check
    good_name = f"phuoc.{uuid.uuid4().hex[:6]}"
    ok = client.post("/api/v1/auth/username/check", json={"username": good_name}, headers=headers)
    assert ok.status_code == 200 and ok.json()["ok"] is True

    # Invalid cases: too short, too long, starts with digit, ends with symbol, hyphens/spaces/accents, consecutive symbols
    invalid_cases = [
        ("abc", "length"),
        ("a" * 25, "length"),
        ("9phuoc", "start_end"),
        ("_phuoc", "start_end"),
        ("phuoc_", "start_end"),
        ("phuoc-nguyen", "chars"),
        ("phuoc nguyen", "chars"),
        ("phước123", "chars"),
        ("phuoc__nguyen", "consecutive"),
        ("phuoc..nguyen", "consecutive"),
        ("phuoc._nguyen", "consecutive"),
    ]
    for bad_name, expected_rule in invalid_cases:
        res = client.post("/api/v1/auth/username/check", json={"username": bad_name}, headers=headers)
        assert res.status_code == 422, f"Expected 422 for {bad_name}"
        assert expected_rule in res.json()["error"]["details"]["failed_rules"]

    # Reserved system names return USERNAME_RESERVED
    for reserved in ("admin", "Support", "CareerAdapt", "system"):
        res = client.post("/api/v1/auth/username/check", json={"username": reserved}, headers=headers)
        assert res.status_code == 422 and res.json()["error"]["code"] == "USERNAME_RESERVED"

    # Taken username returns 409 USERNAME_TAKEN
    taken = f"taken_{uuid.uuid4().hex[:6]}"
    accounts.create_account(_unique_gmail("owner"), "Chủ Sở Hữu", "Strong-Pass-123!", verified=True, username=taken)
    clash = client.post("/api/v1/auth/username/check", json={"username": taken.upper()}, headers=headers)
    assert clash.status_code == 409 and clash.json()["error"]["code"] == "USERNAME_TAKEN"


def test_login_page_exposes_gmail_otp_form():
    client = TestClient(app)
    html = client.get("/login").text
    assert 'id="open-gmail-login"' in html
    assert 'id="gmail-form"' in html
    assert 'id="gmail-code"' in html
    assert 'id="register-send-code"' in html
    assert 'id="register-otp-grid"' in html
    assert 'id="forgot-otp-grid"' in html
