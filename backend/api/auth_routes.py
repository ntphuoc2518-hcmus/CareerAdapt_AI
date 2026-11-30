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

import logging

from fastapi import APIRouter, BackgroundTasks, File, Request, Response, UploadFile, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from backend.accounts import (
    PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, PASSWORD_RULES, account_for_reset_token, RESET_TOKEN_SECONDS, SESSION_SECONDS, authenticate, begin_login_attempt, begin_registration_attempt,
    begin_reset_request, begin_verify_request, change_password, create_email_verification, verify_email, VERIFY_TOKEN_SECONDS, clear_login_failures, create_account, create_password_reset,
    create_session, get_account_profile, get_session, password_policy_failures, reset_password,
    revoke_session, update_account_profile,
)
from backend.accounts import avatar_version, delete_avatar, get_avatar, set_avatar
from backend.auth import session_cookie_name
from backend.avatar import MAX_UPLOAD_BYTES as AVATAR_MAX_BYTES, AvatarError, process_avatar
from backend import config
from backend.mailer import send_email_verification, send_password_reset

logger = logging.getLogger("careeradapt.auth")

router = APIRouter(prefix="/auth", tags=["Accounts & Sessions"])
CSRF_COOKIE = "careeradapt_csrf"
EMAIL_PATTERN = r"[^\s@]+@[^\s@]+\.[^\s@]+"
PHONE_PATTERN = r"[0-9+()\-. ]{0,20}"


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class Registration(Credentials):
    full_name: str = Field(min_length=2, max_length=100)
    confirm_password: Optional[str] = Field(default=None, max_length=256)
    preferred_language: Literal["vi", "en"] = "vi"
    # 5.87: the learner ticks "I agree to the terms of use and privacy policy"; without it no account is made.
    accept_terms: bool = False


class AccountDeletion(BaseModel):
    confirm_email: str = Field(min_length=3, max_length=254)


class EmailToken(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class ResendVerification(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    preferred_language: Literal["vi", "en"] = "vi"


class ProfileUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(default="", max_length=20)
    preferred_language: Literal["vi", "en"] = "vi"


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)


class ForgotPassword(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    preferred_language: Literal["vi", "en"] = "vi"


class PasswordReset(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=1, max_length=256)
    confirm_password: str = Field(min_length=1, max_length=256)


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
            "contributor": account["role"] == "admin" or _is_contributor(account["id"])}
    profile = get_account_profile(account["id"])
    if profile:
        user.update({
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
    token = secrets.token_urlsafe(32)
    response.set_cookie(
        key=cookie_name(CSRF_COOKIE), value=token, max_age=60 * 60,
        httponly=False, secure=cookie_is_secure(), samesite="strict", path="/",
    )
    response.headers["Cache-Control"] = "no-store"
    return {"csrf_token": token}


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
    full_name = body.full_name.strip()
    if len(full_name) < 2:
        return _error(422, "INVALID_NAME", "Họ và tên cần có ít nhất 2 ký tự.")
    problem = _password_error(body.password, body.confirm_password, email, full_name)
    if problem:
        return problem
    if not body.accept_terms:
        return _error(422, "TERMS_REQUIRED", "Bạn cần đồng ý với Điều khoản sử dụng và Chính sách quyền riêng tư để tạo tài khoản.")
    try:
        account = create_account(email, full_name, body.password, role="student", verified=False, terms_version=config.TERMS_VERSION)
    except sqlite3.IntegrityError:
        return _error(400, "REGISTRATION_FAILED", "Không thể tạo tài khoản với thông tin này.")
    update_account_profile(account["id"], full_name, "", body.preferred_language)
    _send_verification(account["email"], request, background, body.preferred_language)
    return {"user": {"email": account["email"], "full_name": account["full_name"]},
            "next": "verify_email" if config.REQUIRE_EMAIL_VERIFICATION else "login"}


def _send_verification(email: str, request: Request, background: BackgroundTasks, language: str) -> None:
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
                        account.get("preferred_language") or language)


@router.get("/providers")
def sign_in_providers() -> dict:
    """Which outside sign-in buttons the login page shows (5.92)."""
    from backend import google_auth

    return {"google": google_auth.enabled()}


def _google_redirect_uri(request: Request) -> Optional[str]:
    base = public_base_url(request)
    return f"{base}/api/v1/auth/google/callback" if base else None


def _to_login(code: str) -> RedirectResponse:
    response = RedirectResponse(f"/login#google={code}", status_code=303)
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(cookie_name("careeradapt_oauth"), path="/api/v1/auth/google")
    return response


@router.get("/google/start")
def google_start(request: Request, mode: Literal["login", "register"] = "login", accept_terms: bool = False):
    from backend import google_auth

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
def login(body: Credentials, request: Request, response: Response):
    email = body.email.strip().casefold()
    ip = request.client.host if request.client else "unknown"
    if not begin_login_attempt(email, ip):
        return _error(429, "LOGIN_RATE_LIMITED", "Quá nhiều lần đăng nhập thất bại. Vui lòng thử lại sau 15 phút.")
    account = authenticate(email, body.password)
    if account is None:
        return _error(401, "INVALID_CREDENTIALS", "Email hoặc mật khẩu không chính xác.")
    clear_login_failures(email, ip)
    # Only someone who knows the password learns that the address is still unconfirmed.
    if config.REQUIRE_EMAIL_VERIFICATION and not account["email_verified"]:
        return _error(403, "EMAIL_NOT_VERIFIED", "Email chưa được xác nhận. Hãy mở liên kết trong email chúng tôi đã gửi, hoặc gửi lại email xác nhận.")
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
    update_account_profile(account["id"], full_name, body.phone, body.preferred_language)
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
                background.add_task(_deliver_reset, account["email"], account["full_name"], link, account.get("preferred_language") or body.preferred_language)
    return {"ok": True, "expires_in_minutes": RESET_TOKEN_SECONDS // 60}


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
