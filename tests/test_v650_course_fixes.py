"""6.5: three faults from the learner's review notes.

1. The same lesson showed up in two weeks: a 3-hour lesson was split 2 h + 1 h over weeks 1 and 2 although it fits
   in one week. A lesson that fits in a week is now kept whole; only a lesson longer than a week is split.
2. A correct report email lost the trend and the recommendation marks. "Doanh thu khu vực Bắc tăng ..., tổng doanh thu
   vẫn giảm" was read as saying both directions, and "Bộ phận ... cần rà soát ..." was not seen as a recommendation.
   The checker still decides from the answer key (the trusted SQL result); AI gives no marks.
3. At the end of the course the AI congratulates the learner and the result page sums up the whole plan, from
   stored records only.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from backend.clock import set_clock
from backend.engine import exam_grader
from backend.engine.dag_scheduler import schedule_dag_roadmap
from backend.store import store
from test_learning_roadmap_2 import Clock, answer_final, finish_all_lessons, sql_only
from v5_helpers import STUDENT, client

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def clock():
    fake = Clock()
    set_clock(fake)
    yield fake
    set_clock(None)


@pytest.fixture(autouse=True)
def fresh():
    store.reset()
    set_clock(None)
    yield
    set_clock(None)


# ---------------------------------------------------------------- 1. One lesson, one week
def lesson(activity_id, hours, prerequisites=()):
    return {"activity_id": activity_id, "title": activity_id, "estimated_hours": hours, "prerequisites": list(prerequisites), "splittable": True}


def weeks_of(schedule):
    found = {}
    for week in schedule["scheduled_weeks"]:
        for activity in week["activities"]:
            found.setdefault(activity["activity_id"], []).append(week["week_number"])
    return found


def test_a_lesson_that_fits_in_a_week_is_never_split():
    # The learner's roadmap: 6 h a week; SQL 4 h, then a 3 h lesson that used to become 2 h + 1 h.
    schedule = schedule_dag_roadmap([lesson("SQL", 4), lesson("DQ", 3), lesson("COMM", 2, ["DQ"]), lesson("PY", 3)], 6, 8)
    weeks = weeks_of(schedule)
    assert all(len(found) == 1 for found in weeks.values()), weeks
    assert not schedule["unscheduled_activities"]
    for week in schedule["scheduled_weeks"]:
        assert week["allocated_hours"] <= 6
        assert all(activity["total_segments"] == 1 for activity in week["activities"])


def test_a_lesson_longer_than_a_week_is_still_split_and_finishes():
    schedule = schedule_dag_roadmap([lesson("LONG", 9)], 6, 4)
    assert weeks_of(schedule)["LONG"] == [1, 2]
    assert sum(activity["allocated_hours"] for week in schedule["scheduled_weeks"] for activity in week["activities"]) == 9


def test_the_algorithm_version_changed_so_old_roadmaps_are_replanned_with_a_reason():
    from backend.api.roadmaps import _change_reason
    from backend.engine.roadmap_planner import ALGORITHM_VERSION

    assert ALGORITHM_VERSION == "ROADMAP-4.1"
    previous = {"roadmap_version": 3, "algorithm_version": "ROADMAP-4.0", "target": {}, "weekly_hours_budget": 6, "target_timeline_weeks": 8, "assessed_levels": {}, "completed_activity_ids": []}
    current = {**previous, "algorithm_version": ALGORITHM_VERSION}
    assert "trọn trong một tuần" in _change_reason(previous, current)


# ---------------------------------------------------------------- 2. The report email is graded against the answer key
EMAIL = """Kính gửi Anh/Chị Quản lý,

Tháng 01/2026: 630.000 (4 đơn hàng; trong đó khu vực Nam đạt 380.000, Bắc đạt 150.000).
Tháng 02/2026: 540.000 (3 đơn hàng; trong đó khu vực Nam đạt 320.000 và Bắc đạt 220.000).

