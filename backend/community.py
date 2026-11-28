"""Feedback from learners and the administrator's usage statistics (5.89).

Feedback: a learner writes what went wrong or what they would like, with the page they were on; an administrator
answers by changing its status and leaving a note the learner can read. Nothing is sent to anyone outside the system.

Statistics: counts read from the accounts and learning databases at the moment they are asked for. Nothing is
estimated or stored for the page; with no data a figure is 0, never a made-up value. Individual learners are not
listed, only totals.
"""
from __future__ import annotations

import re
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status

from backend.clock import utcnow
from backend.store import store

KINDS = ("BUG", "IDEA", "CONTENT", "OTHER")
STATUSES = ("NEW", "IN_PROGRESS", "DONE", "DECLINED")
MESSAGE_MAX = 2000
NOTE_MAX = 1000
PER_HOUR = 5
# Only an in-app address is kept (for example /plan/da/roadmap); anything else is dropped.
PAGE_PATTERN = re.compile(r"^/[A-Za-z0-9_\-/]{0,150}$")


def _page(value: Optional[str]) -> str:
    text = (value or "").split("?")[0].lstrip("#")
    return text if PAGE_PATTERN.fullmatch(text) else ""


def submit(user_id: uuid.UUID, kind: str, message: str, page: Optional[str], app_version: str) -> dict:
    text = (message or "").strip()
    if len(text) < 5:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Hãy viết ít nhất 5 ký tự để nhóm hiểu góp ý của bạn.")
    since = (utcnow() - timedelta(hours=1)).isoformat()
    recent = store.db.one("SELECT COUNT(*) AS n FROM feedback WHERE user_id = ? AND created_at >= ?", (str(user_id), since))["n"]
    if recent >= PER_HOUR:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Bạn đã gửi nhiều góp ý trong một giờ. Hãy thử lại sau.")
    now = utcnow().isoformat()
    row = {"feedback_id": str(uuid.uuid4()), "user_id": str(user_id), "kind": kind, "message": text[:MESSAGE_MAX], "page": _page(page),
           "app_version": app_version[:20], "status": "NEW", "admin_note": "", "created_at": now, "updated_at": now}
    columns = ("feedback_id", "user_id", "kind", "message", "page", "app_version", "status", "admin_note", "created_at", "updated_at")
    store.db.execute(f"INSERT INTO feedback({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", tuple(row[key] for key in columns))
    return _public(row)


def _public(row: dict) -> dict:
    return {key: row.get(key) for key in ("feedback_id", "kind", "message", "page", "status", "admin_note", "created_at", "updated_at")}


def mine(user_id: uuid.UUID) -> list[dict]:
    return [_public(row) for row in store.db.query("SELECT * FROM feedback WHERE user_id = ? ORDER BY created_at DESC LIMIT 50", (str(user_id),))]


def inbox(state: Optional[str] = None) -> list[dict]:
    """For administrators: newest first, with the author's name and email so they can follow up."""
    from backend.accounts import get_account_profile

    rows = store.db.query(
        "SELECT * FROM feedback" + (" WHERE status = ?" if state else "") + " ORDER BY created_at DESC LIMIT 300", (state,) if state else ())
    names: dict[str, Optional[dict]] = {}
    result = []
    for row in rows:
        if row["user_id"] not in names:
            names[row["user_id"]] = get_account_profile(row["user_id"])
        author = names[row["user_id"]] or {}
        result.append({**_public(row), "app_version": row["app_version"], "author_name": author.get("full_name") or "Tài khoản đã xóa",
                       "author_email": author.get("email") or "", "handled_by": row.get("handled_by")})
    return result


def update(feedback_id: str, new_status: str, note: str, admin_id: uuid.UUID) -> dict:
    row = store.db.one("SELECT * FROM feedback WHERE feedback_id = ?", (feedback_id,))
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy góp ý này.")
    now = utcnow().isoformat()
    store.db.execute("UPDATE feedback SET status = ?, admin_note = ?, handled_by = ?, updated_at = ? WHERE feedback_id = ?",
                     (new_status, (note or "").strip()[:NOTE_MAX], str(admin_id), now, feedback_id))
    return _public({**row, "status": new_status, "admin_note": (note or "").strip()[:NOTE_MAX], "updated_at": now})


