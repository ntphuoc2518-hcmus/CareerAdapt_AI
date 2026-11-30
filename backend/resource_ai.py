"""6.6: the AI picks approved learning resources for one lesson and this learner.

Candidates are only approved, reachable resources: the lesson's own, plus approved resources of the same skill.
The AI sees the lesson's goals, the learner's level, the criteria they failed in checks of this skill, and which
resources they already marked as seen. It picks up to three and says why and what to focus on. A pick whose id is
not a candidate is dropped, so it can never suggest an unapproved course or a made-up link. Stored per lesson
until the inputs change; without the AI the lesson keeps its usual list.
"""
from __future__ import annotations

import time
import uuid

from fastapi import HTTPException, status

from backend import ai_insights
from backend.catalog import list_resources
from backend.store import store

KIND = "RESOURCE_PICKS"
MAX_CANDIDATES = 15
SYSTEM = (
    "Bạn là người hướng dẫn học Data Analyst. Chọn tối đa 3 học liệu trong 'candidates' phù hợp nhất với bài học và với "
    "chỗ người học còn yếu ('mistakes'), ưu tiên học liệu chưa xem. Với mỗi học liệu: why (một câu vì sao hợp với người học) "
    "và focus (nên tập trung vào phần nào). Chỉ dùng resource_id có trong candidates."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "note": {"type": "string"},
        "picks": {"type": "array", "items": {"type": "object", "properties": {"resource_id": {"type": "string"}, "why": {"type": "string"}, "focus": {"type": "string"}},
                                             "required": ["resource_id", "why", "focus"]}},
    },
    "required": ["note", "picks"],
}


def candidates(activity: dict) -> list[dict]:
    from backend.learning_journey import _resources

    own = [item for item in _resources(activity) if item.get("available")]
    seen = {item["resource_id"] for item in own}
    skill = activity.get("target_skill")
    extra = [item for item in list_resources(store.db, approved_only=True) if skill in (item.get("skill_ids") or []) and item["resource_id"] not in seen]
    pool = [*own, *extra][:MAX_CANDIDATES]
    return [{key: item.get(key) for key in ("resource_id", "title", "provider", "url", "resource_type", "language", "level", "estimated_minutes", "learning_outcome")}
            | {"in_lesson": item["resource_id"] in seen} for item in pool]


def prepare(user_id: uuid.UUID, activity_id: str) -> dict:
    """What the AI is given, read from the learner's data (the caller holds the learner's lock)."""
    from backend.learning_journey import resource_marks
    from backend.mistakes import lesson_mistakes

    activity = store.get_activity(activity_id)
    if not activity:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy bài học.")
    pool = candidates(activity)
    seen = set(resource_marks(user_id, activity_id))
    level = (store.get_or_create_profile(user_id).get("assessed_skills", {}).get(activity.get("target_skill")) or {}).get("level")
    mistakes = [{"check": item.get("check"), "topic": item.get("topic")} for item in lesson_mistakes(user_id, activity)]
    given = {
        "lesson": {"title": activity.get("title"), "skill": activity.get("target_skill"), "target_level": activity.get("target_level"),
                   "outcome": activity.get("learning_outcome"), "objectives": activity.get("learning_objectives", [])},
        "learner_level": level, "mistakes": mistakes, "already_seen": sorted(seen),
        "candidates": [{key: item[key] for key in ("resource_id", "title", "provider", "resource_type", "language", "level", "estimated_minutes", "learning_outcome", "in_lesson")} for item in pool],
    }
    return {"pool": pool, "seen": seen, "given": given}


def picks(user_id: uuid.UUID, activity_id: str, ask_ai: bool, prepared: dict) -> dict:
    """The stored picks, or new ones from the AI (asked without holding the learner's lock)."""
    pool, seen, given = prepared["pool"], prepared["seen"], prepared["given"]
    view = {"ai_available": ai_insights.available(), "ai": None, "candidates": len(pool)}
    if not pool:
        return view
    # What the learner marked as seen changes the 'seen' flags only, not the picks, so it is not part of the fingerprint.
    scope, print_ = str(user_id), ai_insights.fingerprint([{key: value for key, value in given.items() if key != "already_seen"}, ai_insights.PROMPT_VERSION])
    view["ai"] = ai_insights.stored(scope, KIND, activity_id, print_)
    if view["ai"]:
        view["ai"]["picks"] = [{**item, "seen": item["resource_id"] in seen} for item in view["ai"].get("picks", [])]
    if view["ai"] or not ask_ai or not view["ai_available"]:
        return view
    try:
        raw = ai_insights.ask(SYSTEM, given, SCHEMA, task="resource_picks", user_id=user_id, max_output_tokens=1500, deadline=time.monotonic() + 40)
    except ai_insights.Unavailable as error:
        view["ai_error"] = error.code
        return view
    by_id = {item["resource_id"]: item for item in pool}
    chosen = []
    for item in raw.get("picks", [])[:5]:
        resource = by_id.get(item.get("resource_id"))
        if not resource or resource["resource_id"] in {entry["resource_id"] for entry in chosen}:
            continue
        chosen.append({**resource, "seen": resource["resource_id"] in seen, "why": ai_insights.clip(item.get("why"), 240), "focus": ai_insights.clip(item.get("focus"), 200)})
    if not chosen:
        view["ai_error"] = "AI_NO_VALID_PICK"
        return view
    view["ai"] = ai_insights.keep(scope, KIND, activity_id, print_, {"note": ai_insights.clip(raw.get("note"), 300), "picks": chosen[:3]})
    return view
