"""Learning-progress leaderboard (6.1): learners compared on how they study, not on their skill levels.

Every figure is counted from each learner's own rows, for the chosen period:
* study time and study days: the study sessions they timed (a day counts when a session started on it);
* checks taken: lesson completion checks and review mini-tests they submitted;
* lessons passed: distinct lessons whose completion check they passed (all time), out of the lessons in their roadmap;
* status: finished the roadmap, studying (studied in the last 7 days), paused (7 days or more without studying),
  or not started.

Other learners are anonymous unless they chose to show their name (the same setting as before). Nothing here is
estimated: a learner with no session has 0 hours.
"""
from __future__ import annotations

import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from backend.clock import utcnow
from backend.store import store

PERIODS = {"7": 7, "30": 30, "all": None}
SORTS = ("hours", "checks", "lessons", "days")
SORT_RULES = {
    "hours": "Xếp theo tổng giờ học có bấm giờ trong khoảng thời gian đã chọn, rồi đến số ngày học.",
    "checks": "Xếp theo số bài kiểm tra đã làm (kiểm tra hoàn thành bài học và mini-test ôn tập) trong khoảng thời gian đã chọn, rồi đến giờ học.",
    "lessons": "Xếp theo số bài học đã qua bài kiểm tra hoàn thành (toàn bộ thời gian), rồi đến giờ học.",
    "days": "Xếp theo số ngày có học trong khoảng thời gian đã chọn, rồi đến giờ học.",
}
ACTIVE_DAYS = 7
BOARD_SIZE = 10
MIN_COHORT = 5
STATUS_LABELS = {"COMPLETED": "Hoàn thành lộ trình", "ACTIVE": "Đang học", "PAUSED": "Tạm nghỉ", "NOT_STARTED": "Chưa bắt đầu"}


