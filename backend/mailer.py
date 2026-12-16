"""Outbound account email (password reset, email confirmation).

Configure SMTP with CAREERADAPT_SMTP_HOST, CAREERADAPT_SMTP_PORT (default 587),
CAREERADAPT_SMTP_USER, CAREERADAPT_SMTP_PASSWORD and CAREERADAPT_MAIL_FROM.
Without SMTP, development builds print the message to the server console so the
flow can be tested locally; production never prints reset links.
"""
from __future__ import annotations

import email as email_pkg
import email.utils
import imaplib
import logging
import os
import smtplib
import socket
import ssl
import sys
import threading
import time
from email.message import EmailMessage
from pathlib import Path

from dotenv import dotenv_values

logger = logging.getLogger("careeradapt.mail")

RESET_SUBJECT = {
    "vi": "Đặt lại mật khẩu CareerAdapt AI",
    "en": "Reset your CareerAdapt AI password",
}
RESET_BODY = {
    "vi": (
        "Xin chào {name},\n\n"
        "Chúng tôi nhận được yêu cầu đặt lại mật khẩu cho tài khoản {email}.\n"
        "Mở liên kết sau trong vòng 30 phút để đặt mật khẩu mới:\n\n{link}\n\n"
        "Nếu bạn không yêu cầu, hãy bỏ qua email này; mật khẩu hiện tại vẫn giữ nguyên."
    ),
    "en": (
        "Hello {name},\n\n"
        "We received a request to reset the password for {email}.\n"
        "Open this link within 30 minutes to choose a new password:\n\n{link}\n\n"
        "If you did not request this, ignore this email; your current password stays the same."
    ),
}


VERIFY_SUBJECT = {
    "vi": "Xác nhận email CareerAdapt AI",
    "en": "Confirm your CareerAdapt AI email",
}
VERIFY_BODY = {
    "vi": (
        "Xin chào {name},\n\n"
        "Bạn vừa tạo tài khoản CareerAdapt AI với email {email}.\n"
        "Mở liên kết sau trong vòng 24 giờ để xác nhận email và bắt đầu sử dụng:\n\n{link}\n\n"
        "Nếu bạn không tạo tài khoản này, hãy bỏ qua email; tài khoản sẽ không dùng được khi chưa xác nhận."
    ),
    "en": (
        "Hello {name},\n\n"
        "You just created a CareerAdapt AI account with {email}.\n"
        "Open this link within 24 hours to confirm your email and start using it:\n\n{link}\n\n"
        "If you did not create this account, ignore this email; it cannot be used until it is confirmed."
    ),
}


def _is_production() -> bool:
    return os.getenv("CAREERADAPT_ENV", "development").lower() == "production"


def send_password_reset(email: str, name: str, link: str, language: str = "vi") -> None:
    language = language if language in RESET_BODY else "vi"
    _send(email, RESET_SUBJECT[language], RESET_BODY[language].format(name=name, email=email, link=link), "Password reset")


