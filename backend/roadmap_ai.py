"""6.6: the AI personalises the roadmap; the rule scheduler checks it.

The rules still choose WHICH lessons the learner needs (from the verified gap and the approved catalogue) and
produce a valid weekly plan. The AI then proposes how to arrange those same lessons for this learner: the order
and week of each lesson, a theme and a goal for every week, and a one-line reason per lesson tied to the learner's
gap and the JD. The proposal is used only if every check passes:

- exactly the lessons the rules chose, each once, whole (no lesson is split, none added or dropped);
- no week over the learner's weekly hours, and no week past the deadline;
- every prerequisite in an earlier week, or earlier in the same week.

If a lesson had to be split across weeks, or there are placement tests in the plan, the AI keeps the rule weeks and
only writes themes, goals and reasons. If the AI is not configured, fails, or its proposal breaks a check, the rule
plan is kept and the reason is recorded. Nothing about levels, hours or lessons is invented.
"""
from __future__ import annotations

import copy
import time
from typing import Optional

from backend import ai_insights

EPSILON = 1e-9
SYSTEM = (
    "Bạn là người hướng dẫn học Data Analyst. Sắp xếp các bài học trong 'lessons' thành lộ trình theo tuần cho người học này. "
    "Dùng đúng các activity_id đã cho, mỗi bài đúng một lần, không chia nhỏ bài, không thêm bài. Tổng estimated_hours mỗi tuần "
    "không vượt weekly_hours; số tuần không vượt timeline_weeks; bài tiên quyết (prerequisites) phải đứng trước. "
    "Ưu tiên kỹ năng có khoảng cách lớn và trọng số JD cao; gom bài cùng chủ đề vào một tuần khi hợp lý. "
    "Nếu keep_weeks=true thì giữ nguyên các bài của từng tuần như rule_weeks, chỉ viết theme và goal. "
    "theme: tên ngắn của chủ đề tuần (dưới 60 ký tự). goal: một câu nói cuối tuần người học làm được gì. "
    "reason của mỗi bài: một câu vì sao bài này cần cho người học, dựa trên khoảng cách kỹ năng và JD."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "weeks": {"type": "array", "items": {"type": "object", "properties": {
            "week_number": {"type": "integer"}, "theme": {"type": "string"}, "goal": {"type": "string"},
            "activity_ids": {"type": "array", "items": {"type": "string"}}}, "required": ["week_number", "theme", "goal", "activity_ids"]}},
        "lesson_reasons": {"type": "array", "items": {"type": "object", "properties": {
            "activity_id": {"type": "string"}, "reason": {"type": "string"}}, "required": ["activity_id", "reason"]}},
    },
    "required": ["summary", "weeks", "lesson_reasons"],
}


def _hours(activity: dict) -> float:
    return float(activity.get("estimated_hours") or 0)


def check_arrangement(weeks: list[dict], lessons: dict[str, dict], weekly_hours: float, timeline_weeks: int) -> Optional[str]:
    """None when the AI's weeks are a valid plan of exactly these lessons; otherwise what is wrong."""
    seen: list[str] = []
    position: dict[str, tuple[int, int]] = {}
    for week in weeks:
        number = week.get("week_number")
        if not isinstance(number, int) or number < 1 or number > timeline_weeks:
            return f"tuần {number} ngoài thời hạn {timeline_weeks} tuần"
        ids = week.get("activity_ids") or []
        if sum(_hours(lessons[aid]) for aid in ids if aid in lessons) > weekly_hours + EPSILON:
            return f"tuần {number} vượt {weekly_hours:g} giờ"
        for index, aid in enumerate(ids):
            if aid not in lessons:
                return f"bài {aid} không có trong danh sách bài học"
            if aid in position:
                return f"bài {aid} xuất hiện hai lần"
            position[aid] = (number, index)
            seen.append(aid)
    if len({week.get("week_number") for week in weeks}) != len(weeks):
        return "trùng số tuần"
    if set(seen) != set(lessons):
        return "thiếu bài học: " + ", ".join(sorted(set(lessons) - set(seen)))
    for aid, (number, index) in position.items():
        for prerequisite in lessons[aid].get("prerequisites", []):
            if prerequisite in position and position[prerequisite] >= (number, index):
                return f"bài {aid} đứng trước bài tiên quyết {prerequisite}"
    return None