def _instant(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _population(career_code: str) -> list[str]:
    """Everyone whose Career Adapt process of this career is finished, so they have a roadmap to follow."""
    rows = store.db.query("SELECT DISTINCT user_id FROM career_runs WHERE status = 'COMPLETED' AND career_code = ? AND archived_at IS NULL", (career_code,))
    return [row["user_id"] for row in rows]


def _lessons_total(user_id: str) -> int:
    roadmap = store.roadmaps.get(uuid.UUID(user_id)) or {}
    return sum(1 for entry in (roadmap.get("activity_plan") or {}).values() if entry.get("kind", "LEARNING") == "LEARNING")


def _figures(user_ids: list[str], since: Optional[datetime], now: datetime) -> dict[str, dict]:
    from backend.learning_cycle_service import last_learning_at
    from backend.learning_journey import elapsed_seconds
    from backend.lesson_checks import LESSON_CHECK_KIND

    figures = {key: {"user_id": key, "study_seconds": 0, "days": set(), "checks": 0, "lesson_checks": 0, "reviews": 0, "lessons_passed": 0} for key in user_ids}
    if not figures:
        return {}
    marks = ", ".join("?" * len(user_ids))
    for row in store.db.query(f"SELECT * FROM study_sessions WHERE user_id IN ({marks}) AND archived_by_run IS NULL", user_ids):
        started = _instant(row["started_at"])
        if since and (not started or started < since):
            continue
        figures[row["user_id"]]["study_seconds"] += elapsed_seconds(row)
        if started:
            figures[row["user_id"]]["days"].add(started.date())
    for row in store.db.query(f"SELECT user_id, submitted_at, json_extract(payload, '$.kind') AS kind FROM micro_assessments WHERE user_id IN ({marks}) "
                              "AND submitted_at IS NOT NULL AND status != 'ARCHIVED'", user_ids):
        submitted = _instant(row["submitted_at"])
        if since and (not submitted or submitted < since):
            continue
        entry = figures[row["user_id"]]
        entry["checks"] += 1
        entry["lesson_checks" if row["kind"] == LESSON_CHECK_KIND else "reviews"] += 1
    for row in store.db.query(f"SELECT user_id, COUNT(DISTINCT activity_id) AS n FROM micro_assessments WHERE user_id IN ({marks}) AND status = 'PASSED' "
                              "AND json_extract(payload, '$.kind') = ? GROUP BY user_id", [*user_ids, LESSON_CHECK_KIND]):
        figures[row["user_id"]]["lessons_passed"] = int(row["n"])
    for key, entry in figures.items():
        total = _lessons_total(key)
        last = last_learning_at(key)
        studied = bool(store.db.one("SELECT 1 AS yes FROM study_sessions WHERE user_id = ? LIMIT 1", (key,))) or entry["lessons_passed"] > 0
        if total and entry["lessons_passed"] >= total:
            state = "COMPLETED"
        elif not studied:
            state = "NOT_STARTED"
        elif last and now - last < timedelta(days=ACTIVE_DAYS):
            state = "ACTIVE"
        else:
            state = "PAUSED"
        entry.update(lessons_total=total, percent=round(100 * min(entry["lessons_passed"], total) / total) if total else 0, status=state,
                     last_active=last.isoformat() if last and studied else None, study_days=len(entry.pop("days")))
    return figures


def _sort_key(sort: str):
    return {
        "hours": lambda item: (-item["study_seconds"], -item["study_days"]),
        "checks": lambda item: (-item["checks"], -item["study_seconds"]),
        "lessons": lambda item: (-item["lessons_passed"], -item["study_seconds"]),
        "days": lambda item: (-item["study_days"], -item["study_seconds"]),
    }[sort]


def ranked(figures: list[dict], sort: str) -> list[dict]:
    """Sorted, with ties sharing a place ("1, 2, 2, 4")."""
    key = _sort_key(sort)
    entries = sorted(figures, key=key)
    previous, start = None, 0
    for position, entry in enumerate(entries):
        if key(entry) != previous:
            previous, start = key(entry), position
        entry["rank"] = start + 1
    return entries


def board(user_id: uuid.UUID, period: str = "30", sort: str = "hours", career_code: str = "DATA_ANALYST") -> dict:
    """The leaderboard as this learner may see it."""
    from backend.insights import VISIBLE_FIELD, _shown_avatar, _shown_name

    if period not in PERIODS:
        raise ValueError("Khoảng thời gian không hợp lệ.")
    if sort not in SORTS:
        raise ValueError("Cách xếp hạng không hợp lệ.")
    now = utcnow()
    days = PERIODS[period]
    since = now - timedelta(days=days) if days else None
    population = _population(career_code)
    me = str(user_id)
    entries = ranked(list(_figures(population, since, now).values()), sort)
    mine = next((item for item in entries if item["user_id"] == me), None)
    total = len(entries)

    def view(entry: dict) -> dict:
        is_me = entry["user_id"] == me
        return {"rank": entry["rank"], "is_me": is_me, "name": "Bạn" if is_me else _shown_name(entry["user_id"]), "avatar": _shown_avatar(entry["user_id"], is_me),
                "study_hours": round(entry["study_seconds"] / 3600, 1), "study_days": entry["study_days"], "checks": entry["checks"],
                "lesson_checks": entry["lesson_checks"], "reviews": entry["reviews"], "lessons_passed": entry["lessons_passed"],
                "lessons_total": entry["lessons_total"], "percent": entry["percent"], "status": entry["status"], "status_label": STATUS_LABELS[entry["status"]],
                "last_active": entry["last_active"]}

    shown = [view(entry) for entry in entries[:BOARD_SIZE]]
    if mine and not any(entry is mine for entry in entries[:BOARD_SIZE]):
        shown.append(view(mine))
    enough = total >= MIN_COHORT
    group = None
    if enough:
        hours = [entry["study_seconds"] / 3600 for entry in entries]
        group = {"average_hours": round(sum(hours) / total, 1), "average_checks": round(sum(entry["checks"] for entry in entries) / total, 1),
                 "status_counts": {state: sum(1 for entry in entries if entry["status"] == state) for state in STATUS_LABELS}}
    return {
        "period": period, "sort": sort, "periods": list(PERIODS), "sorts": list(SORTS), "total": total, "min_cohort": MIN_COHORT, "enough": enough,
        "board": shown, "me": view(mine) if mine else None, "group": group,
        "top_percent": max(1, math.ceil(mine["rank"] / total * 100)) if mine and enough else None,
        "visible": bool((store.profiles.get(user_id) or {}).get(VISIBLE_FIELD)),
        "rule": SORT_RULES[sort] + " Mỗi người chỉ tính dữ liệu học của chính họ; người chưa bấm giờ học có 0 giờ.",
    }
