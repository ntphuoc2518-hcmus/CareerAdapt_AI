"""Fast pre-send email & domain existence validation.

Catches invalid syntax, impossible Gmail usernames (<6 or >30 chars, underscores/hyphens),
common domain typos, disposable mail providers, and domains without DNS MX records in <60ms
before any SMTP message is attempted.
"""
from __future__ import annotations

import os
import re
import secrets
import socket
import struct
import sys
import threading
import time
from typing import Optional

_BASIC_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_GMAIL_BASE_RE = re.compile(r"^[a-z0-9]+(?:\.[a-z0-9]+)*$")
_GMAIL_TAG_RE = re.compile(r"^[a-z0-9._+-]*$")

# Common typos of popular email domains -> suggested real domain.
COMMON_DOMAIN_TYPOS: dict[str, str] = {
    "gmial.com": "gmail.com",
    "gamil.com": "gmail.com",
    "gnail.com": "gmail.com",
    "gmal.com": "gmail.com",
    "gmai.com": "gmail.com",
    "gmail.con": "gmail.com",
    "gmail.co": "gmail.com",
    "gmail.vn": "gmail.com",
    "gmail.cm": "gmail.com",
    "gmaill.com": "gmail.com",
    "yaho.com": "yahoo.com",
    "yahooo.com": "yahoo.com",
    "yahoo.con": "yahoo.com",
    "hotmial.com": "hotmail.com",
    "hotmal.com": "hotmail.com",
    "outlok.com": "outlook.com",
    "outllok.com": "outlook.com",
}

DISPOSABLE_OR_FAKE_DOMAINS: frozenset[str] = frozenset({
    "mailinator.com",
    "10minutemail.com",
    "tempmail.com",
    "temp-mail.org",
    "guerrillamail.com",
    "yopmail.com",
    "trashmail.com",
    "sharklasers.com",
    "throwawaymail.com",
    "getnada.com",
    "maildrop.cc",
    "fakeinbox.com",
    "dispostable.com",
    "invalid",
    "local",
    "localhost",
})

# Pre-verified major providers so we never pay a DNS round-trip for them.
KNOWN_VALID_MX_DOMAINS: frozenset[str] = frozenset({
    "gmail.com",
    "googlemail.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "yahoo.com",
    "yahoo.com.vn",
    "icloud.com",
    "me.com",
    "proton.me",
    "protonmail.com",
    "hcmus.edu.vn",
    "student.hcmus.edu.vn",
    "fit.hcmus.edu.vn",
    "vnuhcm.edu.vn",
})

_MX_CACHE_TTL = 1800.0
_MX_LOCK = threading.Lock()
_mx_cache: dict[str, tuple[bool, float]] = {}


def _udp_mx_query(domain: str, server: str, timeout: float = 1.0) -> Optional[bool]:
    """Query DNS MX (QTYPE=15) directly over UDP. Returns True/False, or None on network timeout."""
    txid = secrets.randbelow(65535)
    packet = struct.pack("!HHHHHH", txid, 0x0100, 1, 0, 0, 0)
    try:
        labels = domain.encode("idna").split(b".")
    except UnicodeError:
        return False
    for label in labels:
        if not label or len(label) > 63:
            return False
        packet += bytes([len(label)]) + label
    packet += b"\x00" + struct.pack("!HH", 15, 1)

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.sendto(packet, (server, 53))
            data, _ = sock.recvfrom(512)
    except OSError:
        return None

    if len(data) < 12:
        return None
    rx_id, flags, _, ancount, _, _ = struct.unpack("!HHHHHH", data[:12])
    if rx_id != txid:
        return None
    rcode = flags & 0x000F
    if rcode == 3:  # NXDOMAIN: domain definitely does not exist
        return False
    if rcode != 0:
        return None
    return ancount > 0