# --- Statistics ---------------------------------------------------------------------------------------------------

def _since(days: int) -> str:
    return (utcnow() - timedelta(days=days)).isoformat()


def statistics(days: int = 14) -> dict:
    from backend.accounts import _connect
    from backend.career_process import STEP_LABELS, STEPS

    now = utcnow()
    epoch = lambda delta: int((now - timedelta(days=delta)).timestamp())  # noqa: E731 - accounts store Unix seconds
    with closing(_connect()) as conn:
        def count(sql: str, *params) -> int:
            return conn.execute(sql, params).fetchone()[0]

        accounts = {
            "students": count("SELECT COUNT(*) FROM accounts WHERE role = 'student' AND disabled = 0"),
            "admins": count("SELECT COUNT(*) FROM accounts WHERE role = 'admin' AND disabled = 0"),
            "new_7d": count("SELECT COUNT(*) FROM accounts WHERE role = 'student' AND created_at >= ?", epoch(7)),
            "new_30d": count("SELECT COUNT(*) FROM accounts WHERE role = 'student' AND created_at >= ?", epoch(30)),
            "verified": count("SELECT COUNT(*) FROM accounts WHERE role = 'student' AND disabled = 0 AND email_verified_at IS NOT NULL"),
            "signed_in_7d": count("SELECT COUNT(*) FROM accounts WHERE role = 'student' AND last_login_at >= ?", epoch(7)),
        }
        created = [row[0] for row in conn.execute("SELECT created_at FROM accounts WHERE role = 'student' AND created_at >= ?", (epoch(days),))]
        students = {row[0] for row in conn.execute("SELECT id FROM accounts WHERE role = 'student'")}

    def distinct(sql: str, *params) -> set[str]:
        return {row["u"] for row in store.db.query(sql, params) if row["u"] in students}

    started = distinct("SELECT DISTINCT user_id AS u FROM career_runs")
    examined = distinct("SELECT DISTINCT user_id AS u FROM exam_attempts WHERE status = 'GRADED'")
    finished = distinct("SELECT DISTINCT user_id AS u FROM career_runs WHERE completed_at IS NOT NULL")
    waiting = {row["step"]: row["n"] for row in store.db.query("SELECT step, COUNT(*) AS n FROM career_runs WHERE status NOT IN ('COMPLETED', 'ARCHIVED') GROUP BY step")}
    studying = distinct("SELECT DISTINCT user_id AS u FROM study_sessions WHERE started_at >= ?", _since(7))
    seconds = sum(row["accumulated_seconds"] or 0 for row in store.db.query("SELECT user_id, accumulated_seconds FROM study_sessions WHERE started_at >= ?", (_since(7),)) if row["user_id"] in students)
    checks = store.db.one("SELECT COUNT(*) AS n FROM micro_assessments WHERE submitted_at >= ?", (_since(7),))["n"]
    ai = store.db.one("SELECT COUNT(*) AS requests, COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens, "
                      "COALESCE(SUM(CASE WHEN status != 'OK' THEN 1 ELSE 0 END), 0) AS failed FROM ai_usage_traces WHERE created_at >= ?", (_since(7),))
    feedback = {row["status"]: row["n"] for row in store.db.query("SELECT status, COUNT(*) AS n FROM feedback GROUP BY status")}

    # One row per day (UTC) for the last ``days`` days: new accounts and learners who studied.
    start = (now - timedelta(days=days - 1)).date()
    daily = {(start + timedelta(days=offset)).isoformat(): {"new_accounts": 0, "active_learners": set()} for offset in range(days)}
    for stamp in created:
        key = datetime.fromtimestamp(stamp, tz=timezone.utc).date().isoformat()
        if key in daily:
            daily[key]["new_accounts"] += 1
    for row in store.db.query("SELECT user_id, started_at FROM study_sessions WHERE started_at >= ?", (start.isoformat(),)):
        key = row["started_at"][:10]
        if key in daily and row["user_id"] in students:
            daily[key]["active_learners"].add(row["user_id"])
    return {
        "generated_at": now.isoformat(),
        "accounts": accounts,
        "funnel": [
            {"key": "accounts", "label": "Có tài khoản học viên", "count": accounts["students"]},
            {"key": "started", "label": "Bắt đầu quy trình", "count": len(started)},
            {"key": "examined", "label": "Đã làm bài kiểm tra", "count": len(examined)},
            {"key": "finished", "label": "Hoàn tất quy trình", "count": len(finished)},
        ],
        "waiting_at": [{"step": step, "label": STEP_LABELS.get(step, step), "count": waiting[step]} for step in STEPS if waiting.get(step)],
        "learning_7d": {"learners": len(studying), "study_hours": round(seconds / 3600, 1), "checks_submitted": checks},
        "ai_7d": {"requests": ai["requests"], "tokens": ai["tokens"], "failed": ai["failed"]},
        "feedback": {state: feedback.get(state, 0) for state in STATUSES},
        "daily": [{"date": day, "new_accounts": value["new_accounts"], "active_learners": len(value["active_learners"])} for day, value in daily.items()],
    }


