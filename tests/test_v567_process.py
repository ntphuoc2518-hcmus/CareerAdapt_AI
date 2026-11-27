"""5.67: a more useful Career Adapt process.

1. The learner may say where a declared level comes from; it is stored next to the level and never counts as evidence.
2. Before the one-time test starts, a preview lists its skills, difficulty and time, without any question content.
3. Before the roadmap is made, an estimate gives the hours it needs, from the same planner the roadmap uses.
"""
import json

import pytest

from backend.engine.exam_grader import tier_for_target
from backend.store import store
from v5_helpers import P, STUDENT, STUDENT_ID, answer_all, client, clock, set_default_jd

LEVELS = {"SQL": 1, "DATA_QUALITY": 0, "PYTHON": 0, "DATA_VIZ": 2, "WRITTEN_COMM": 1}


@pytest.fixture(autouse=True)
def clean():
    store.reset()
    yield
    store.reset()
    clock.set_clock(None)


def confirm(skills):
    return client.post("/api/v1/me/skill-report/confirm", json={"skills": skills, "method": "PICK"}, headers=STUDENT)


def to_exam_step():
    assert client.post(f"{P}/runs", json={"career_code": "DATA_ANALYST"}, headers=STUDENT).status_code == 201
    assert confirm([{"skill_code": code, "level": level, "source": "COURSE"} for code, level in LEVELS.items()]).status_code == 200
    assert set_default_jd().status_code == 200


def test_declared_source_is_stored_and_checked():
    assert client.post(f"{P}/runs", json={"career_code": "DATA_ANALYST"}, headers=STUDENT).status_code == 201
    assert confirm([{"skill_code": "SQL", "level": 1, "source": "MAGIC"}]).status_code == 422
    assert confirm([{"skill_code": "SQL", "level": 1, "source": "PROJECT", "description": "Nguồn: Đồ án, bài tập lớn."}, {"skill_code": "PYTHON", "level": 0}]).status_code == 200
    skills = {item["skill_code"]: item for item in store.get_or_create_profile(STUDENT_ID)["self_reported_skills"]}
    assert skills["SQL"]["evidence_source"] == "PROJECT" and skills["SQL"]["level"] == 1
    assert "evidence_source" not in skills["PYTHON"]
    # Declaring is never evidence: nothing is assessed yet.
    assert not store.get_or_create_profile(STUDENT_ID).get("assessed_skills")


def test_exam_preview_lists_skills_without_question_content():
    assert client.get(f"{P}/exam/preview", headers=STUDENT).status_code == 409  # no run yet
    to_exam_step()
    response = client.get(f"{P}/exam/preview", headers=STUDENT)
    assert response.status_code == 200, response.text
    preview = response.json()
    requirements = store.get_or_create_profile(STUDENT_ID)["target_jd"]["requirements_by_skill"]
    assert preview["tasks"]
    for task in preview["tasks"]:
        assert set(task) == {"label", "skill_code", "tier", "tier_label", "target_level", "declared_level", "answer_type", "answer_kind", "minutes_min", "minutes_max", "weight_percent"}
        assert task["tier"] == tier_for_target(requirements[task["skill_code"]]["target_level"])
        assert task["declared_level"] == LEVELS.get(task["skill_code"])
        assert 0 < task["minutes_min"] <= task["minutes_max"]
    assert preview["total_minutes_min"] == sum(task["minutes_min"] for task in preview["tasks"])
    text = json.dumps(preview, ensure_ascii=False)
    assert "prompt" not in text and "topic" not in text and "dataset" not in text
    # The preview starts nothing: the test is still waiting and its questions match the previewed skills.
    assert client.get(f"{P}/state", headers=STUDENT).json()["exam_status"] in (None, "NOT_STARTED")
    exam = client.post(f"{P}/exam/start", headers=STUDENT)
    assert exam.status_code == 200
    row = store.db.one("SELECT payload FROM exam_attempts ORDER BY started_at DESC LIMIT 1")
    started = json.loads(row["payload"])["questions"]
    assert [(q["skill_code"], q["tier"]) for q in started] == [(t["skill_code"], t["tier"]) for t in preview["tasks"]]
    for question, task in zip(started, preview["tasks"]):
        assert task["minutes_min"] <= question["minutes"] <= task["minutes_max"]


def test_roadmap_estimate_matches_the_planned_roadmap():
    to_exam_step()
    exam = client.post(f"{P}/exam/start", headers=STUDENT).json()
    assert client.get(f"{P}/roadmap/estimate", headers=STUDENT).status_code == 409  # wrong step
    answer_all(exam, "wrong")
    assert client.post(f"{P}/exam/submit", json={}, headers=STUDENT).status_code == 200
    assert client.post(f"{P}/result/confirm", headers=STUDENT).status_code == 200
    estimate = client.get(f"{P}/roadmap/estimate", headers=STUDENT)
    assert estimate.status_code == 200, estimate.text
    estimate = estimate.json()
    assert estimate["lessons"] > 0 and estimate["total_hours"] > 0
    assert round(sum(item["hours"] for item in estimate["skills"]), 2) == estimate["total_hours"]
    assert client.post(f"{P}/roadmap", json={"weekly_hours": 6, "timeline_weeks": 8}, headers=STUDENT).status_code == 200
    roadmap = store.roadmaps[STUDENT_ID]
    planned = [entry for entry in roadmap["activity_plan"].values() if entry.get("kind", "LEARNING") == "LEARNING"]
    unscheduled = [item for item in roadmap["schedule"]["unscheduled_activities"] if item.get("kind", "LEARNING") == "LEARNING" and not str(item["activity_id"]).startswith("GAP:")]
    assert len(planned) + len(unscheduled) == estimate["lessons"]
