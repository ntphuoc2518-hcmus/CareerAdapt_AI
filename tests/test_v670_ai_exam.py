"""6.7: administrators ask the AI for exam questions; the AI's replies are faked, the checks are real.

- A draft goes through the same automatic check as an expert's question (trusted SQL on four datasets, the
  reference answer at 100/100, wrong answers under 40). A failing draft goes back to the AI with the errors, at most
  twice; a passing one is queued for review, marked as written by the AI; a still-failing one stays a draft.
- Nothing is published without an administrator's approval, with one more checklist point for AI drafts. Since the
  AI wrote it, the administrator who asked may review it. Approved questions join the bank both exams draw from.
- The AI review of a question is advisory and stored until the question changes.
- AI routes run without holding the account lock for minutes.
"""
from __future__ import annotations

import copy
import json

import pytest

from backend import ai_insights, exam_ai
from backend.engine.exam_grader import exam_items
from backend.main import LOCK_FREE_AI
from backend.store import store
from v5_helpers import ADMIN, STUDENT, client

A = "/api/v1"
GOOD = {
    "topic": "Tổng số lượng hàng của đơn hoàn thành", "answer_type": "sql", "workspace": "sql", "minutes": 8, "max_chars": 2000, "placeholder": "SELECT ...",
    "prompt": "Từ bảng orders_raw, viết truy vấn tính tổng quantity của các đơn có status = 'completed' và quantity > 0. Kết quả là một ô duy nhất.",
    "cases": [
        {"id": "runs", "type": "sql_runs", "points": 10, "description": "Câu truy vấn chạy được và trả về dữ liệu"},
        {"id": "result", "type": "sql_result", "points": 90, "expected_sql": "SELECT SUM(CAST(quantity AS REAL)) FROM orders_raw WHERE status = 'completed' AND CAST(quantity AS REAL) > 0", "description": "Tổng số lượng hàng đúng"},
    ],
    "gates": [],
    "reference_answers": {"*": "SELECT SUM(quantity) FROM orders_raw WHERE status = 'completed' AND quantity > 0;"},
}
BAD = {**copy.deepcopy(GOOD), "reference_answers": {"*": "SELECT 1;"}}


@pytest.fixture(autouse=True)
def clean():
    store.reset()
    yield
    store.reset()


class FakeAI:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, system, payload, schema, *, task, **kwargs):
        self.calls.append((task, payload))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return reply


@pytest.fixture
def fake(monkeypatch):
    def install(*replies):
        ai = FakeAI(replies)
        monkeypatch.setattr(ai_insights, "available", lambda: True)
        monkeypatch.setattr(ai_insights, "ask", ai)
        return ai
    return install


def draft_reply(payload):
    return {"payload_json": json.dumps(payload, ensure_ascii=False), "rationale": "Câu đếm đơn hủy, độ khó cơ bản."}


def ai_draft(level=1, focus="đơn bị hủy"):
    return client.post(f"{A}/admin/contributions/ai-draft", json={"skill_code": "SQL", "level": level, "focus": focus}, headers=ADMIN)


def test_a_passing_ai_draft_is_queued_for_review_marked_as_ai(fake):
    ai = fake(draft_reply(GOOD))
    response = ai_draft()
    assert response.status_code == 201, response.text
    item = response.json()
    assert item["status"] == "SUBMITTED" and item["ai_generated"] and item["author_name"].startswith("Trợ lý AI")
    assert item["validation"]["ok"] and all(data["score"] == 100 for data in item["validation"]["datasets"].values())
    assert "ai_solved" in {check["key"] for check in item["review_items"]}
    task, payload = ai.calls[0]
    assert task == "exam_question_draft" and set(payload["datasets"]) == {"A", "B", "C", "D"} and payload["focus_from_admin"] == "đơn bị hủy"
    # Nothing is in the bank yet.
    assert not any(entry.get("contribution_id") == item["contribution_id"] for entry in exam_items())