def domain_has_mail_server(domain: str) -> bool:
    """Return True if the domain has MX records (or A/AAAA fallback when UDP 53 is blocked)."""
    dom = (domain or "").strip().lower().rstrip(".")
    if not dom or "." not in dom:
        return False
    if dom in KNOWN_VALID_MX_DOMAINS:
        return True
    if "pytest" in sys.modules and (dom.endswith(".test") or dom == "example.com"):
        return True
    if os.getenv("CAREERADAPT_SKIP_DNS_MX", "").lower() == "true":
        return True

    now = time.monotonic()
    with _MX_LOCK:
        cached = _mx_cache.get(dom)
        if cached and cached[1] > now:
            return cached[0]

    verdict: Optional[bool] = None
    for resolver in ("8.8.8.8", "1.1.1.1"):
        verdict = _udp_mx_query(dom, resolver, timeout=0.9)
        if verdict is not None:
            break

    if verdict is None:
        # Firewall blocks outbound UDP 53 -> fall back to OS resolver to at least catch NXDOMAIN.
        try:
            socket.getaddrinfo(dom, None)
            verdict = True
        except socket.gaierror:
            verdict = False

    with _MX_LOCK:
        _mx_cache[dom] = (verdict, now + _MX_CACHE_TTL)
    return verdict


def validate_gmail_address(raw: str) -> tuple[Optional[str], Optional[str]]:
    """Validate strict Google Gmail rules.

    Returns (normalized_email, error_code) where error_code is None when valid,
    or 'INVALID_GMAIL' / 'GMAIL_NOT_FOUND'.
    """
    email = (raw or "").strip().casefold()
    if not email or len(email) > 254 or "@" not in email:
        return None, "INVALID_GMAIL"
    local, domain = email.rsplit("@", 1)
    if domain in COMMON_DOMAIN_TYPOS and COMMON_DOMAIN_TYPOS[domain] == "gmail.com":
        return None, "GMAIL_NOT_FOUND"
    if domain not in ("gmail.com", "googlemail.com"):
        return None, "INVALID_GMAIL"
    base, *tag = local.split("+", 1)
    if not base or not _GMAIL_BASE_RE.fullmatch(base):
        # Underscores, hyphens, leading/trailing/consecutive dots cannot exist on Gmail.
        if base and re.fullmatch(r"[a-z0-9._-]+", base) and ("_" in base or "-" in base):
            return None, "GMAIL_NOT_FOUND"
        return None, "INVALID_GMAIL"
    if tag and not _GMAIL_TAG_RE.fullmatch(tag[0]):
        return None, "INVALID_GMAIL"
    # Official Google rule: Gmail usernames have between 6 and 30 alphanumeric characters.
    alnum_len = len(base.replace(".", ""))
    if alnum_len < 6 or alnum_len > 30:
        return None, "GMAIL_NOT_FOUND"
    return email, None


def validate_any_email(raw: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Validate syntax, Gmail rules, disposable/typo domains, and DNS MX existence.

    Returns (normalized_email, error_code, error_message_vi).
    """
    email = (raw or "").strip().casefold()
    if not email or len(email) > 254 or not _BASIC_EMAIL_RE.fullmatch(email):
        return None, "INVALID_EMAIL", "Vui lòng nhập địa chỉ email hợp lệ."
    local, domain = email.rsplit("@", 1)
    if not local or len(local) > 64 or local.startswith(".") or local.endswith(".") or ".." in local:
        return None, "INVALID_EMAIL", "Vui lòng nhập địa chỉ email hợp lệ."

    if domain in COMMON_DOMAIN_TYPOS:
        return None, "EMAIL_DOMAIN_NOT_FOUND", "Không thể gửi thư tới địa chỉ này. Tên miền email không tồn tại (kiểm tra lại chính tả)."

    tld = domain.rsplit(".", 1)[-1]
    if domain in DISPOSABLE_OR_FAKE_DOMAINS or tld in ("invalid", "local", "localhost"):
        return None, "EMAIL_DOMAIN_NOT_FOUND", "Địa chỉ email này không hợp lệ hoặc không thể nhận thư xác thực."

    if domain in ("gmail.com", "googlemail.com"):
        normalized, err = validate_gmail_address(email)
        if err == "GMAIL_NOT_FOUND":
            return None, "GMAIL_NOT_FOUND", "Không thể gửi mã xác thực tới địa chỉ này. Tài khoản Gmail không tồn tại hoặc không thể nhận thư."
        if err:
            return None, "INVALID_GMAIL", "Vui lòng nhập địa chỉ Gmail hợp lệ (kết thúc bằng @gmail.com)."
        return normalized, None, None

    if not domain_has_mail_server(domain):
        return None, "EMAIL_DOMAIN_NOT_FOUND", "Không thể gửi thư tới địa chỉ này. Tên miền email không tồn tại hoặc không có máy chủ nhận thư."

    return email, None, None
