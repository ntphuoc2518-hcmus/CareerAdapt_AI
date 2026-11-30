"""6.6: the AI follows the learner's roadmap and says how it is going and what to do next.

The facts are computed here from stored records (lessons passed, weeks past their end date, study time from the
timer, the next lesson, the expected end date), and the status (on track, behind, ahead...) is decided by those
facts, not by the AI. The AI turns them into a short assessment and two or three concrete next steps. Each step may
point at a lesson of the roadmap (checked), and any sentence holding a number that is not in the facts is dropped,
so the AI cannot invent progress. A reply is stored per day and per set of facts; without the AI the rule text shows.
"""
from __future__ import annotations

import time
import uuid
from datetime import date
from typing import Optional

from backend import ai_insights

KIND = "ROADMAP_CHECK"
STATUS_TEXT = {
    "DONE": "Bạn đã đạt mọi bài trong lộ trình. Bước tiếp theo là bài đánh giá tổng hợp.",
    "NOT_STARTED": "Bạn chưa bắt đầu học bài nào. Hãy mở bài học đầu tiên và bấm giờ để bắt đầu.",
    "BEHIND": "Bạn đang chậm so với lịch: có tuần đã qua ngày kết thúc mà còn bài chưa đạt.",
    "AHEAD": "Bạn đang đi trước lịch: số bài đã đạt nhiều hơn số bài cần xong tới hết tuần này.",
    "ON_TRACK": "Bạn đang theo kịp lịch của lộ trình.",
}
SYSTEM = (
    "Bạn là người theo dõi tiến độ học của một người học Data Analyst. Dựa vào 'facts', viết: headline (một câu ngắn), "
    "assessment (2-3 câu nhận xét tình hình, đúng với status đã cho), actions (2-3 việc cụ thể nên làm trong vài ngày tới; "
    "nếu việc gắn với một bài trong 'lessons' thì ghi activity_id của bài đó, nếu không để chuỗi rỗng). "
    "Chỉ dùng các con số có trong facts. Không khen quá mức, không trách móc."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"}, "assessment": {"type": "string"},
        "actions": {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "activity_id": {"type": "string"}}, "required": ["text", "activity_id"]}},
    },
    "required": ["headline", "assessment", "actions"],
}


def facts(user_id: uuid.UUID, overview: dict, today: date) -> dict:
    """Plan against what really happened, from the journey overview the roadmap page already shows."""
    weeks = overview.get("weeks") or []
    past = [week for week in weeks if week["end_date"] < today.isoformat()]
    current = overview.get("this_week") or {}
    due_by_week_end = sum(week["lessons_total"] for week in weeks if week["end_date"] < today.isoformat() or week["week_number"] == current.get("week_number"))
    rhythm = overview.get("rhythm") or {}
    done, total = overview.get("lessons_done", 0), overview.get("lessons_total", 0)
    if total and done == total:
        state = "DONE"
    elif not overview.get("study_seconds") and not done:
        state = "NOT_STARTED"
    elif overview.get("behind"):
        state = "BEHIND"
    elif current and done > due_by_week_end:
        state = "AHEAD"
    else:
        state = "ON_TRACK"
    lessons = [{"activity_id": lesson["activity_id"], "title": lesson["title"], "week": week["week_number"], "state": lesson.get("learning_state")}
               for week in weeks for topic in week["topics"] for lesson in topic["lessons"]]
    return {
        "status": state, "today": today.isoformat(), "lessons_done": done, "lessons_total": total, "percent": overview.get("percent", 0),
        "weeks_total": overview.get("total_weeks"), "weeks_past": len(past), "expected_end_date": overview.get("expected_end_date"),
        "current_week": current.get("week_number"), "current_week_lessons_done": current.get("lessons_done"), "current_week_lessons_total": current.get("lessons_total"),
        "current_week_study_hours": round((current.get("study_seconds") or 0) / 3600, 1) if current else None, "weekly_hours_budget": overview.get("weekly_hours_budget"),
        "lessons_due_by_end_of_this_week": due_by_week_end, "behind": overview.get("behind"),
        "total_study_hours": round((overview.get("study_seconds") or 0) / 3600, 1), "streak_days": rhythm.get("streak_days"), "active_days_last_4_weeks": rhythm.get("active_days"),
        "waiting_checks": overview.get("waiting_checks"), "due_reviews": overview.get("due_reviews"),
        "next_lesson": {key: (overview.get("next_lesson") or {}).get(key) for key in ("activity_id", "title", "week_number")} if overview.get("next_lesson") else None,
        "lessons": lessons,
    }


def check(raw: dict, given: dict) -> dict:
    """Keep the sentences the facts back up and the lesson links that exist."""
    known = {lesson["activity_id"]: lesson["title"] for lesson in given["lessons"]}
    backed = [text for text in (ai_insights.clip(raw.get("headline"), 160), ai_insights.clip(raw.get("assessment"), 700))]
    headline, assessment = [text if ai_insights.numbers_backed(text, given) else "" for text in backed]
    actions, dropped = [], 0
    for item in raw.get("actions", [])[:4]:
        text = ai_insights.clip(item.get("text"), 240)
        if not text or not ai_insights.numbers_backed(text, given):
            dropped += 1
            continue
        activity = item.get("activity_id") if item.get("activity_id") in known else None
        actions.append({"text": text, "activity_id": activity, "title": known.get(activity) if activity else None})
    return {"headline": headline, "assessment": assessment, "actions": actions[:3], "dropped": dropped + (0 if headline else 1) + (0 if assessment else 1)}


def coach(user_id: uuid.UUID, overview: dict, today: date, ask_ai: bool) -> dict:
    """The facts, the rule text, and the AI's reading of them (stored for the day; asked for only when ``ask_ai``)."""
    given = facts(user_id, overview, today)
    view = {"facts": {key: value for key, value in given.items() if key != "lessons"}, "status": given["status"], "rule_text": STATUS_TEXT[given["status"]],
            "ai_available": ai_insights.available(), "ai": None}
    scope, subject, print_ = str(user_id), today.isoformat(), ai_insights.fingerprint([given, ai_insights.PROMPT_VERSION])
    view["ai"] = ai_insights.stored(scope, KIND, subject, print_)
    if view["ai"] or not ask_ai or not view["ai_available"] or given["status"] == "DONE":
        return view
    try:
        raw = ai_insights.ask(SYSTEM, given, SCHEMA, task="roadmap_check", user_id=user_id, max_output_tokens=1500, deadline=time.monotonic() + 40)
    except ai_insights.Unavailable as error:
        view["ai_error"] = error.code
        return view
    clean = check(raw, given)
    if not clean["assessment"] or not clean["actions"]:
        view["ai_error"] = "AI_UNBACKED"
        return view
    view["ai"] = ai_insights.keep(scope, KIND, subject, print_, clean)
    return view