def test_a_failing_draft_goes_back_to_the_ai_with_the_errors(fake):
    ai = fake(draft_reply(BAD), draft_reply(GOOD))
    item = ai_draft().json()
    assert item["status"] == "SUBMITTED" and len(ai.calls) == 2
    repair = ai.calls[1][1]
    assert repair["check_errors"] and "previous_question" in repair
    assert [attempt.get("ok") for attempt in item["ai_attempts"]] == [False, True]


def test_a_draft_that_never_passes_stays_a_draft_for_the_admin(fake):
    ai = fake(draft_reply(BAD))
    item = ai_draft().json()
    assert item["status"] == "DRAFT" and len(ai.calls) == 1 + exam_ai.MAX_REPAIRS and not item["validation"]["ok"]
    mine = client.get(f"{A}/contributions/mine", headers=ADMIN).json()
    assert [entry["contribution_id"] for entry in mine] == [item["contribution_id"]]


def test_the_admin_approves_an_ai_draft_only_with_every_checklist_point(fake):
    fake(draft_reply(GOOD))
    item = ai_draft().json()
    path = f"{A}/admin/contributions/{item['contribution_id']}/decision"
    without_ai_point = {key: True for key in ("correct", "clear", "level", "safe")}
    assert client.post(path, json={"decision": "APPROVE", "checklist": without_ai_point}, headers=ADMIN).status_code == 422
    approved = client.post(path, json={"decision": "APPROVE", "checklist": {**without_ai_point, "ai_solved": True}}, headers=ADMIN)
    assert approved.status_code == 200, approved.text
    published = approved.json()["published_item_id"]
    # Both the entry exam and the final assessment draw from exam_items().
    assert any(entry.get("item_id") == published for entry in exam_items())


def test_only_administrators_can_ask_and_only_with_an_ai():
    assert client.post(f"{A}/admin/contributions/ai-draft", json={"skill_code": "SQL", "level": 1}, headers=STUDENT).status_code == 403
    assert ai_draft().status_code == 503
    assert client.post(f"{A}/admin/contributions/ai-draft", json={"skill_code": "SQL", "level": 4}, headers=ADMIN).status_code == 422


def test_a_reply_that_is_not_a_question_stores_nothing(fake):
    fake({"payload_json": "không phải JSON", "rationale": ""})
    assert ai_draft().status_code == 502
    assert store.db.one("SELECT COUNT(*) AS n FROM question_contributions")["n"] == 0


def test_the_ai_review_is_advisory_and_stored(fake):
    ai = fake(draft_reply(GOOD))
    item = ai_draft().json()
    ai.replies = [{"summary": "Đề rõ, nên nói rõ status viết thường.", "issues": [
        {"severity": "LOW", "where": "Đề", "text": "Nên nói rõ cách so sánh hoa thường."},
        {"severity": "WRONG", "where": "Tiêu chí", "text": "Chưa có lỗi trọng yếu cho việc quên TRIM."},
        {"severity": "HIGH", "where": "", "text": ""}]}]
    path = f"{A}/admin/contributions/{item['contribution_id']}/ai-review"
    first = client.post(path, headers=ADMIN).json()
    assert [issue["severity"] for issue in first["issues"]] == ["MEDIUM", "LOW"]
    calls = len(ai.calls)
    assert client.post(path, headers=ADMIN).json()["generated_at"] == first["generated_at"] and len(ai.calls) == calls
    # The review changes nothing about the question.
    assert client.get(f"{A}/admin/contributions/{item['contribution_id']}", headers=ADMIN).json()["status"] == "SUBMITTED"


@pytest.mark.parametrize("path", [
    "/api/v1/admin/contributions/ai-draft", "/api/v1/admin/contributions/abc-123/ai-review", "/api/v1/me/journey/ai-check",
    "/api/v1/me/journey/lessons/ACT_SQL_01/ai-resources", "/api/v1/jds/JD-1/versions/2/ai-analysis",
])
def test_ai_routes_do_not_hold_the_account_lock(path):
    assert LOCK_FREE_AI.match(path)


@pytest.mark.parametrize("path", ["/api/v1/admin/contributions/abc/decision", "/api/v1/me/journey", "/api/v1/me/study/start"])
def test_other_routes_still_take_the_lock(path):
    assert not LOCK_FREE_AI.match(path)
