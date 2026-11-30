"""6.6: AI in the learning process. The AI's replies are faked here; what is tested is what the system does with them:
every reply is checked against data the system holds, and anything unbacked is dropped or the rule result is kept.

1. JD analysis: quotes must be in the JD, skill codes in the catalogue; one AI call per JD version; owner only.
2. AI regrading: only written criteria the rules missed, only upwards, only with a real quote from the answer, a
   trend quote must state the answer key's direction, critical gates are untouched.
3. Personalised roadmap: the AI's weeks are used only if they hold exactly the chosen lessons, respect prerequisites,
   weekly hours and the deadline; otherwise the rule plan is kept with the reason.
4. Roadmap check: the status comes from stored records; sentences with numbers not in the facts are dropped.
5. Resource picks: only approved candidates; an unknown id is dropped.
"""
from __future__ import annotations

import pytest

from backend import ai_insights, ai_regrade, jd_ai, journey_ai, roadmap_ai
from backend.clock import set_clock
from backend.engine import exam_grader
from backend.store import store
from test_learning_roadmap_2 import sql_only
from v5_helpers import STUDENT, STUDENT_2, STUDENT_ID, client


@pytest.fixture(autouse=True)
def fresh():
    store.reset()
    set_clock(None)
    yield
    set_clock(None)


class FakeAI:
    """Answers by task; records every call."""

    def __init__(self, replies):
        self.replies = replies
        self.calls = []

    def __call__(self, system, payload, schema, *, task, **kwargs):
        self.calls.append((task, payload))
        reply = self.replies[task]
        return reply(payload) if callable(reply) else reply


@pytest.fixture
def fake(monkeypatch):
    def install(replies):
        ai = FakeAI(replies)
        monkeypatch.setattr(ai_insights, "available", lambda: True)
        monkeypatch.setattr(ai_insights, "ask", ai)
        return ai
    return install


# ---------------------------------------------------------------- 1. JD analysis
JD_TEXT = """Vị trí: Data Analyst Intern
Mô tả công việc:
- Viết truy vấn SQL để tổng hợp doanh thu hằng tuần cho phòng kinh doanh.
- Làm sạch dữ liệu đơn hàng và xây dựng dashboard trên Power BI.
Yêu cầu:
- Thành thạo SQL và Excel.
- Biết Python (pandas) là một lợi thế.
- Kỹ năng trình bày báo cáo rõ ràng cho quản lý.
Quyền lợi: làm việc hybrid tại TP.HCM, phụ cấp thực tập."""

JD_REPLY = {
    "summary": "Vị trí thực tập phân tích dữ liệu, trọng tâm là SQL, làm sạch dữ liệu và dashboard.",
    "role": "Data Analyst Intern", "seniority": "Thực tập",
    "responsibilities": ["Tổng hợp doanh thu hằng tuần bằng SQL", "Làm dashboard Power BI"],
    "must_have": [
        {"text": "Thành thạo SQL", "skill_code": "SQL", "quote": "Thành thạo SQL và Excel"},
        {"text": "Có chứng chỉ Google", "skill_code": "SQL", "quote": "Có chứng chỉ Google Data Analytics"},  # not in the JD: dropped
        {"text": "Trình bày báo cáo", "skill_code": "NOT_A_SKILL", "quote": "Kỹ năng trình bày báo cáo rõ ràng"},
    ],
    "nice_to_have": [{"text": "Python pandas", "skill_code": "PYTHON", "quote": "Biết Python (pandas) là một lợi thế"}],
    "tools": ["Power BI", "Excel", "Tableau"],  # Tableau is not in the JD: dropped
    "conditions": ["Hybrid tại TP.HCM"], "watch_outs": ["JD không nêu mức phụ cấp cụ thể"],
    "missed_by_rules": [{"skill_code": "DATA_VIZ", "quote": "xây dựng dashboard trên Power BI"}],
}


