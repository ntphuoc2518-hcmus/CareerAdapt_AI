"""Outbound account email (password reset, email confirmation).

Configure SMTP with CAREERADAPT_SMTP_HOST, CAREERADAPT_SMTP_PORT (default 587),
CAREERADAPT_SMTP_USER, CAREERADAPT_SMTP_PASSWORD and CAREERADAPT_MAIL_FROM.
Without SMTP, development builds print the message to the server console so the
flow can be tested locally; production never prints reset links.
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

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


def send_email_verification(email: str, name: str, link: str, language: str = "vi") -> None:
    language = language if language in VERIFY_BODY else "vi"
    _send(email, VERIFY_SUBJECT[language], VERIFY_BODY[language].format(name=name, email=email, link=link), "Email confirmation")


def _send(email: str, subject: str, body: str, kind: str) -> bool:
    """True when the message was handed to the mail server (or printed in development)."""
    host = os.getenv("CAREERADAPT_SMTP_HOST", "").strip()
    if not host:
        if _is_production():
            logger.error("%s requested but SMTP is not configured; no email was sent.", kind)
            return False
        print(f"\n[DEV MAIL] To: {email}\n[DEV MAIL] Subject: {subject}\n{body}\n", flush=True)
        return True

    message = EmailMessage()
    message["From"] = os.getenv("CAREERADAPT_MAIL_FROM", "no-reply@careeradapt.local")
    message["To"] = email
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(host, int(os.getenv("CAREERADAPT_SMTP_PORT", "587")), timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            user = os.getenv("CAREERADAPT_SMTP_USER", "")
            if user:
                smtp.login(user, os.getenv("CAREERADAPT_SMTP_PASSWORD", ""))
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