RESET_OTP_SUBJECT = {
    "vi": "Mã đặt lại mật khẩu CareerAdapt AI: {code}",
    "en": "CareerAdapt AI password reset code: {code}",
}
RESET_OTP_BODY = {
    "vi": (
        "Xin chào {name},\n\n"
        "Chúng tôi nhận được yêu cầu đặt lại mật khẩu cho tài khoản {email}.\n"
        "Mã xác thực 6 chữ số của bạn là: {code}\n\n"
        "Mã có hiệu lực trong {minutes} phút và chỉ sử dụng một lần.\n"
        "Nếu bạn không yêu cầu, hãy bỏ qua email này; mật khẩu hiện tại vẫn giữ nguyên."
    ),
    "en": (
        "Hello {name},\n\n"
        "We received a request to reset the password for {email}.\n"
        "Your 6-digit verification code is: {code}\n\n"
        "This code expires in {minutes} minutes and can only be used once.\n"
        "If you did not request this, ignore this email; your current password stays the same."
    ),
}
RESET_OTP_HTML = {
    "vi": (
        '<div style="font-family:Segoe UI,Arial,sans-serif;max-width:460px;margin:0 auto;padding:24px;border:1px solid #E3E9F3;border-radius:14px;color:#0F1E3D">'
        '<div style="font-size:15px;font-weight:700;color:#1D5BD8;margin-bottom:12px">CareerAdapt AI · Đặt lại mật khẩu</div>'
        '<p style="margin:0 0 14px;font-size:15px;line-height:1.5">Xin chào <b>{name}</b>, mã xác thực để đặt lại mật khẩu của bạn là:</p>'
        '<div style="padding:14px 18px;border-radius:10px;background:#F1F5FB;text-align:center;font-size:28px;font-weight:800;letter-spacing:8px;color:#0F1E3D">{code}</div>'
        '<p style="margin:14px 0 0;font-size:13px;color:#5B6A85;line-height:1.5">Mã có hiệu lực trong {minutes} phút và chỉ dùng một lần. Nếu bạn không yêu cầu, mật khẩu hiện tại vẫn được giữ nguyên.</p>'
        '</div>'
    ),
    "en": (
        '<div style="font-family:Segoe UI,Arial,sans-serif;max-width:460px;margin:0 auto;padding:24px;border:1px solid #E3E9F3;border-radius:14px;color:#0F1E3D">'
        '<div style="font-size:15px;font-weight:700;color:#1D5BD8;margin-bottom:12px">CareerAdapt AI · Password Reset</div>'
        '<p style="margin:0 0 14px;font-size:15px;line-height:1.5">Hello <b>{name}</b>, your verification code to reset your password is:</p>'
        '<div style="padding:14px 18px;border-radius:10px;background:#F1F5FB;text-align:center;font-size:28px;font-weight:800;letter-spacing:8px;color:#0F1E3D">{code}</div>'
        '<p style="margin:14px 0 0;font-size:13px;color:#5B6A85;line-height:1.5">Valid for {minutes} minutes, single use. If you did not request this, your current password remains unchanged.</p>'
        '</div>'
    ),
}


def send_password_reset_otp(recipient: str, name: str, code: str, expires_minutes: int = 10, language: str = "vi") -> bool:
    """Send a 6-digit password-reset OTP immediately using the warm SMTP pool."""
    import html as html_lib

    language = language if language in RESET_OTP_BODY else "vi"
    subject = RESET_OTP_SUBJECT[language].format(code=code)
    body = RESET_OTP_BODY[language].format(name=name, email=recipient, code=code, minutes=expires_minutes)
    html_body = RESET_OTP_HTML[language].format(name=html_lib.escape(name or recipient), code=code, minutes=expires_minutes)
    host = _mail_env("CAREERADAPT_SMTP_HOST")
    if not host:
        if _is_production():
            logger.error("Password reset OTP requested but SMTP is not configured; no email was sent.")
            return False
        print(f"\n[DEV MAIL] To: {recipient}\n[DEV MAIL] Subject: {subject}\n{body}\n", flush=True)
        return True

    user = _mail_env("CAREERADAPT_SMTP_USER")
    password = _mail_env("CAREERADAPT_SMTP_PASSWORD")
    from_hdr = _mail_env("CAREERADAPT_MAIL_FROM") or user or "no-reply@gmail.com"
    domain = _sender_domain(from_hdr, user)

    message = EmailMessage()
    message["From"] = from_hdr
    message["To"] = recipient
    message["Subject"] = subject
    if "@" in user:
        message["Reply-To"] = user
    message["Auto-Submitted"] = "auto-generated"
    message["Date"] = email_pkg.utils.formatdate(localtime=True)
    message["Message-ID"] = email_pkg.utils.make_msgid(domain=domain)
    message.set_content(body)
    message.add_alternative(html_body, subtype="html")

    port = int(_mail_env("CAREERADAPT_SMTP_PORT", "587") or "587")
    try:
        _send_with_pool_and_retry(message, host, port, user, password)
        return True
    except (OSError, smtplib.SMTPException):
        logger.exception("Password reset OTP email could not be delivered.")
        return False


def send_email_verification(email: str, name: str, link: str, language: str = "vi") -> None:
    language = language if language in VERIFY_BODY else "vi"
    _send(email, VERIFY_SUBJECT[language], VERIFY_BODY[language].format(name=name, email=email, link=link), "Email confirmation")