# --- Public skill profile (5.90) -----------------------------------------------------------------------------------
# A learner may share a link that shows the skill levels verified by graded work on CareerAdapt AI. It is off until
# the learner turns it on, shows no email, score, ranking or self-reported level, and stops working when turned off.
# Only a hash of the link is stored, so a new link is made each time (the old one stops working).

def _token_hash(token: str) -> str:
    import hashlib

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def profile_share_state(user_id: uuid.UUID) -> dict:
    row = store.db.one("SELECT created_at, show_full_name FROM public_profiles WHERE user_id = ? AND revoked_at IS NULL ORDER BY created_at DESC LIMIT 1", (str(user_id),))
    return {"active": bool(row), "created_at": row["created_at"] if row else None, "show_full_name": bool(row["show_full_name"]) if row else False}


def share_profile(user_id: uuid.UUID, show_full_name: bool) -> dict:
    import secrets

    now = utcnow().isoformat()
    token = secrets.token_urlsafe(24)
    with store.db.transaction():
        store.db.execute("UPDATE public_profiles SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (now, str(user_id)))
        store.db.execute("INSERT INTO public_profiles(token_hash, user_id, created_at, show_full_name) VALUES (?, ?, ?, ?)",
                         (_token_hash(token), str(user_id), now, 1 if show_full_name else 0))
    return {**profile_share_state(user_id), "path": f"/ho-so/{token}"}


def stop_sharing(user_id: uuid.UUID) -> dict:
    store.db.execute("UPDATE public_profiles SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (utcnow().isoformat(), str(user_id)))
    return profile_share_state(user_id)


def public_profile(token: str) -> dict:
    from backend.accounts import get_account_profile
    from backend.levels import LEVEL_NAMES

    missing = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hồ sơ này không tồn tại hoặc người học đã tắt chia sẻ.")
    if not token or len(token) > 64:
        raise missing
    row = store.db.one("SELECT * FROM public_profiles WHERE token_hash = ? AND revoked_at IS NULL", (_token_hash(token),))
    account = get_account_profile(row["user_id"]) if row else None
    if not row or not account:
        raise missing
    user_id = uuid.UUID(row["user_id"])
    store.sync_user(user_id)
    assessed = (store.profiles.get(user_id) or {}).get("assessed_skills", {})
    skills = []
    for skill in store.skills:
        evidence = assessed.get(skill["skill_code"])
        level = evidence.get("level") if evidence else None
        skills.append({"skill_code": skill["skill_code"], "skill_name": skill["skill_name"], "level": level,
                       "level_name": LEVEL_NAMES.get(level) if level is not None else None,
                       "assessed_at": evidence.get("assessed_at") if evidence else None})
    full_name = (account.get("full_name") or "").strip()
    return {
        "name": full_name if row["show_full_name"] else (full_name.split()[-1] if full_name else ""),
        "career": "Data Analyst",
        # Full timestamps: the page shows them as dates in the viewer's own time zone.
        "shared_since": row["created_at"],
        "verified_count": sum(1 for item in skills if item["level"] is not None),
        "skills": skills,
        "levels": [{"level": level, "name": name} for level, name in sorted(LEVEL_NAMES.items())],
    }
