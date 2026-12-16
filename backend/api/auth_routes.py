"""Browser account and session endpoints.

Errors return {"error": {"code", "message", "details"}} with a stable code so the
browser can show the message in the learner's language.
"""
from __future__ import annotations

import os
import re
import sqlite3
import secrets
from datetime import datetime, timezone
from typing import Literal, Optional
from urllib.parse import urlsplit

import logging

from fastapi import APIRouter, BackgroundTasks, File, Request, Response, UploadFile, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from backend.accounts import (
    PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, PASSWORD_RULES, USERNAME_LOGIN_RE, USERNAME_MAX_LENGTH, USERNAME_MIN_LENGTH, USERNAME_RE, account_for_reset_token, RESET_TOKEN_SECONDS, SESSION_SECONDS, authenticate, authenticate_by_username, begin_login_attempt, begin_registration_attempt,
    begin_reset_request, begin_verify_request, change_password, count_active_sessions, create_email_verification, find_account_by_username, username_policy_failures, verify_email, VERIFY_TOKEN_SECONDS, clear_login_failures, create_account, create_password_reset,
    create_session, get_account_profile, get_session, password_policy_failures, reset_password,
    revoke_other_sessions, revoke_session, update_account_profile,
)
from backend.accounts import avatar_version, delete_avatar, get_avatar, set_avatar
from backend.auth import session_cookie_name
from backend.avatar import MAX_UPLOAD_BYTES as AVATAR_MAX_BYTES, AvatarError, process_avatar
from backend import config
from backend.mailer import prewarm_mail, send_email_verification, send_gmail_otp, send_password_reset, send_password_reset_otp

logger = logging.getLogger("careeradapt.auth")