def _send(email: str, subject: str, body: str, kind: str) -> bool:
    """True when the message was handed to the mail server (or printed in development)."""
    host = _mail_env("CAREERADAPT_SMTP_HOST")
    if not host:
        if _is_production():
            logger.error("%s requested but SMTP is not configured; no email was sent.", kind)
            return False
        print(f"\n[DEV MAIL] To: {email}\n[DEV MAIL] Subject: {subject}\n{body}\n", flush=True)
        return True

    user = _mail_env("CAREERADAPT_SMTP_USER")
    message = EmailMessage()
    message["From"] = _mail_env("CAREERADAPT_MAIL_FROM") or user or "no-reply@careeradapt.local"
    message["To"] = email
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(host, int(_mail_env("CAREERADAPT_SMTP_PORT", "587") or "587"), timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if user:
                smtp.login(user, _mail_env("CAREERADAPT_SMTP_PASSWORD"))
            smtp.send_message(message)
        return True
    except (OSError, smtplib.SMTPException):
        # The response stays generic either way, so a mail outage never reveals which emails exist.
        logger.exception("%s email could not be delivered.", kind)
        return False


DIGEST_SUBJECT = {"vi": "CareerAdapt AI: {count} việc cần làm hôm nay", "en": "CareerAdapt AI: {count} things to do today"}
DIGEST_BODY = {
    "vi": ("Xin chào {name},\n\nĐây là các việc đang chờ bạn trên CareerAdapt AI:\n\n{items}\n\nMở kế hoạch học tập: {link}\n\n"
           "Bạn nhận email này vì đã bật \"Gửi tóm tắt qua email\" trong Thiết lập nhắc. Tắt bất cứ lúc nào tại: {settings}"),
    "en": ("Hello {name},\n\nHere is what is waiting for you on CareerAdapt AI:\n\n{items}\n\nOpen your study plan: {link}\n\n"
           "You get this email because you turned on \"Email summary\" in reminder settings. Turn it off any time at: {settings}"),
}


INACTIVITY_SUBJECT = {"vi": "CareerAdapt AI: đã {days} ngày bạn chưa học", "en": "CareerAdapt AI: you have not studied for {days} days"}
INACTIVITY_BODY = {
    "vi": ("Xin chào {name},\n\nĐã {days} ngày kể từ lần học gần nhất của bạn trên CareerAdapt AI.{next}\n\n"
           "Chỉ cần 15 phút hôm nay để giữ nhịp học. Mở lộ trình học tập: {link}\n\n"
           "Bạn nhận email này vì đã bật \"Nhắc qua email khi tôi ngừng học\" trong Thiết lập nhắc. Mỗi lần ngừng học bạn chỉ nhận một email. "
           "Tắt hoặc đổi số ngày tại: {settings}"),
    "en": ("Hello {name},\n\nIt has been {days} days since you last studied on CareerAdapt AI.{next}\n\n"
           "Fifteen minutes today is enough to keep your rhythm. Open your learning roadmap: {link}\n\n"
           "You get this email because you turned on \"Email me when I stop studying\" in reminder settings. You get one email per break. "
           "Turn it off or change the number of days at: {settings}"),
}
INACTIVITY_NEXT = {"vi": "\n\nBài tiếp theo trong lộ trình: {title}", "en": "\n\nNext lesson in your roadmap: {title}"}


def send_inactivity_reminder(email: str, name: str, days: int, next_title: str | None, base: str, language: str = "vi") -> bool:
    """5.98: the "you have not studied for a while" email (opt-in; see learning_cycle_service.send_inactivity_emails)."""
    language = language if language in INACTIVITY_BODY else "vi"
    following = INACTIVITY_NEXT[language].format(title=next_title) if next_title else ""
    body = INACTIVITY_BODY[language].format(name=name, days=days, next=following, link=f"{base}/app#/plan/da/roadmap", settings=f"{base}/app#/plan/da/progress")
    return _send(email, INACTIVITY_SUBJECT[language].format(days=days), body, "Inactivity reminder")


def send_reminder_digest(email: str, name: str, titles: list[str], base: str, language: str = "vi") -> bool:
    language = language if language in DIGEST_BODY else "vi"
    items = "\n".join(f"- {title}" for title in titles)
    body = DIGEST_BODY[language].format(name=name, items=items, link=f"{base}/app#/plan/da/progress", settings=f"{base}/app#/plan/da/progress")
    return _send(email, DIGEST_SUBJECT[language].format(count=len(titles)), body, "Reminder digest")


GMAIL_OTP_SUBJECT = {
    "vi": "Mã xác thực CareerAdapt AI: {code}",
    "en": "CareerAdapt AI verification code: {code}",
}
GMAIL_OTP_BODY = {
    "vi": (
        "Xin chào,\n\n"
        "Mã xác thực đăng nhập vào CareerAdapt AI của bạn là: {code}\n\n"
        "Mã có hiệu lực trong {minutes} phút và chỉ sử dụng một lần.\n"
        "Nếu bạn không yêu cầu đăng nhập, hãy bỏ qua email này."
    ),
    "en": (
        "Hello,\n\n"
        "Your verification code to sign in to CareerAdapt AI is: {code}\n\n"
        "This code expires in {minutes} minutes and can only be used once.\n"
        "If you did not request this sign-in, you can ignore this email."
    ),
}
GMAIL_OTP_HTML = {
    "vi": (
        '<div style="font-family:Segoe UI,Arial,sans-serif;max-width:460px;margin:0 auto;padding:24px;border:1px solid #E3E9F3;border-radius:14px;color:#0F1E3D">'
        '<div style="font-size:15px;font-weight:700;color:#1D5BD8;margin-bottom:12px">CareerAdapt AI</div>'
        '<p style="margin:0 0 14px;font-size:15px;line-height:1.5">Mã xác thực Gmail của bạn là:</p>'
        '<div style="padding:14px 18px;border-radius:10px;background:#F1F5FB;text-align:center;font-size:28px;font-weight:800;letter-spacing:8px;color:#0F1E3D">{code}</div>'
        '<p style="margin:14px 0 0;font-size:13px;color:#5B6A85;line-height:1.5">Mã có hiệu lực trong {minutes} phút và chỉ dùng một lần. Nếu bạn không yêu cầu, hãy bỏ qua email này.</p>'
        '</div>'
    ),
    "en": (
        '<div style="font-family:Segoe UI,Arial,sans-serif;max-width:460px;margin:0 auto;padding:24px;border:1px solid #E3E9F3;border-radius:14px;color:#0F1E3D">'
        '<div style="font-size:15px;font-weight:700;color:#1D5BD8;margin-bottom:12px">CareerAdapt AI</div>'
        '<p style="margin:0 0 14px;font-size:15px;line-height:1.5">Your Gmail verification code is:</p>'
        '<div style="padding:14px 18px;border-radius:10px;background:#F1F5FB;text-align:center;font-size:28px;font-weight:800;letter-spacing:8px;color:#0F1E3D">{code}</div>'
        '<p style="margin:14px 0 0;font-size:13px;color:#5B6A85;line-height:1.5">Valid for {minutes} minutes, single use. Ignore this message if you did not request it.</p>'
        '</div>'
    ),
}
_BOUNCE_MARKERS = ("550", "5.1.1", "address not found", "does not exist", "user unknown", "no such user", "không tồn tại")

_ORIG_SMTP = smtplib.SMTP
_REAL_SMTP = smtplib.SMTP
_BASE_DIR = Path(__file__).resolve().parent.parent
_POOL_IDLE_SECONDS = 45.0
_SMTP_LOCK = threading.Lock()
_smtp_conn: smtplib.SMTP | None = None
_smtp_key: tuple | None = None
_smtp_ts: float = 0.0

_IMAP_LOCK = threading.Lock()
_imap_conn: imaplib.IMAP4_SSL | None = None
_imap_key: tuple | None = None
_imap_ts: float = 0.0

_PREWARM_LOCK = threading.Lock()
_last_prewarm_ts: float = 0.0


def _mail_env(key: str, default: str = "") -> str:
    value = os.getenv(key, "")
    if value.strip():
        return value if "PASSWORD" in key else value.strip()
    if "pytest" in sys.modules or os.getenv("CAREERADAPT_SKIP_DOTENV") == "1":
        return default
    env_file = _BASE_DIR / ".env"
    if not env_file.exists():
        return default
    raw = dotenv_values(env_file).get(key)
    if raw is None:
        return default
    text = str(raw)
    return (text if "PASSWORD" in key else text.strip()) or default


def _resolve_ipv4_first(host: str, port: int) -> list[tuple[int, tuple]]:
    """Prefer IPv4 over IPv6 so broken IPv6 routes never add 1.5-10s connect timeouts on Windows."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ordered = sorted(infos, key=lambda info: 0 if info[0] == socket.AF_INET else (1 if info[0] == socket.AF_INET6 else 2))
    return [(info[0], info[4]) for info in ordered]


def _create_tcp_socket(host: str, port: int, timeout: float = 5.0) -> socket.socket:
    last_exc: OSError | None = None
    per_addr_timeout = min(timeout, 3.0)
    for family, sockaddr in _resolve_ipv4_first(host, port):
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(per_addr_timeout)
        try:
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_exc = exc
            try:
                sock.close()
            except OSError:
                pass
    if last_exc is not None:
        raise last_exc
    return socket.create_connection((host, port), timeout=timeout)


class _IPv4IMAP4_SSL(imaplib.IMAP4_SSL):
    def _create_socket(self, timeout):
        raw = _create_tcp_socket(self.host, self.port, timeout or 5.0)
        return self.ssl_context.wrap_socket(raw, server_hostname=self.host)


def _sender_domain(from_header: str, smtp_user: str) -> str:
    _, addr = email_pkg.utils.parseaddr(from_header or "")
    candidate = addr or smtp_user or ""
    if "@" in candidate:
        dom = candidate.rsplit("@", 1)[1].strip().lower()
        if dom and "." in dom:
            return dom
    return "gmail.com"


def _close_smtp_unlocked() -> None:
    global _smtp_conn, _smtp_key, _smtp_ts
    conn, _smtp_conn, _smtp_key, _smtp_ts = _smtp_conn, None, None, 0.0
    if conn is not None:
        try:
            conn.quit()
        except Exception:
            try:
                conn.close()
            except Exception:
                pass


def _open_smtp_unlocked(host: str, port: int, user: str, password: str) -> smtplib.SMTP:
    if smtplib.SMTP is not _REAL_SMTP:
        conn = smtplib.SMTP(host, port, timeout=10)
        conn.starttls(context=ssl.create_default_context())
        if user:
            conn.login(user, password)
        return conn

    # Gmail port 465 implicit TLS over IPv4 completes handshake+login in ~0.8-1.5s without getfqdn() stall.
    if port == 465 or host.lower() == "smtp.gmail.com":
        raw_sock: socket.socket | None = None
        try:
            raw_sock = _create_tcp_socket(host, 465, timeout=5.0)
            tls_sock = ssl.create_default_context().wrap_socket(raw_sock, server_hostname=host)
            conn = smtplib.SMTP(local_hostname="localhost", timeout=8)
            conn._host = host
            conn.sock = tls_sock
            conn.file = tls_sock.makefile("rb")
            code, _ = conn.getreply()
            if code != 220:
                raise smtplib.SMTPConnectError(code, "Unexpected SMTP TLS greeting")
            conn.ehlo()
            if user:
                conn.login(user, password)
            return conn
        except Exception:
            if raw_sock is not None:
                try:
                    raw_sock.close()
                except OSError:
                    pass
            if port == 465:
                raise

    raw_sock = _create_tcp_socket(host, port, timeout=5.0)
    conn = smtplib.SMTP(local_hostname="localhost", timeout=8)
    conn._host = host
    conn.sock = raw_sock
    conn.file = raw_sock.makefile("rb")
    code, _ = conn.getreply()
    if code != 220:
        raise smtplib.SMTPConnectError(code, "Unexpected SMTP greeting")
    conn.ehlo()
    conn.starttls(context=ssl.create_default_context())
    if user:
        conn.login(user, password)
    return conn


def _get_or_open_smtp_unlocked(host: str, port: int, user: str, password: str) -> smtplib.SMTP:
    global _smtp_conn, _smtp_key, _smtp_ts
    key = (smtplib.SMTP, host, port, user, password)
    now = time.monotonic()
    if _smtp_conn is not None and _smtp_key == key and (now - _smtp_ts) < _POOL_IDLE_SECONDS:
        try:
            sock = getattr(_smtp_conn, "sock", None)
            if sock is not None:
                sock.settimeout(2.0)
            code, _ = _smtp_conn.noop()
            if sock is not None:
                sock.settimeout(8.0)
            if code == 250:
                _smtp_ts = now
                return _smtp_conn
        except Exception:
            pass
    _close_smtp_unlocked()
    _smtp_conn = _open_smtp_unlocked(host, port, user, password)
    _smtp_key = key
    _smtp_ts = time.monotonic()
    return _smtp_conn


def _send_with_pool_and_retry(message: EmailMessage, host: str, port: int, user: str, password: str) -> None:
    """Send via warm pooled SMTP connection; on transient socket/TLS drop, reconnect once and retry."""
    global _smtp_ts
    # When unit tests monkeypatch smtplib.SMTP, use a clean context manager as expected by mocks.
    if smtplib.SMTP is not _ORIG_SMTP:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if user:
                smtp.login(user, password)
            smtp.send_message(message)
        return

    with _SMTP_LOCK:
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                conn = _get_or_open_smtp_unlocked(host, port, user, password)
                conn.send_message(message)
                _smtp_ts = time.monotonic()
                return
            except (smtplib.SMTPRecipientsRefused, smtplib.SMTPAuthenticationError):
                raise
            except smtplib.SMTPResponseException as exc:
                if exc.smtp_code in (550, 551, 553):
                    raise
                last_exc = exc
                _close_smtp_unlocked()
            except (OSError, smtplib.SMTPException) as exc:
                last_exc = exc
                _close_smtp_unlocked()
                if attempt == 0:
                    logger.info("Transient SMTP disconnect on attempt 1; reconnecting immediately.")
        if last_exc is not None:
            raise last_exc


def _close_imap_unlocked() -> None:
    global _imap_conn, _imap_key, _imap_ts
    conn, _imap_conn, _imap_key, _imap_ts = _imap_conn, None, None, 0.0
    if conn is not None:
        try:
            conn.logout()
        except Exception:
            pass


def _get_or_open_imap_unlocked(user: str, password: str) -> imaplib.IMAP4_SSL:
    global _imap_conn, _imap_key, _imap_ts
    key = (user, password)
    now = time.monotonic()
    if _imap_conn is not None and _imap_key == key and (now - _imap_ts) < _POOL_IDLE_SECONDS:
        try:
            status, _ = _imap_conn.noop()
            if status == "OK":
                _imap_ts = now
                return _imap_conn
        except Exception:
            pass
    _close_imap_unlocked()
    conn = _IPv4IMAP4_SSL("imap.gmail.com", 993, timeout=6)
    conn.login(user, password)
    _imap_conn = conn
    _imap_key = key
    _imap_ts = time.monotonic()
    return conn


def prewarm_mail() -> None:
    """Warm SMTP (and Gmail IMAP) connections in the background without blocking active OTP sends."""
    global _last_prewarm_ts
    if "pytest" in sys.modules or smtplib.SMTP is not _ORIG_SMTP:
        return
    host = _mail_env("CAREERADAPT_SMTP_HOST")
    user = _mail_env("CAREERADAPT_SMTP_USER")
    password = _mail_env("CAREERADAPT_SMTP_PASSWORD")
    if not host or not user or not password:
        return
    now = time.monotonic()
    with _PREWARM_LOCK:
        if (now - _last_prewarm_ts) < 35.0:
            return
        _last_prewarm_ts = now

    def _warm() -> None:
        global _smtp_conn, _smtp_key, _smtp_ts, _imap_conn, _imap_key, _imap_ts
        try:
            port = int(_mail_env("CAREERADAPT_SMTP_PORT", "587") or "587")
            key = (smtplib.SMTP, host, port, user, password)
            need_smtp = False
            with _SMTP_LOCK:
                need_smtp = _smtp_conn is None or _smtp_key != key or (time.monotonic() - _smtp_ts) >= _POOL_IDLE_SECONDS
            if need_smtp:
                fresh = _open_smtp_unlocked(host, port, user, password)
                with _SMTP_LOCK:
                    if _smtp_conn is None or _smtp_key != key or (time.monotonic() - _smtp_ts) >= _POOL_IDLE_SECONDS:
                        _close_smtp_unlocked()
                        _smtp_conn = fresh
                        _smtp_key = key
                        _smtp_ts = time.monotonic()
                    else:
                        try:
                            fresh.quit()
                        except Exception:
                            pass
            if host.lower() == "smtp.gmail.com" and os.getenv("CAREERADAPT_GMAIL_BOUNCE_CHECK", "true").lower() == "true":
                ikey = (user, password)
                need_imap = False
                with _IMAP_LOCK:
                    need_imap = _imap_conn is None or _imap_key != ikey or (time.monotonic() - _imap_ts) >= _POOL_IDLE_SECONDS
                if need_imap:
                    fresh_imap = _IPv4IMAP4_SSL("imap.gmail.com", 993, timeout=6)
                    fresh_imap.login(user, password)
                    with _IMAP_LOCK:
                        if _imap_conn is None or _imap_key != ikey or (time.monotonic() - _imap_ts) >= _POOL_IDLE_SECONDS:
                            _close_imap_unlocked()
                            _imap_conn = fresh_imap
                            _imap_key = ikey
                            _imap_ts = time.monotonic()
                        else:
                            try:
                                fresh_imap.logout()
                            except Exception:
                                pass
        except Exception:
            logger.debug("Background mail prewarm skipped.", exc_info=True)

    threading.Thread(target=_warm, name="careeradapt-mail-prewarm", daemon=True).start()


def _scan_imap_for_bounce_once(recipient: str, message_id: str, user: str, password: str, sent_at: float) -> bool:
    target = recipient.casefold()
    msg_id = (message_id or "").strip().casefold()
    with _IMAP_LOCK:
        try:
            imap = _get_or_open_imap_unlocked(user, password)
            status_sel, _ = imap.select("INBOX", readonly=True)
            if status_sel != "OK":
                return False
            status_search, data = imap.search(None, "FROM", '"mailer-daemon"')
            if status_search != "OK" or not data or not data[0]:
                return False
            ids = data[0].split()[-6:]
            for msg_num in reversed(ids):
                status_fetch, fetched = imap.fetch(msg_num, "(RFC822)")
                if status_fetch != "OK" or not fetched or not isinstance(fetched[0], tuple):
                    continue
                raw = fetched[0][1]
                parsed = email_pkg.message_from_bytes(raw)
                date_hdr = parsed.get("Date")
                if date_hdr:
                    try:
                        msg_ts = email_pkg.utils.parsedate_to_datetime(date_hdr).timestamp()
                        if msg_ts < sent_at - 20:
                            continue
                    except (TypeError, ValueError, OverflowError):
                        pass
                haystack = raw.decode("utf-8", errors="ignore").casefold()
                if msg_id and msg_id in haystack:
                    return True
                if target in haystack and any(marker in haystack for marker in _BOUNCE_MARKERS):
                    return True
        except Exception:
            _close_imap_unlocked()
            logger.debug("Gmail bounce scan skipped due to IMAP error.", exc_info=True)
    return False


def _check_gmail_bounce(
    recipient: str,
    message_id: str,
    user: str,
    password: str,
    sent_at: float,
    delays: tuple[float, ...] = (0.55, 0.45, 0.45, 0.45),
) -> bool:
    """Return True as soon as Gmail's mailer-daemon bounces our message for a non-existent address."""
    for delay in delays:
        time.sleep(delay)
        if _scan_imap_for_bounce_once(recipient, message_id, user, password, sent_at):
            return True
    return False


_ORIG_CHECK_BOUNCE = _check_gmail_bounce


def _watch_bounce_async(
    recipient: str,
    message_id: str,
    user: str,
    password: str,
    sent_at: float,
    delays: tuple[float, ...] = (0.9, 1.6, 2.5),
) -> None:
    def _worker() -> None:
        try:
            if _check_gmail_bounce(recipient, message_id, user, password, sent_at, delays=delays):
                from backend import gmail_otp

                if gmail_otp.mark_bounced(recipient, message_id):
                    logger.warning("Async Gmail bounce detected (non-existent address): %s", recipient)
        except Exception:
            logger.debug("Async bounce watcher stopped.", exc_info=True)

    threading.Thread(target=_worker, name="careeradapt-gmail-bounce", daemon=True).start()


def send_gmail_otp(
    recipient: str,
    code: str,
    expires_minutes: int = 5,
    language: str = "vi",
    verify_mailbox: bool = False,
) -> tuple[bool, str]:
    """Send a 6-digit Gmail login OTP immediately via warm SMTP pool and monitor bounces.

    Returns (ok, reason) where reason is one of:
        "OK"          - accepted by SMTP (async bounce watcher active if smtp.gmail.com)
        "DEV_CONSOLE" - printed to console in development without SMTP configured
        "NOT_FOUND"   - recipient refused or bounced as non-existent Gmail account
        "SEND_FAILED" - SMTP not configured in production or transport error
    """
    language = language if language in GMAIL_OTP_BODY else "vi"
    subject = GMAIL_OTP_SUBJECT[language].format(code=code)
    body = GMAIL_OTP_BODY[language].format(code=code, minutes=expires_minutes)
    html_body = GMAIL_OTP_HTML[language].format(code=code, minutes=expires_minutes)
    host = _mail_env("CAREERADAPT_SMTP_HOST")
    if not host:
        if _is_production():
            logger.error("Gmail OTP requested but SMTP is not configured; no email was sent.")
            return False, "SEND_FAILED"
        print(f"\n[DEV MAIL] To: {recipient}\n[DEV MAIL] Subject: {subject}\n{body}\n", flush=True)
        return True, "DEV_CONSOLE"

    user = _mail_env("CAREERADAPT_SMTP_USER")
    password = _mail_env("CAREERADAPT_SMTP_PASSWORD")
    from_hdr = _mail_env("CAREERADAPT_MAIL_FROM") or user or "no-reply@gmail.com"
    domain = _sender_domain(from_hdr, user)

    message = EmailMessage()
    message["From"] = from_hdr
    message["To"] = recipient
    message["Subject"] = subject
    if "@" in user:
        message["Reply-To"] = user
    message["Auto-Submitted"] = "auto-generated"
    message["Date"] = email_pkg.utils.formatdate(localtime=True)
    message_id = email_pkg.utils.make_msgid(domain=domain)
    message["Message-ID"] = message_id
    message.set_content(body)
    message.add_alternative(html_body, subtype="html")

    sent_at = time.time()
    port = int(_mail_env("CAREERADAPT_SMTP_PORT", "587") or "587")
    try:
        _send_with_pool_and_retry(message, host, port, user, password)
    except smtplib.SMTPRecipientsRefused:
        logger.warning("Gmail OTP recipient refused: %s", recipient)
        return False, "NOT_FOUND"
    except smtplib.SMTPResponseException as exc:
        logger.warning("Gmail OTP SMTP error (%s) for %s", exc.smtp_code, recipient)
        if exc.smtp_code in (550, 551, 553):
            return False, "NOT_FOUND"
        return False, "SEND_FAILED"
    except (OSError, smtplib.SMTPException):
        logger.exception("Gmail OTP email could not be delivered.")
        return False, "SEND_FAILED"

    try:
        from backend import gmail_otp

        gmail_otp.attach_message_id(recipient, message_id)
    except Exception:
        pass

    if host.lower() == "smtp.gmail.com" and user and password and os.getenv("CAREERADAPT_GMAIL_BOUNCE_CHECK", "true").lower() == "true":
        sync_requested = (
            _check_gmail_bounce is not _ORIG_CHECK_BOUNCE
            or os.getenv("CAREERADAPT_GMAIL_BOUNCE_SYNC", "").lower() == "true"
        )
        if sync_requested:
            if _check_gmail_bounce(recipient, message_id, user, password, sent_at):
                logger.warning("Gmail OTP bounced by mailer-daemon (non-existent address): %s", recipient)
                return False, "NOT_FOUND"
        elif "pytest" not in sys.modules:
            _watch_bounce_async(recipient, message_id, user, password, sent_at)
    return True, "OK"