def import_jd(headers=STUDENT):
    response = client.post("/jds/import", data={"text": JD_TEXT, "title": "Data Analyst Intern"}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_the_jd_analysis_keeps_only_what_the_jd_backs_up():
    clean = jd_ai.check(JD_REPLY, JD_TEXT, {"SQL"})
    assert [item["quote"] for item in clean["must_have"]] == ["Thành thạo SQL và Excel", "Kỹ năng trình bày báo cáo rõ ràng"]
    assert clean["must_have"][1]["skill_code"] is None  # an unknown code is not shown as a skill
    assert clean["tools"] == ["Power BI", "Excel"]
    assert [item["skill_code"] for item in clean["missed_by_rules"]] == ["DATA_VIZ"]
    assert clean["dropped"] == 2


def test_a_learner_jd_is_analysed_once_and_only_its_owner_can_read_it(fake):
    ai = fake({"jd_analysis_summary": JD_REPLY})
    jd = import_jd()
    path = f"/jds/{jd['jd_id']}/versions/{jd['jd_version']}/ai-analysis"
    assert client.get(path, headers=STUDENT).json()["status"] == "NONE"
    first = client.post(path, headers=STUDENT).json()
    assert first["status"] == "READY" and first["analysis"]["summary"].startswith("Vị trí thực tập")
    again = client.post(path, headers=STUDENT).json()
    assert again["analysis"]["generated_at"] == first["analysis"]["generated_at"] and len(ai.calls) == 1
    assert client.get(path, headers=STUDENT_2).status_code == 404
    assert client.delete(f"/jds/{jd['jd_id']}", headers=STUDENT).status_code == 200
    assert store.db.one("SELECT COUNT(*) AS n FROM ai_insights WHERE kind = 'JD_ANALYSIS'")["n"] == 0


def test_without_the_ai_the_jd_review_says_so_and_nothing_is_stored():
    jd = import_jd()
    path = f"/jds/{jd['jd_id']}/versions/{jd['jd_version']}/ai-analysis"
    assert client.get(path, headers=STUDENT).json() == {"status": "NONE", "ai_available": False}
    assert client.post(path, headers=STUDENT).status_code == 503


def test_an_analysis_with_nothing_backed_is_refused(fake):
    fake({"jd_analysis_summary": {**JD_REPLY, "must_have": [{"text": "x", "skill_code": "SQL", "quote": "không có trong JD này đâu"}], "responsibilities": []}})
    jd = import_jd()
    assert client.post(f"/jds/{jd['jd_id']}/versions/{jd['jd_version']}/ai-analysis", headers=STUDENT).status_code == 502


# ---------------------------------------------------------------- 2. AI regrading of written criteria
GOOD_ACTION = "Nhóm bán hàng phải gọi lại từng khách đã hủy đơn trong tháng 2 để tìm nguyên nhân."
EMAIL = f"""Kính gửi anh chị,
Tháng 01/2026 doanh thu ròng đạt 630.000 và tháng 02/2026 đạt 540.000.
Tổng doanh thu tháng 2 thấp hơn tháng trước khoảng 14%.
{GOOD_ACTION}
Dữ liệu chỉ có hai tháng, chưa thể kết luận nguyên nhân."""


def report_question():
    item = next(entry for entry in exam_grader.BANK["items"] if entry["item_id"] == "WC-2")
    return {**item, "question_id": "Q1", "dataset": exam_grader.BANK["datasets"]["A"], "gates": item.get("gates", [])}


def test_the_rules_alone_miss_these_two_criteria():
    outcomes, gates = exam_grader.evaluate_question(report_question(), EMAIL)
    assert not outcomes["action"]["passed"] and not outcomes["trend"]["passed"] and gates == []


def test_the_ai_confirms_a_missed_criterion_only_with_a_real_quote(fake):
    question = report_question()
    fake({"exam_ai_regrade": {"criteria": [
        {"case_id": "action", "met": True, "quote": GOOD_ACTION, "reason": "Có hành động cụ thể."},
        {"case_id": "trend", "met": True, "quote": "Tổng doanh thu tháng 2 thấp hơn tháng trước", "reason": "Nói doanh thu giảm."},
    ]}})
    outcomes, violated = exam_grader.evaluate_question(question, EMAIL)
    regraded = ai_regrade.make_regrader()(question, EMAIL, outcomes, violated)
    assert regraded["action"]["passed"] and regraded["action"]["graded_by"] == "AI" and regraded["action"]["rule_result"]
    # "thấp hơn" states no direction word the trend reader knows, so the trend is not confirmed from that quote.
    assert not regraded["trend"]["passed"]
    assert all(regraded[key] == outcomes[key] for key in ("figures", "limit"))


@pytest.mark.parametrize("verdict", [
    {"case_id": "action", "met": True, "quote": "Nhóm marketing nên chạy khuyến mãi lớn ngay tuần sau", "reason": "bịa"},  # not in the answer
    {"case_id": "action", "met": True, "quote": "Email cần có số liệu, xu hướng, một khuyến nghị hành động", "reason": "chép đề"},
    {"case_id": "action", "met": False, "quote": GOOD_ACTION, "reason": "không"},
    {"case_id": "figures", "met": True, "quote": GOOD_ACTION, "reason": "không được chấm số liệu"},
])
def test_unbacked_ai_verdicts_change_nothing(fake, verdict):
    question = report_question()
    answer = EMAIL + "\nEmail cần có số liệu, xu hướng, một khuyến nghị hành động."
    fake({"exam_ai_regrade": {"criteria": [verdict]}})
    outcomes, violated = exam_grader.evaluate_question(question, answer)
    assert ai_regrade.make_regrader()(question, answer, outcomes, violated) == outcomes


def test_a_trend_quote_must_state_the_answer_keys_direction(fake):
    question = report_question()
    answer = EMAIL.replace("Tổng doanh thu tháng 2 thấp hơn tháng trước khoảng 14%.", "Tháng 2 tổng doanh thu giảm so với tháng 1.\nRiêng khu vực Bắc thì doanh thu tăng mạnh.")
    fake({"exam_ai_regrade": {"criteria": [{"case_id": "trend", "met": True, "quote": "Riêng khu vực Bắc thì doanh thu tăng mạnh", "reason": "sai"}]}})
    outcomes, violated = exam_grader.evaluate_question(question, answer)
    assert outcomes["trend"]["passed"]  # the rules already read the overall trend right here
    wrong = answer.replace("Tháng 2 tổng doanh thu giảm so với tháng 1.", "Tháng 2 tổng doanh thu thay đổi so với tháng 1.")
    outcomes, violated = exam_grader.evaluate_question(question, wrong)
    assert not ai_regrade.make_regrader()(question, wrong, outcomes, violated)["trend"]["passed"]


def test_no_regrade_of_a_trend_flagged_as_a_critical_error(fake):
    question = report_question()
    ai = fake({"exam_ai_regrade": {"criteria": []}})
    wrong = EMAIL.replace("thấp hơn tháng trước khoảng 14%", "tăng so với tháng trước")
    outcomes, violated = exam_grader.evaluate_question(question, wrong)
    assert "CG_WRONG_TREND" in violated
    ai_regrade.make_regrader()(question, wrong, outcomes, violated)
    assert all(case["case_id"] != "trend" for _, payload in ai.calls for case in payload["criteria"])


def test_without_the_ai_the_exam_is_graded_by_the_rules_alone():
    question = report_question()
    plain = exam_grader.verify_exam([question], {"Q1": EMAIL})
    hooked = exam_grader.verify_exam([question], {"Q1": EMAIL}, regrade=ai_regrade.make_regrader())
    assert plain == hooked


def test_an_ai_confirmed_criterion_raises_the_score_in_verify_exam(fake):
    question = report_question()
    fake({"exam_ai_regrade": {"criteria": [{"case_id": "action", "met": True, "quote": GOOD_ACTION, "reason": "ok"}]}})
    plain = exam_grader.verify_exam([question], {"Q1": EMAIL})
    hooked = exam_grader.verify_exam([question], {"Q1": EMAIL}, regrade=ai_regrade.make_regrader())
    assert hooked["skill_results"]["WRITTEN_COMM"]["score"] > plain["skill_results"]["WRITTEN_COMM"]["score"]
    assert hooked["test_cases"]["Q1.action"]["actual_summary"].startswith("AI đối chiếu đáp án")


def test_the_review_explains_an_ai_regraded_criterion():
    from backend.exam_service import _explain_case

    text = _explain_case({"passed": True, "description": "Có khuyến nghị hành động", "actual_summary": f"AI đối chiếu đáp án: “{GOOD_ACTION}”"})
    assert text.startswith("Đúng (AI chấm lại theo đáp án)") and GOOD_ACTION in text


# ---------------------------------------------------------------- 3. Personalised roadmap
LESSONS = {
    "A": {"activity_id": "A", "estimated_hours": 3, "prerequisites": []},
    "B": {"activity_id": "B", "estimated_hours": 2, "prerequisites": ["A"]},
    "C": {"activity_id": "C", "estimated_hours": 4, "prerequisites": []},
}


@pytest.mark.parametrize("weeks,problem", [
    ([{"week_number": 1, "activity_ids": ["A", "B"]}, {"week_number": 2, "activity_ids": ["C"]}], None),
    ([{"week_number": 1, "activity_ids": ["B", "A"]}, {"week_number": 2, "activity_ids": ["C"]}], "tiên quyết"),
    ([{"week_number": 1, "activity_ids": ["A", "C"]}, {"week_number": 2, "activity_ids": ["B"]}], "vượt"),
    ([{"week_number": 1, "activity_ids": ["A", "B"]}], "thiếu"),
    ([{"week_number": 1, "activity_ids": ["A", "B"]}, {"week_number": 9, "activity_ids": ["C"]}], "thời hạn"),
    ([{"week_number": 1, "activity_ids": ["A", "B"]}, {"week_number": 2, "activity_ids": ["A"]}, {"week_number": 3, "activity_ids": ["C"]}], "hai lần"),
    ([{"week_number": 1, "activity_ids": ["A", "B", "X"]}, {"week_number": 2, "activity_ids": ["C"]}], "không có"),
])
def test_the_ai_arrangement_is_checked(weeks, problem):
    found = roadmap_ai.check_arrangement(weeks, LESSONS, 6, 4)
    assert (found is None) if problem is None else (problem in found)


def roadmap_reply(payload):
    """Puts every lesson in its own week, in an order that respects prerequisites (as the rule weeks list them)."""
    ids = [aid for week in payload["rule_weeks"] for aid in week["activity_ids"]]
    return {"summary": "Ưu tiên SQL vì khoảng cách lớn nhất.",
            "weeks": [{"week_number": index + 1, "theme": f"Chủ đề {index + 1}", "goal": "Viết được truy vấn tổng hợp.", "activity_ids": [aid]} for index, aid in enumerate(ids)],
            "lesson_reasons": [{"activity_id": aid, "reason": "Bù khoảng cách SQL theo JD."} for aid in ids]}


def test_a_valid_ai_arrangement_is_used_and_kept_while_nothing_changes(fake):
    ai = fake({"roadmap_personalize": roadmap_reply})
    sql_only()
    journey = client.get("/me/journey", headers=STUDENT).json()
    assert journey["planned_by"] == "AI" and journey["ai_plan"]["status"] == "ACCEPTED"
    assert journey["weeks"][0]["theme"] == "Chủ đề 1" and journey["weeks"][0]["goal"]
    lesson = journey["weeks"][0]["topics"][0]["lessons"][0]
    assert lesson["ai_reason"] == "Bù khoảng cách SQL theo JD."
    calls = len(ai.calls)
    assert client.post("/roadmaps", headers=STUDENT).status_code in (200, 201)
    assert len(ai.calls) == calls and client.get("/me/journey", headers=STUDENT).json()["planned_by"] == "AI"


def test_a_broken_ai_arrangement_keeps_the_rule_plan_with_the_reason(fake):
    fake({"roadmap_personalize": lambda payload: {**roadmap_reply(payload), "weeks": [{"week_number": 1, "theme": "x", "goal": "y", "activity_ids": []}]}})
    sql_only()
    journey = client.get("/me/journey", headers=STUDENT).json()
    assert journey["planned_by"] == "RULES" and journey["ai_plan"]["status"] == "REJECTED" and "thiếu bài học" in journey["ai_plan"]["note"]
    assert all(not week["theme"] for week in journey["weeks"])


def test_without_the_ai_the_roadmap_is_the_rule_plan():
    sql_only()
    journey = client.get("/me/journey", headers=STUDENT).json()
    assert journey["planned_by"] == "RULES" and journey["ai_plan"]["status"] == "NOT_CONFIGURED"


# ---------------------------------------------------------------- 4. Roadmap check
def test_the_roadmap_check_drops_invented_numbers_and_unknown_lessons(fake):
    sql_only()
    lesson_id = client.get("/me/journey", headers=STUDENT).json()["next_lesson"]["activity_id"]
    ai = fake({"roadmap_check": {"headline": "Bạn chưa bắt đầu.", "assessment": "Bạn đã học 37 giờ trong tuần này.",
                                 "actions": [{"text": "Mở bài đầu tiên và học 30 phút hôm nay.", "activity_id": lesson_id},
                                             {"text": "Bấm giờ khi học bài đầu tiên.", "activity_id": "NOT_A_LESSON"}]}})
    first = client.get("/me/journey/ai-check", headers=STUDENT).json()
    assert first["status"] == "NOT_STARTED" and first["ai"] is None and first["rule_text"]
    # "37 giờ" is not in the facts, so the assessment is dropped and the reply is not used.
    refused = client.post("/me/journey/ai-check", headers=STUDENT).json()
    assert refused["ai"] is None and refused["ai_error"] == "AI_UNBACKED"
    ai.replies["roadmap_check"] = {"headline": "Bạn chưa bắt đầu.", "assessment": "Hãy bắt đầu với bài đầu tiên của tuần 1.",
                                   "actions": [{"text": "Mở bài đầu tiên và bấm giờ.", "activity_id": lesson_id}, {"text": "Ghi chú lại chỗ chưa hiểu.", "activity_id": "NOT_A_LESSON"},
                                               {"text": "Học 137 phút mỗi ngày.", "activity_id": ""}]}
    made = client.post("/me/journey/ai-check", headers=STUDENT).json()["ai"]
    assert made["actions"][0]["activity_id"] == lesson_id and made["actions"][1]["activity_id"] is None
    assert made["dropped"] == 1  # "137 phút" is not a figure of the facts
    calls = len(ai.calls)
    assert client.post("/me/journey/ai-check", headers=STUDENT).json()["ai"]["generated_at"] == made["generated_at"] and len(ai.calls) == calls


def test_numbers_must_come_from_the_facts():
    assert ai_insights.numbers_backed("Bạn đã đạt 3/12 bài.", {"done": 3, "total": 12})
    assert not ai_insights.numbers_backed("Bạn đã học 40 giờ.", {"hours": 6.0})


# ---------------------------------------------------------------- 5. Resource picks
def test_resource_picks_are_only_approved_candidates(fake):
    sql_only()
    lesson_id = client.get("/me/journey", headers=STUDENT).json()["next_lesson"]["activity_id"]
    first = client.get(f"/me/journey/lessons/{lesson_id}/ai-resources", headers=STUDENT).json()
    assert first["ai"] is None and first["candidates"] > 0
    pool = [item["resource_id"] for item in __import__("backend.resource_ai", fromlist=["candidates"]).candidates(store.get_activity(lesson_id))]
    fake({"resource_picks": {"note": "Bắt đầu từ bài thực hành.", "picks": [
        {"resource_id": "MADE-UP-COURSE", "why": "x", "focus": "y"},
        {"resource_id": pool[0], "why": "Sát bài học.", "focus": "GROUP BY"}]}})
    made = client.post(f"/me/journey/lessons/{lesson_id}/ai-resources", headers=STUDENT).json()["ai"]
    assert [item["resource_id"] for item in made["picks"]] == [pool[0]] and made["picks"][0]["url"]
    assert client.get("/me/journey/lessons/NOT_IN_ROADMAP/ai-resources", headers=STUDENT).status_code == 404


def test_ai_output_is_the_learners_data():
    from backend.database import USER_TABLES

    assert ("ai_insights", "scope") in USER_TABLES
    assert store.db.one("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'ai_insights'")