2. Xu hướng
Doanh thu ròng Tháng 02 giảm 90.000 (tương đương giảm ~14,3%) so với Tháng 01. Mặc dù doanh thu khu vực Bắc tăng từ 150.000 lên 220.000, tổng doanh thu vẫn giảm do số lượng đơn hoàn thành giảm (từ 4 xuống 3 đơn).

3. Khuyến nghị hành động
Bộ phận vận hành và bán hàng cần rà soát lại quy trình xử lý đơn và liên hệ khách hàng ở các đơn bị hủy trong Tháng 02 để khắc phục điểm nghẽn.

4. Giới hạn của dữ liệu
Quy mô dữ liệu còn nhỏ (chỉ gồm 7 đơn hợp lệ trong 2 tháng), do đó chưa đủ cơ sở để kết luận chính xác nguyên nhân khiến doanh thu Tháng 02 sụt giảm."""


def report_question():
    item = next(entry for entry in exam_grader.BANK["items"] if entry["item_id"] == "WC-2")
    return {**item, "dataset": exam_grader.BANK["datasets"]["A"], "gates": item.get("gates", [])}


def test_the_email_from_the_review_notes_gets_every_mark_it_earned():
    question = report_question()
    # The answer key for dataset A: January 630 000, February 540 000, so revenue fell.
    assert [row[0] for row in exam_grader.expected_rows(question["cases"][0]["expected_sql"], question["dataset"])] == [630000, 540000]
    outcomes, gates = exam_grader.evaluate_question(question, EMAIL)
    assert {key: value["passed"] for key, value in outcomes.items()} == {"figures": True, "trend": True, "action": True, "limit": True}
    assert gates == []


def test_the_wrong_trend_is_still_caught_from_the_answer_key():
    question = report_question()
    wrong = EMAIL.replace("Tháng 02 giảm 90.000", "Tháng 02 tăng 90.000").replace("tổng doanh thu vẫn giảm", "tổng doanh thu vẫn tăng").replace("Tháng 02 sụt giảm", "Tháng 02 thay đổi").replace("(tương đương giảm ~14,3%)", "")
    outcomes, gates = exam_grader.evaluate_question(question, wrong)
    assert not outcomes["trend"]["passed"] and "CG_WRONG_TREND" in gates


def test_a_trend_of_one_region_is_not_the_overall_trend():
    rising, falling = exam_grader._trend("Doanh thu khu vực Bắc tăng từ 150.000 lên 220.000.")
    assert not rising and not falling
    assert exam_grader._trend("Doanh thu tháng 2 giảm so với tháng 1 do số đơn giảm.") == (False, True)
    assert exam_grader._trend("Doanh thu tăng, nhưng số lượng đơn giảm.") == (True, False)


def test_a_recommendation_with_can_and_an_action_counts_but_the_heading_alone_does_not():
    question = report_question()
    only_heading = EMAIL.replace("Bộ phận vận hành và bán hàng cần rà soát lại quy trình xử lý đơn và liên hệ khách hàng ở các đơn bị hủy trong Tháng 02 để khắc phục điểm nghẽn.", "")
    assert not exam_grader.evaluate_question(question, only_heading)[0]["action"]["passed"]
    assert exam_grader.evaluate_question(question, EMAIL)[0]["action"]["passed"]


def test_the_ai_never_sets_marks_and_its_quotes_must_exist():
    grader = (ROOT / "backend/ai_service/llm_grader.py").read_text(encoding="utf-8")
    assert "FAKE_EVIDENCE" in grader and "AI_ABOVE_MACHINE" in grader
    assert "score_submission(blueprint, verifier" in grader


# ---------------------------------------------------------------- 3. End of the course
def test_a_passed_final_shows_the_overview_of_the_whole_plan(clock):
    sql_only()
    finish_all_lessons(clock)
    client.post("/me/final-assessment/start", headers=STUDENT)
    attempt = answer_final("good")
    client.post("/me/final-assessment/submit", headers=STUDENT)
    review = client.get(f"/me/final-assessment/{attempt['attempt_id']}/review", headers=STUDENT).json()
    assert review["passed"]
    journey = review["journey"]
    assert journey["final_score"] == review["score"] and journey["final_attempt_number"] == 1
    assert journey["lesson_checks_passed"] >= review["summary"]["lessons_done"] >= 1
    assert journey["roadmap_plans"] >= 1 and journey["days"] >= 1 and journey["jd_name"]
    # No Career Adapt exam in this run, so no entry score is shown rather than an invented one.
    assert journey["entry_score"] is None


def test_a_failed_final_has_no_completion_overview(clock):
    sql_only()
    finish_all_lessons(clock)
    client.post("/me/final-assessment/start", headers=STUDENT)
    attempt = answer_final("wrong")
    client.post("/me/final-assessment/submit", headers=STUDENT)
    review = client.get(f"/me/final-assessment/{attempt['attempt_id']}/review", headers=STUDENT).json()
    assert not review["passed"] and review["journey"] is None


def test_the_ai_congratulates_only_on_a_completed_course():
    roadmap = (ROOT / "frontend/js/pages/roadmap.js").read_text(encoding="utf-8")
    companion = (ROOT / "frontend/js/companion.js").read_text(encoding="utf-8")
    page = roadmap[roadmap.index("async function finalResultPage"):roadmap.index("async function finalReviewPage")]
    # The congratulation card (and so the AI moment that targets it) exists only on the passed branch.
    assert page.index("data.passed") < page.index("jr-congrats") < page.index("jr-retry")
    assert "journeyCard(data.journey, summary)" in page and '"final-journey-ai"' in page
    assert 'id: "final-complete"' in companion and '#view .jr-congrats' in companion and 'task: "journey_report"' in companion


def test_final_assessment_is_mandatory_to_complete_the_roadmap_and_sends_ai_notification(clock):
    sql_only()
    before = client.get("/me/journey", headers=STUDENT).json()
    assert before["roadmap_stage"] == "LEARNING" and before["roadmap_completed"] is False
    assert not [r for r in client.get("/me/reminders", headers=STUDENT).json()["active"] if r["state"] == "FINAL_REQUIRED"]

    # Finishing all weekly lessons unlocks the mandatory final gate and triggers the AI notification, NOT roadmap completion.
    finish_all_lessons(clock)
    mid = client.get("/me/journey", headers=STUDENT).json()
    assert mid["lessons_done"] == mid["lessons_total"]
    assert mid["roadmap_stage"] == "FINAL_REQUIRED" and mid["roadmap_completed"] is False
    active_reminders = client.get("/me/reminders", headers=STUDENT).json()["active"]
    assert any(r["state"] == "FINAL_REQUIRED" and r["payload"].get("final_required") for r in active_reminders)

    # Failing the final assessment keeps the roadmap in FINAL_REQUIRED so the learner continues studying.
    client.post("/me/final-assessment/start", headers=STUDENT)
    answer_final("wrong")
    client.post("/me/final-assessment/submit", headers=STUDENT)
    after_fail = client.get("/me/journey", headers=STUDENT).json()
    assert after_fail["roadmap_stage"] == "FINAL_REQUIRED" and after_fail["roadmap_completed"] is False

    # Passing after the cooldown officially completes the roadmap and retires the mandatory reminder.
    clock.advance(hours=25)
    client.post("/me/final-assessment/start", headers=STUDENT)
    answer_final("good")
    client.post("/me/final-assessment/submit", headers=STUDENT)
    done = client.get("/me/journey", headers=STUDENT).json()
    assert done["roadmap_stage"] == "COMPLETED" and done["roadmap_completed"] is True
    assert not [r for r in client.get("/me/reminders", headers=STUDENT).json()["active"] if r["state"] == "FINAL_REQUIRED"]