def _inputs(schedule: dict, lessons: dict[str, dict], evaluation: dict, target: dict, weekly_hours: float, timeline_weeks: int, keep: bool) -> dict:
    gaps = [{"skill_code": item["skill_code"], "current_level": item.get("current_level"), "target_level": item.get("target_level"), "gap": item.get("gap"),
             "weight": item.get("weight"), "is_core": item.get("is_core")} for item in evaluation.get("skill_evaluations", [])]
    return {
        "jd": target.get("name"), "weekly_hours": weekly_hours, "timeline_weeks": timeline_weeks, "keep_weeks": keep, "skill_gaps": gaps,
        "lessons": [{"activity_id": aid, "title": item.get("title"), "skill": item.get("target_skill"), "target_level": item.get("target_level"),
                     "estimated_hours": _hours(item), "prerequisites": [p for p in item.get("prerequisites", []) if p in lessons],
                     "outcome": item.get("learning_outcome")} for aid, item in lessons.items()],
        "rule_weeks": [{"week_number": week["week_number"], "activity_ids": list(dict.fromkeys(a["activity_id"] for a in week["activities"]))} for week in schedule["scheduled_weeks"]],
    }


def personalize(schedule: dict, evaluation: dict, target: dict, weekly_hours: float, timeline_weeks: int, user_id=None) -> dict:
    """The schedule to store: the AI arrangement when it passes every check, else the rule plan with the reason."""
    result = copy.deepcopy(schedule)
    result["planned_by"] = "RULES"
    activities = [activity for week in schedule["scheduled_weeks"] for activity in week["activities"]]
    if not activities:
        return result
    if not ai_insights.available():
        result["ai_plan"] = {"status": "NOT_CONFIGURED", "note": "Dịch vụ AI chưa được cấu hình; lộ trình xếp theo quy tắc."}
        return result
    lessons = {activity["activity_id"]: activity for activity in activities}
    keep = any(int(activity.get("total_segments") or 1) > 1 for activity in activities) or any(activity.get("kind", "LEARNING") != "LEARNING" for activity in activities)
    try:
        reply = ai_insights.ask(SYSTEM, _inputs(schedule, lessons, evaluation, target, weekly_hours, timeline_weeks, keep), SCHEMA,
                                task="roadmap_personalize", user_id=user_id, max_output_tokens=4000, deadline=time.monotonic() + 35)
    except ai_insights.Unavailable as error:
        result["ai_plan"] = {"status": "FAILED", "note": f"AI chưa xếp được lộ trình ({error.code}); dùng lộ trình theo quy tắc."}
        return result
    reasons = {item["activity_id"]: ai_insights.clip(item.get("reason"), 240) for item in reply.get("lesson_reasons", []) if item.get("activity_id") in lessons and str(item.get("reason") or "").strip()}
    weeks = sorted(reply.get("weeks", []), key=lambda week: week.get("week_number") if isinstance(week.get("week_number"), int) else 0)
    if keep:
        rule = {week["week_number"]: set(a["activity_id"] for a in week["activities"]) for week in schedule["scheduled_weeks"]}
        proposed = {week.get("week_number"): set(week.get("activity_ids") or []) for week in weeks}
        problem = None if proposed == rule else "AI đổi thứ tự trong khi lộ trình có bài phải chia tuần hoặc bài kiểm tra xếp lớp"
    else:
        problem = check_arrangement(weeks, {aid: lessons[aid] for aid in lessons}, weekly_hours, timeline_weeks)
    if problem:
        result["ai_plan"] = {"status": "REJECTED", "note": f"Đề xuất của AI không đạt kiểm tra ({problem}); dùng lộ trình theo quy tắc."}
        return result
    labels = {week["week_number"]: (ai_insights.clip(week.get("theme"), 60), ai_insights.clip(week.get("goal"), 200)) for week in weeks}
    if keep:
        new_weeks = copy.deepcopy(schedule["scheduled_weeks"])
    else:
        new_weeks = []
        for week in weeks:
            placed = [{**copy.deepcopy(lessons[aid]), "allocated_hours": round(_hours(lessons[aid]), 2), "segment": 1, "total_segments": 1} for aid in week["activity_ids"]]
            if not placed:
                continue
            used = round(sum(item["allocated_hours"] for item in placed), 2)
            new_weeks.append({"week_number": week["week_number"], "allocated_hours": used, "remaining_capacity": round(weekly_hours - used, 2), "activities": placed})
    for week in new_weeks:
        week["theme"], week["goal"] = labels.get(week["week_number"], ("", ""))
        for activity in week["activities"]:
            if activity["activity_id"] in reasons:
                activity["ai_reason"] = reasons[activity["activity_id"]]
    result["scheduled_weeks"] = new_weeks
    result["total_weeks_needed"] = max((week["week_number"] for week in new_weeks), default=0)
    result["planned_by"] = "AI"
    result["ai_plan"] = {"status": "ACCEPTED", "summary": ai_insights.clip(reply.get("summary"), 600), "model": ai_insights.model_name(),
                         "mode": "THEMES_ONLY" if keep else "ARRANGED", "note": "AI sắp xếp và đặt chủ đề; hệ thống đã kiểm tra tiên quyết, số giờ mỗi tuần và thời hạn."}
    return result