router = APIRouter(prefix="/auth", tags=["Accounts & Sessions"])
CSRF_COOKIE = "careeradapt_csrf"
EMAIL_PATTERN = r"[^\s@]+@[^\s@]+\.[^\s@]+"
PHONE_PATTERN = r"[0-9+()\-. ]{0,20}"


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class LoginRequest(BaseModel):
    username: Optional[str] = Field(default=None, min_length=1, max_length=100)
    email: Optional[str] = Field(default=None, min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class Registration(Credentials):
    full_name: str = Field(min_length=2, max_length=100)
    username: Optional[str] = Field(default=None, max_length=30)
    confirm_password: Optional[str] = Field(default=None, max_length=256)
    preferred_language: Literal["vi", "en"] = "vi"
    # 5.87: the learner ticks "I agree to the terms of use and privacy policy"; without it no account is made.
    accept_terms: bool = False
    # Optional 6-digit Gmail OTP when verifying a real Gmail address during sign-up.
    gmail_code: Optional[str] = Field(default=None, max_length=12)


class AccountDeletion(BaseModel):
    confirm_email: str = Field(min_length=3, max_length=254)


class EmailToken(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class ResendVerification(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    preferred_language: Optional[Literal["vi", "en"]] = None


class ProfileUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(default="", max_length=20)
    preferred_language: Literal["vi", "en"] = "vi"
    username: Optional[str] = Field(default=None, max_length=30)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)


class ForgotPassword(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    preferred_language: Optional[Literal["vi", "en"]] = None


class ForgotPasswordVerifyOtp(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    code: str = Field(min_length=6, max_length=12)


class PasswordReset(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)


class GmailCodeRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    preferred_language: Literal["vi", "en"] = "vi"
    purpose: Literal["register"] = "register"


class EmailPrecheckRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    purpose: Literal["login", "register"] = "register"


class UsernameCheckRequest(BaseModel):
    username: str = Field(min_length=1, max_length=60)


def _error(status_code: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": {"code": code, "message": message, "details": details}})


def _password_error(password: str, confirm: Optional[str], email: str = "", full_name: str = "") -> Optional[JSONResponse]:
    failures = password_policy_failures(password, email, full_name)
    if failures:
        return _error(422, "PASSWORD_POLICY", "Mật khẩu chưa đáp ứng đủ yêu cầu bảo mật.", {"failed_rules": failures})
    if confirm is not None and confirm != password:
        return _error(422, "PASSWORD_MISMATCH", "Mật khẩu nhập lại không khớp.")
    return None


def cookie_is_secure() -> bool:
    return os.getenv("CAREERADAPT_ENV", "development").lower() == "production"


def cookie_name(name: str) -> str:
    return f"__Host-{name}" if cookie_is_secure() else name


def set_session_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    secure = cookie_is_secure()
    response.set_cookie(
        key=session_cookie_name(), value=session_token, max_age=SESSION_SECONDS,
        httponly=True, secure=secure, samesite="strict", path="/",
    )
    response.set_cookie(
        key=cookie_name(CSRF_COOKIE), value=csrf_token, max_age=SESSION_SECONDS,
        httponly=False, secure=secure, samesite="strict", path="/",
    )
    response.headers["Cache-Control"] = "no-store"


def _iso(timestamp: Optional[int]) -> Optional[str]:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat() if timestamp else None


def _is_contributor(user_id: str) -> bool:
    from backend.contributions import is_contributor

    return is_contributor(user_id)


def safe_user(account: dict) -> dict:
    user = {"id": account["id"], "email": account["email"], "full_name": account["full_name"], "role": account["role"],
            # Changes whenever the picture changes, so the browser fetches the new one.
            "avatar_version": avatar_version(account["id"]),
            # Granted by an administrator; shows the "Đóng góp câu hỏi" page.
            "contributor": account["role"] == "admin" or _is_contributor(account["id"]),
            "active_sessions": count_active_sessions(account["id"])}
    profile = get_account_profile(account["id"])
    if profile:
        user.update({
            "username": profile.get("username") or "",
            "phone": profile.get("phone") or "",
            "preferred_language": profile.get("preferred_language") or "vi",
            "created_at": _iso(profile.get("created_at")),
            "last_login_at": _iso(profile.get("last_login_at")),
            "password_changed_at": _iso(profile.get("password_changed_at")),
            "email_verified": profile.get("email_verified_at") is not None,
            "terms_version": profile.get("terms_version"),
            "terms_accepted_at": _iso(profile.get("terms_accepted_at")),
            # 5.93: the page asks again when the accepted version is not the current one.
            "terms_current": config.TERMS_VERSION,
        })
    return user


def _session_account(request: Request) -> Optional[dict]:
    token = request.cookies.get(session_cookie_name())
    return get_session(token) if token else None


def _unauthenticated() -> JSONResponse:
    return _error(401, "UNAUTHENTICATED", "Bạn cần đăng nhập để tiếp tục.")


@router.get("/csrf")
def issue_csrf_cookie(response: Response) -> dict:
    prewarm_mail()
    token = secrets.token_urlsafe(32)
    response.set_cookie(
        key=cookie_name(CSRF_COOKIE), value=token, max_age=60 * 60,
        httponly=False, secure=cookie_is_secure(), samesite="strict", path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"csrf_token": token}


def _username_error_response(raw: str, exclude_user_id: Optional[str] = None) -> tuple[Optional[str], Optional[JSONResponse]]:
    cleaned = raw.strip().casefold()
    failures = username_policy_failures(raw)
    if failures:
        if "reserved" in failures and len(failures) == 1:
            return None, _error(422, "USERNAME_RESERVED", "Tên đăng nhập này thuộc danh sách dành riêng của hệ thống. Vui lòng chọn tên khác.", {"failed_rules": failures})
        return None, _error(
            422,
            "INVALID_USERNAME",
            "Tên đăng nhập chưa đúng quy tắc (4–24 ký tự, bắt đầu bằng chữ cái, chỉ dùng a–z, 0–9, dấu chấm hoặc gạch dưới, không lặp dấu liên tiếp).",
            {"failed_rules": failures},
        )
    owner = find_account_by_username(cleaned)
    if owner and owner["id"] != exclude_user_id:
        return None, _error(409, "USERNAME_TAKEN", "Tên đăng nhập này đã được sử dụng. Vui lòng chọn tên khác.")
    return cleaned, None


@router.post("/username/check")
def check_username_availability(body: UsernameCheckRequest, request: Request):
    """Instant (<5ms) check for standard username rules + availability."""
    current = _session_account(request)
    cleaned, problem = _username_error_response(body.username, exclude_user_id=current["id"] if current else None)
    if problem is not None:
        return problem
    return {"ok": True, "username": cleaned, "min_length": USERNAME_MIN_LENGTH, "max_length": USERNAME_MAX_LENGTH}
@router.get("/password-policy")
def password_policy() -> dict:
    return {"rules": [rule_id for rule_id, _ in PASSWORD_RULES], "min_length": PASSWORD_MIN_LENGTH, "max_length": PASSWORD_MAX_LENGTH}


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: Registration, request: Request, background: BackgroundTasks):
    """Create a learner account. No session is started: the learner confirms the email (when required) and signs in."""
    ip = request.client.host if request.client else "unknown"
    if not begin_registration_attempt(ip):
        return _error(429, "RATE_LIMITED", "Đã vượt quá số lần tạo tài khoản cho phép. Vui lòng thử lại sau.")
    email = body.email.strip().casefold()
    if not re.fullmatch(EMAIL_PATTERN, email):
        return _error(422, "INVALID_EMAIL", "Vui lòng nhập địa chỉ email hợp lệ.")
    from backend import email_validator, gmail_otp

    validated_email, err_code, err_msg = email_validator.validate_any_email(email)
    if err_code:
        return _error(400 if err_code in ("GMAIL_NOT_FOUND", "EMAIL_DOMAIN_NOT_FOUND") else 422, err_code, err_msg or "Vui lòng nhập địa chỉ email hợp lệ.")
    email = validated_email or email
    if gmail_otp.is_known_bounced(email):
        return _error(400, "GMAIL_NOT_FOUND", "Không thể gửi mã xác thực tới địa chỉ này. Tài khoản Gmail không tồn tại hoặc không thể nhận thư.")
    full_name = body.full_name.strip()
    if len(full_name) < 2:
        return _error(422, "INVALID_NAME", "Họ và tên cần có ít nhất 2 ký tự.")
    clean_username: Optional[str] = None
    if body.username is not None and body.username.strip():
        clean_username, uname_problem = _username_error_response(body.username)
        if uname_problem is not None:
            return uname_problem
    problem = _password_error(body.password, body.confirm_password, email, full_name)
    if problem:
        return problem
    if not body.accept_terms:
        return _error(422, "TERMS_REQUIRED", "Bạn cần đồng ý với Điều khoản sử dụng và Chính sách quyền riêng tư để tạo tài khoản.")
    gmail_verified = False
    if body.gmail_code is not None and body.gmail_code.strip():
        from backend import gmail_otp

        gmail_email = gmail_otp.normalize_gmail(email)
        if not gmail_email:
            return _error(422, "INVALID_GMAIL", "Vui lòng nhập địa chỉ Gmail hợp lệ (kết thúc bằng @gmail.com).")
        verdict = gmail_otp.verify_code(gmail_email, body.gmail_code)
        if verdict == "BOUNCED":
            return _error(400, "GMAIL_NOT_FOUND", "Không thể gửi mã xác thực tới địa chỉ này. Tài khoản Gmail không tồn tại hoặc không thể nhận thư.")
        if verdict == "TOO_MANY_ATTEMPTS":
            return _error(429, "GMAIL_OTP_TOO_MANY_ATTEMPTS", "Bạn đã nhập sai mã quá nhiều lần. Vui lòng yêu cầu mã xác thực mới.")
        if verdict != "OK":
            return _error(400, "GMAIL_OTP_INVALID", "Mã xác thực không đúng hoặc đã hết hạn. Vui lòng kiểm tra lại hoặc gửi mã mới.")
        gmail_verified = True
    try:
        account = create_account(email, full_name, body.password, role="student", verified=gmail_verified, terms_version=config.TERMS_VERSION, username=clean_username)
    except sqlite3.IntegrityError:
        return _error(400, "REGISTRATION_FAILED", "Không thể tạo tài khoản với thông tin này.")
    update_account_profile(account["id"], full_name, "", body.preferred_language)
    if not gmail_verified:
        _send_verification(account["email"], request, background, body.preferred_language)
    return {"user": {"email": account["email"], "username": account.get("username") or "", "full_name": account["full_name"]},
            "next": "login" if gmail_verified else ("verify_email" if config.REQUIRE_EMAIL_VERIFICATION else "login"),
            "email_verified": gmail_verified}


def _send_verification(email: str, request: Request, background: BackgroundTasks, language: Optional[str] = None) -> None:
    """Issue a confirmation link and mail it after the response. Silent when the account needs none."""
    issued = create_email_verification(email)
    if not issued:
        return
    token, account = issued
    base = public_base_url(request)
    if base is None:
        logger.error("Email confirmation requested but CAREERADAPT_PUBLIC_URL is not set in production; no email was sent.")
        return
    # Like the reset link, the token rides in the fragment so it never reaches server logs or referrers.
    background.add_task(send_email_verification, account["email"], account["full_name"], f"{base}/login#verify={token}",
                        language or account.get("preferred_language") or "vi")


@router.get("/providers")
def sign_in_providers() -> dict:
    """Which outside sign-in buttons the login page shows (5.92)."""
    from backend import facebook_auth, google_auth

    return {"google": google_auth.enabled(), "facebook": facebook_auth.enabled()}


def _google_redirect_uri(request: Request) -> Optional[str]:
    base = public_base_url(request)
    return f"{base}/api/v1/auth/google/callback" if base else None


def _to_login(code: str) -> RedirectResponse:
    response = RedirectResponse(f"/login#google={code}", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(cookie_name("careeradapt_oauth"), path="/api/v1/auth/google")
    return response


def _loopback_host_redirect(request: Request) -> Optional[RedirectResponse]:
    """Keep OAuth state cookies on the same loopback host as CAREERADAPT_PUBLIC_URL (localhost vs 127.0.0.1)."""
    base = public_base_url(request)
    if not base or cookie_is_secure():
        return None
    target = urlsplit(base)
    if target.hostname in {"localhost", "127.0.0.1"} and request.url.hostname in {"localhost", "127.0.0.1"} and target.netloc != request.url.netloc:
        suffix = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(f"{base}{request.url.path}{suffix}", status_code=303)
    return None


@router.get("/google/start")
def google_start(request: Request, mode: Literal["login", "register"] = "login", accept_terms: bool = False):
    from backend import google_auth

    hop = _loopback_host_redirect(request)
    if hop:
        return hop
    redirect_uri = _google_redirect_uri(request)
    if not google_auth.enabled() or not redirect_uri:
        return _to_login("unavailable")
    if mode == "register" and not accept_terms:
        return _to_login("terms")
    url, state = google_auth.begin(mode, accept_terms, redirect_uri)
    response = RedirectResponse(url, status_code=303)
    # Lax, not Strict: the browser must send it back when Google redirects to the callback.
    response.set_cookie(cookie_name("careeradapt_oauth"), state, max_age=google_auth.STATE_SECONDS, httponly=True,
                        secure=cookie_is_secure(), samesite="lax", path="/api/v1/auth/google")
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    from backend import google_auth
    from backend.accounts import account_for_external_sign_in, claim_unconfirmed_account, mark_email_verified

    if error:
        return _to_login("cancelled")
    pending = google_auth.take_state(state, request.cookies.get(cookie_name("careeradapt_oauth")))
    redirect_uri = _google_redirect_uri(request)
    if not pending or not code or not redirect_uri or not google_auth.enabled():
        return _to_login("expired")
    try:
        claims = google_auth.exchange(code, pending["verifier"], redirect_uri)
    except (ValueError, OSError) as failure:
        logger.warning("Google sign-in refused: %s", failure)
        return _to_login("failed")
    account = account_for_external_sign_in(claims["email"])
    if account and account["disabled"]:
        return _to_login("failed")
    if account and account["role"] != "student":
        # Administrators sign in with their password only.
        return _to_login("admin")
    if not account:
        if pending["mode"] != "register" or not pending["accept_terms"]:
            return _to_login("no_account")
        name = claims["name"] if len(claims["name"]) >= 2 else claims["email"].split("@")[0][:100]
        created = create_account(claims["email"], name, secrets.token_urlsafe(48), role="student", verified=True, terms_version=config.TERMS_VERSION)
        account = account_for_external_sign_in(created["email"])
    # 5.99 (security): an account nobody confirmed may have been made by someone else with this address; the
    # address owner gets it back with a fresh password, and every session of the person who made it ends.
    if account["email_verified_at"] is None and claim_unconfirmed_account(account["id"]):
        from uuid import UUID
        from backend.store import store

        store.log_security_event(UUID(account["id"]), "UNCONFIRMED_ACCOUNT_CLAIMED", "Đăng nhập Google vào tài khoản chưa xác nhận email: đã đặt mật khẩu mới và đăng xuất mọi phiên cũ.")
    mark_email_verified(account["id"])
    token, csrf_token = create_session(account["id"])
    # A small page that moves on to /app by itself: the session cookie is SameSite=Strict, so the browser only sends
    # it on a navigation that starts on this site, not on the redirect chain that began at Google.
    page = HTMLResponse('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=/app"><title>CareerAdapt AI</title><a href="/app">CareerAdapt AI</a>')
    set_session_cookies(page, token, csrf_token)
    page.delete_cookie(cookie_name("careeradapt_oauth"), path="/api/v1/auth/google")
    page.headers["Content-Security-Policy"] = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    return page


def _facebook_redirect_uri(request: Request) -> Optional[str]:
    base = public_base_url(request)
    return f"{base}/api/v1/auth/facebook/callback" if base else None


def _to_facebook_login(code: str) -> RedirectResponse:
    response = RedirectResponse(f"/login#facebook={code}", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(cookie_name("careeradapt_fb_oauth"), path="/api/v1/auth/facebook")
    return response


@router.get("/facebook/start")
def facebook_start(request: Request, mode: Literal["login", "register"] = "login", accept_terms: bool = False):
    from backend import facebook_auth

    hop = _loopback_host_redirect(request)
    if hop:
        return hop
    redirect_uri = _facebook_redirect_uri(request)
    if not facebook_auth.enabled() or not redirect_uri:
        return _to_facebook_login("unavailable")
    if mode == "register" and not accept_terms:
        return _to_facebook_login("terms")
    url, state = facebook_auth.begin(mode, accept_terms, redirect_uri)
    response = RedirectResponse(url, status_code=303)
    # Lax, not Strict: the browser must send it back when Facebook redirects to the callback.
    response.set_cookie(cookie_name("careeradapt_fb_oauth"), state, max_age=facebook_auth.STATE_SECONDS, httponly=True,
                        secure=cookie_is_secure(), samesite="lax", path="/api/v1/auth/facebook")
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/facebook/callback")
def facebook_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    from backend import facebook_auth
    from backend.accounts import account_for_external_sign_in, claim_unconfirmed_account, mark_email_verified

    if error:
        return _to_facebook_login("cancelled")
    pending = facebook_auth.take_state(state, request.cookies.get(cookie_name("careeradapt_fb_oauth")))
    redirect_uri = _facebook_redirect_uri(request)
    if not pending or not code or not redirect_uri or not facebook_auth.enabled():
        return _to_facebook_login("expired")
    try:
        claims = facebook_auth.exchange(code, pending["verifier"], redirect_uri)
    except ValueError as failure:
        if str(failure) == "no_email":
            return _to_facebook_login("no_email")
        logger.warning("Facebook sign-in refused: %s", failure)
        return _to_facebook_login("failed")
    except OSError as failure:
        logger.warning("Facebook sign-in failed: %s", failure)
        return _to_facebook_login("failed")
    account = account_for_external_sign_in(claims["email"])
    if account and account["disabled"]:
        return _to_facebook_login("failed")
    if account and account["role"] != "student":
        return _to_facebook_login("admin")
    if not account:
        if pending["mode"] != "register" or not pending["accept_terms"]:
            return _to_facebook_login("no_account")
        name = claims["name"] if len(claims["name"]) >= 2 else claims["email"].split("@")[0][:100]
        created = create_account(claims["email"], name, secrets.token_urlsafe(48), role="student", verified=True, terms_version=config.TERMS_VERSION)
        account = account_for_external_sign_in(created["email"])
    if account["email_verified_at"] is None and claim_unconfirmed_account(account["id"]):
        from uuid import UUID
        from backend.store import store

        store.log_security_event(UUID(account["id"]), "UNCONFIRMED_ACCOUNT_CLAIMED", "Đăng nhập Facebook vào tài khoản chưa xác nhận email: đã đặt mật khẩu mới và đăng xuất mọi phiên cũ.")
    mark_email_verified(account["id"])
    token, csrf_token = create_session(account["id"])
    page = HTMLResponse('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=/app"><title>CareerAdapt AI</title><a href="/app">CareerAdapt AI</a>')
    set_session_cookies(page, token, csrf_token)
    page.delete_cookie(cookie_name("careeradapt_fb_oauth"), path="/api/v1/auth/facebook")
    page.headers["Content-Security-Policy"] = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    return page


@router.post("/email/check")
def email_precheck(body: EmailPrecheckRequest):
    """Fast (<60ms) pre-check of email syntax, Gmail rules, DNS MX records, bounce cache, and duplicate registration."""
    from backend import email_validator, gmail_otp
    from backend.accounts import account_for_external_sign_in

    prewarm_mail()
    normalized, err_code, err_msg = email_validator.validate_any_email(body.email)
    if err_code:
        return _error(400 if err_code in ("GMAIL_NOT_FOUND", "EMAIL_DOMAIN_NOT_FOUND") else 422, err_code, err_msg or "Vui lòng nhập địa chỉ email hợp lệ.")
    assert normalized is not None
    if gmail_otp.is_known_bounced(normalized):
        return _error(400, "GMAIL_NOT_FOUND", "Không thể gửi mã xác thực tới địa chỉ này. Tài khoản Gmail không tồn tại hoặc không thể nhận thư.")
    account = account_for_external_sign_in(normalized)
    if body.purpose == "register" and account:
        return _error(409, "EMAIL_ALREADY_REGISTERED", "Email này đã được đăng ký. Hãy chuyển sang đăng nhập.")
    return {
        "ok": True,
        "email": normalized,
        "is_gmail": normalized.endswith(("@gmail.com", "@googlemail.com")),
        "exists": account is not None,
    }


@router.post("/gmail/send-code")
def gmail_send_code(body: GmailCodeRequest, request: Request):
    """Send a 6-digit login code to a Gmail address and verify that the mailbox can receive mail."""
    from backend import email_validator, gmail_otp
    from backend.accounts import account_for_external_sign_in

    email, gmail_err = email_validator.validate_gmail_address(body.email)
    if gmail_err == "GMAIL_NOT_FOUND":
        return _error(400, "GMAIL_NOT_FOUND", "Không thể gửi mã xác thực tới địa chỉ này. Tài khoản Gmail không tồn tại hoặc không thể nhận thư.")
    if not email:
        return _error(422, "INVALID_GMAIL", "Vui lòng nhập địa chỉ Gmail hợp lệ (kết thúc bằng @gmail.com).")
    if gmail_otp.is_known_bounced(email):
        return _error(400, "GMAIL_NOT_FOUND", "Không thể gửi mã xác thực tới địa chỉ này. Tài khoản Gmail không tồn tại hoặc không thể nhận thư.")
    ip = request.client.host if request.client else "unknown"
    if not gmail_otp.begin_otp_request(ip):
        return _error(429, "RATE_LIMITED", "Bạn đã yêu cầu quá nhiều lần. Vui lòng thử lại sau.")

    account = account_for_external_sign_in(email)
    if body.purpose == "register" and account:
        return _error(409, "EMAIL_ALREADY_REGISTERED", "Email Gmail này đã được đăng ký. Hãy chuyển sang đăng nhập.")
    if account and account["disabled"]:
        return _error(403, "ACCOUNT_DISABLED", "Tài khoản này đã bị vô hiệu hóa.")
    if account and account["role"] != "student":
        return _error(403, "GMAIL_ADMIN_FORBIDDEN", "Tài khoản quản trị chỉ đăng nhập bằng mật khẩu.")

    wait = gmail_otp.resend_wait_seconds(email)
    if wait > 0:
        return _error(
            429,
            "GMAIL_OTP_COOLDOWN",
            "Vui lòng đợi ít giây trước khi gửi lại mã xác thực.",
            {"wait_seconds": wait, "is_new_account": account is None},
        )

    code = gmail_otp.issue_code(email)
    delivered, reason = send_gmail_otp(
        email,
        code,
        gmail_otp.OTP_TTL_SECONDS // 60,
        body.preferred_language,
        verify_mailbox=(account is None),
    )
    if not delivered:
        gmail_otp.discard_code(email)
        if reason == "NOT_FOUND":
            gmail_otp.record_known_bounce(email)
        return _error(
            400,
            "GMAIL_NOT_FOUND",
            "Không thể gửi mã xác thực tới địa chỉ này. Tài khoản Gmail không tồn tại hoặc không thể nhận thư.",
            {"reason": reason},
        )
    return {
        "ok": True,
        "email": email,
        "expires_in_seconds": gmail_otp.OTP_TTL_SECONDS,
        "resend_cooldown_seconds": gmail_otp.OTP_RESEND_COOLDOWN_SECONDS,
        "is_new_account": account is None,
    }


@router.get("/gmail/delivery-status")
def gmail_delivery_status(email: str = ""):
    """Lightweight poll used by the sign-in UI right after sending an OTP to catch async Gmail bounces."""
    from backend import gmail_otp

    normalized = gmail_otp.normalize_gmail(email)
    if not normalized:
        return {"status": "INVALID"}
    state = gmail_otp.delivery_status(normalized)
    if state == "BOUNCED":
        return _error(
            400,
            "GMAIL_NOT_FOUND",
            "Không thể gửi mã xác thực tới địa chỉ này. Tài khoản Gmail không tồn tại hoặc không thể nhận thư.",
        )
    return {"status": state}


@router.post("/email/verify")
def confirm_email(body: EmailToken):
    if not verify_email(body.token):
        return _error(400, "VERIFY_TOKEN_INVALID", "Liên kết xác nhận email không hợp lệ hoặc đã hết hạn.")
    return {"ok": True}


@router.post("/email/resend")
def resend_verification(body: ResendVerification, request: Request, background: BackgroundTasks):
    """Same answer whether or not the address has an unconfirmed account, so it cannot be used to find accounts."""
    ip = request.client.host if request.client else "unknown"
    if not begin_verify_request(ip):
        return _error(429, "RATE_LIMITED", "Bạn đã yêu cầu quá nhiều lần. Vui lòng thử lại sau.")
    email = body.email.strip().casefold()
    if re.fullmatch(EMAIL_PATTERN, email):
        _send_verification(email, request, background, body.preferred_language)
    return {"ok": True, "expires_in_hours": VERIFY_TOKEN_SECONDS // 3600}


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response):
    ip = request.client.host if request.client else "unknown"
    if body.username is not None:
        uname = body.username.strip().casefold()
        if "@" in uname or not re.fullmatch(USERNAME_LOGIN_RE, uname):
            return _error(
                422,
                "USERNAME_ONLY_LOGIN",
                "Vui lòng nhập tên đăng nhập (không nhập địa chỉ email). Bạn cũng có thể đăng nhập bằng Google hoặc Facebook bên dưới.",
            )
        if not begin_login_attempt(uname, ip):
            return _error(429, "LOGIN_RATE_LIMITED", "Quá nhiều lần đăng nhập thất bại. Vui lòng thử lại sau 15 phút.")
        account = authenticate_by_username(uname, body.password)
        identifier = uname
    elif body.email is not None:
        identifier = body.email.strip().casefold()
        if not begin_login_attempt(identifier, ip):
            return _error(429, "LOGIN_RATE_LIMITED", "Quá nhiều lần đăng nhập thất bại. Vui lòng thử lại sau 15 phút.")
        account = authenticate(identifier, body.password)
    else:
        return _error(422, "INVALID_USERNAME", "Vui lòng nhập tên đăng nhập.")

    if account is None:
        return _error(401, "INVALID_CREDENTIALS", "Tên đăng nhập hoặc mật khẩu không chính xác.")
    clear_login_failures(identifier, ip)
    if account["email"].casefold() != identifier:
        clear_login_failures(account["email"].casefold(), ip)
    # Only someone who knows the password learns that the address is still unconfirmed.
    if config.REQUIRE_EMAIL_VERIFICATION and not account["email_verified"]:
        return _error(403, "EMAIL_NOT_VERIFIED", "Email chưa được xác nhận. Hãy mở liên kết trong email chúng tôi đã gửi, hoặc gửi lại email xác nhận.", {"email": account["email"]})
    token, csrf_token = create_session(account["id"])
    set_session_cookies(response, token, csrf_token)
    return {"user": safe_user(account)}


@router.get("/me")
def current_account(request: Request):
    account = _session_account(request)
    if account is None:
        return _unauthenticated()
    return {"user": safe_user(account)}


@router.patch("/me")
def update_current_account(body: ProfileUpdate, request: Request):
    account = _session_account(request)
    if account is None:
        return _unauthenticated()
    full_name = body.full_name.strip()
    if len(full_name) < 2:
        return _error(422, "INVALID_NAME", "Họ và tên cần có ít nhất 2 ký tự.")
    if not re.fullmatch(PHONE_PATTERN, body.phone.strip()):
        return _error(422, "INVALID_PHONE", "Số điện thoại chỉ gồm chữ số và các ký tự + ( ) - .")
    if body.username is not None and body.username.strip():
        current_profile = get_account_profile(account["id"]) or {}
        if body.username.strip().casefold() != (current_profile.get("username") or "").casefold():
            _, uname_problem = _username_error_response(body.username, exclude_user_id=account["id"])
            if uname_problem is not None:
                return uname_problem
    try:
        update_account_profile(account["id"], full_name, body.phone, body.preferred_language, body.username)
    except sqlite3.IntegrityError:
        return _error(409, "USERNAME_TAKEN", "Tên đăng nhập này đã được sử dụng. Vui lòng chọn tên khác.")
    return {"user": safe_user({**account, "full_name": full_name})}


@router.get("/me/avatar")
def read_avatar(request: Request):
    """The signed-in user's own picture. There is no route to read another account's picture."""
    account = _session_account(request)
    if account is None:
        return _unauthenticated()
    stored = get_avatar(account["id"])
    if stored is None:
        return _error(404, "NO_AVATAR", "Chưa có ảnh đại diện.")
    image, version = stored
    return Response(content=image, media_type="image/webp", headers={"Cache-Control": "private, max-age=31536000, immutable", "ETag": f'"{version}"'})


@router.put("/me/avatar")
async def upload_avatar(request: Request, file: UploadFile = File(...)):
    account = _session_account(request)
    if account is None:
        return _unauthenticated()
    data = await file.read(AVATAR_MAX_BYTES + 1)
    try:
        image = process_avatar(data)
    except AvatarError as error:
        return _error(413 if len(data) > AVATAR_MAX_BYTES else 422, "AVATAR_INVALID", str(error))
    set_avatar(account["id"], image)
    return {"user": safe_user(account)}


@router.delete("/me/avatar")
def remove_avatar(request: Request):
    account = _session_account(request)
    if account is None:
        return _unauthenticated()
    delete_avatar(account["id"])
    return {"user": safe_user(account)}


@router.post("/password/change")
def change_current_password(body: PasswordChange, request: Request):
    account = _session_account(request)
    if account is None:
        return _unauthenticated()
    problem = _password_error(body.new_password, body.confirm_password, account["email"], account.get("full_name", ""))
    if problem:
        return problem
    if body.new_password == body.current_password:
        return _error(422, "PASSWORD_UNCHANGED", "Mật khẩu mới phải khác mật khẩu hiện tại.")
    if not change_password(account["id"], body.current_password, body.new_password, request.cookies.get(session_cookie_name())):
        return _error(400, "WRONG_CURRENT_PASSWORD", "Mật khẩu hiện tại không đúng.")
    return {"ok": True, "other_sessions_revoked": True}


def public_base_url(request: Request) -> Optional[str]:
    """Where links in emails point. A forged Host header must never decide it in production."""
    if config.PUBLIC_URL:
        return config.PUBLIC_URL
    if os.getenv("CAREERADAPT_ENV", "development").lower() == "production":
        return None
    return str(request.base_url).rstrip("/")


def _deliver_reset(email: str, name: str, link: str, language: str) -> None:
    send_password_reset(email, name, link, language)


@router.post("/password/forgot")
def forgot_password(body: ForgotPassword, request: Request, background: BackgroundTasks):
    """Always answer the same way so the endpoint cannot be used to discover accounts.

    The email goes out after the response, so the answer time does not reveal whether the account
    exists. The link uses the configured public address, never the request's Host header.
    """
    ip = request.client.host if request.client else "unknown"
    if not begin_reset_request(ip):
        return _error(429, "RATE_LIMITED", "Bạn đã yêu cầu quá nhiều lần. Vui lòng thử lại sau.")
    email = body.email.strip().casefold()
    if re.fullmatch(EMAIL_PATTERN, email):
        issued = create_password_reset(email)
        if issued:
            token, account = issued
            # The token travels in the URL fragment, so it is never sent to the server in logs or referrers.
            base = public_base_url(request)
            if base is None:
                logger.error("Password reset requested but CAREERADAPT_PUBLIC_URL is not set in production; no email was sent.")
            else:
                link = f"{base}/login#reset={token}"
                background.add_task(_deliver_reset, account["email"], account["full_name"], link, body.preferred_language or account.get("preferred_language") or "vi")
    return {"ok": True, "expires_in_minutes": RESET_TOKEN_SECONDS // 60}


@router.post("/password/forgot/send-code")
def forgot_password_send_code(body: ForgotPassword, request: Request):
    """Send a 6-digit OTP to a registered account's email so password reset happens directly inside the UI."""
    from backend import gmail_otp
    from backend.accounts import account_for_external_sign_in

    ip = request.client.host if request.client else "unknown"
    if not begin_reset_request(ip):
        return _error(429, "RATE_LIMITED", "Bạn đã yêu cầu quá nhiều lần. Vui lòng thử lại sau.")
    email = body.email.strip().casefold()
    if not re.fullmatch(EMAIL_PATTERN, email):
        return _error(422, "INVALID_EMAIL", "Vui lòng nhập địa chỉ email hợp lệ.")
    wait = gmail_otp.reset_otp_wait_seconds(email)
    if wait > 0:
        return _error(429, "GMAIL_OTP_COOLDOWN", "Vui lòng đợi ít giây trước khi gửi lại mã xác thực.", {"wait_seconds": wait})

    account = account_for_external_sign_in(email)
    if not account:
        return _error(404, "ACCOUNT_NOT_FOUND", "Email này chưa được đăng ký tài khoản trên hệ thống.")
    if account["disabled"]:
        return _error(403, "ACCOUNT_DISABLED", "Tài khoản này đã bị vô hiệu hóa.")

    profile = get_account_profile(account["id"]) or {}
    lang = body.preferred_language or profile.get("preferred_language") or "vi"
    code = gmail_otp.issue_reset_otp(account["email"])
    if not send_password_reset_otp(account["email"], account["full_name"], code, gmail_otp.RESET_OTP_TTL_SECONDS // 60, lang):
        gmail_otp.discard_reset_otp(account["email"])
        return _error(502, "RESET_MAIL_FAILED", "Không thể gửi mã xác thực lúc này. Vui lòng thử lại sau.")

    return {
        "ok": True,
        "email": account["email"],
        "expires_in_seconds": gmail_otp.RESET_OTP_TTL_SECONDS,
        "resend_cooldown_seconds": gmail_otp.OTP_RESEND_COOLDOWN_SECONDS,
    }


@router.post("/password/forgot/verify-code")
def forgot_password_verify_code(body: ForgotPasswordVerifyOtp):
    """Verify the 6-digit password-reset OTP and issue a single-use reset token for the new-password step."""
    from backend import gmail_otp

    email = body.email.strip().casefold()
    if not re.fullmatch(EMAIL_PATTERN, email):
        return _error(422, "INVALID_EMAIL", "Vui lòng nhập địa chỉ email hợp lệ.")
    verdict = gmail_otp.verify_reset_otp(email, body.code)
    if verdict == "TOO_MANY_ATTEMPTS":
        return _error(429, "GMAIL_OTP_TOO_MANY_ATTEMPTS", "Bạn đã nhập sai mã quá nhiều lần. Vui lòng yêu cầu mã xác thực mới.")
    if verdict != "OK":
        return _error(400, "GMAIL_OTP_INVALID", "Mã xác thực không đúng hoặc đã hết hạn. Vui lòng kiểm tra lại hoặc gửi mã mới.")

    issued = create_password_reset(email)
    if not issued:
        return _error(404, "ACCOUNT_NOT_FOUND", "Email này chưa được đăng ký tài khoản trên hệ thống.")
    token, account = issued
    profile = get_account_profile(account["id"]) or {}
    return {
        "ok": True,
        "reset_token": token,
        "email": account["email"],
        "username": profile.get("username") or "",
        "full_name": account["full_name"],
    }


@router.post("/password/reset")
def reset_forgotten_password(body: PasswordReset):
    owner = account_for_reset_token(body.token) or {}
    problem = _password_error(body.new_password, body.confirm_password, owner.get("email", ""), owner.get("full_name", ""))
    if problem:
        return problem
    if not reset_password(body.token, body.new_password):
        return _error(400, "RESET_TOKEN_INVALID", "Liên kết đặt lại mật khẩu không hợp lệ hoặc đã hết hạn.")
    return {"ok": True}


@router.post("/me/accept-terms")
def accept_current_terms(request: Request):
    """5.93: an account made before the terms existed (or before they changed) accepts the current version."""
    from backend.accounts import accept_terms

    account = _session_account(request)
    if account is None:
        return _unauthenticated()
    accept_terms(account["id"], config.TERMS_VERSION)
    return {"user": safe_user(account)}


@router.delete("/me")
def delete_current_account(body: AccountDeletion, request: Request, response: Response):
    """5.93: a learner deletes the account itself, after typing its email. Learning data goes first, then the account
    and every session. Administrators cannot delete themselves here, so the system is never left without one."""
    from backend.accounts import delete_account
    from backend.store import store

    account = _session_account(request)
    if account is None:
        return _unauthenticated()
    if account["role"] != "student":
        return _error(403, "ADMIN_ACCOUNT", "Tài khoản quản trị không tự xóa ở đây. Hãy nhờ một quản trị viên khác.")
    if body.confirm_email.strip().casefold() != account["email"].casefold():
        return _error(422, "CONFIRM_EMAIL_MISMATCH", "Email nhập lại không khớp với tài khoản.")
    import uuid as _uuid

    store.purge_user_data(_uuid.UUID(account["id"]))
    delete_account(account["id"])
    secure = cookie_is_secure()
    response.delete_cookie(key=session_cookie_name(), path="/", secure=secure, httponly=True, samesite="strict")
    response.delete_cookie(key=cookie_name(CSRF_COOKIE), path="/", secure=secure, httponly=False, samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.post("/sessions/revoke-others")
def revoke_other_user_sessions(request: Request) -> dict:
    account = _session_account(request)
    if account is None:
        return _unauthenticated()
    revoked = revoke_other_sessions(account["id"], request.cookies.get(session_cookie_name()))
    return {
        "ok": True,
        "revoked": revoked,
        "active_sessions": count_active_sessions(account["id"]),
    }


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    token = request.cookies.get(session_cookie_name())
    if token:
        revoke_session(token)
    secure = cookie_is_secure()
    response.delete_cookie(key=session_cookie_name(), path="/", secure=secure, httponly=True, samesite="strict")
    response.delete_cookie(key=cookie_name(CSRF_COOKIE), path="/", secure=secure, httponly=False, samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}
