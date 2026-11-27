"""5.69: asked "what are the steps of the Career Adapt process", the Assistant answers from the system's own
description of the steps and the learner's real position, instead of a greeting and a status card."""
import pytest

from ai_helpers import call, sent_text, use_fake
from backend import career_process
from backend.ai_service import assistant, tool_registry
from backend.ai_service.career_context import ToolContext
from backend.store import store
from v5_helpers import P, STUDENT, STUDENT_ID, client, clock, set_skills

A = "/api/v1/assistant"
QUESTION = "Quy trình Career Adapt gồm những bước nào và mỗi bước để làm gì?"


@pytest.fixture(autouse=True)
def clean():
    store.reset()
    yield
    store.reset()
    clock.set_clock(None)


def reply(text):
    conversation = client.post(f"{A}/conversations", headers=STUDENT).json()["conversation_id"]
    response = client.post(f"{A}/conversations/{conversation}/messages", json={"content": text, "page": "dashboard"}, headers=STUDENT)
    assert response.status_code == 200, response.text
    return response.json()


def guide():
    return tool_registry.execute("get_career_adapt_process_guide", {}, ToolContext(STUDENT_ID), ("", ""))


def test_the_guide_covers_every_step_and_follows_the_learner():
    data = guide()["data"]
    assert [step["name"] for step in data["steps"]] == [career_process.STEP_LABELS[code] for code in career_process.STEPS]
    assert all(step["purpose"] and step["how"] and step["note"] for step in data["steps"])
    assert data["current_step"] is None and "chưa bắt đầu" in data["next_action"]
    assert {step["state"] for step in data["steps"]} == {"TODO"}
    assert client.post(f"{P}/runs", json={"career_code": "DATA_ANALYST"}, headers=STUDENT).status_code == 201
    assert set_skills().status_code == 200
    data = guide()["data"]
    assert data["current_step"] == "Chọn JD" and "bước 2" in data["next_action"]
    assert [step["state"] for step in data["steps"]] == ["DONE", "CURRENT", "TODO", "TODO", "TODO", "TODO"]
    card = guide()["card"]
    assert card["title"] == "Quy trình Career Adapt" and len(card["rows"]) == 6


def test_the_model_is_told_to_use_the_guide_and_gets_it(monkeypatch):
    answer = "Quy trình có 6 bước:\n1. **Báo cáo kỹ năng**: tự khai mức.\n2. **Chọn JD**\n\n**Bước tiếp theo của bạn**\n- Bắt đầu bước 1."
    fake = use_fake(monkeypatch, [[call("get_career_adapt_process_guide")], answer])
    message = reply(QUESTION)
    assert "get_career_adapt_process_guide" in {tool["name"] for tool in fake.requests[0].tools}
    assert "get_career_adapt_process_guide" in fake.requests[0].system and "không mở đầu bằng lời chào" in fake.requests[0].system
    text = sent_text(fake)
    for code in career_process.STEPS:
        assert career_process.STEP_GUIDE[code]["purpose"] in text
    assert message["content"].startswith("Quy trình có 6 bước")
    assert message["grounding"] == "DATA"
    assert any(card["title"] == "Quy trình Career Adapt" for card in message["cards"])


def test_without_a_model_the_reply_still_lists_every_step(monkeypatch):
    monkeypatch.setattr(assistant.gateway, "is_available", lambda: False)
    message = reply(QUESTION)
    for order, code in enumerate(career_process.STEPS, start=1):
        assert f"{order}. {career_process.STEP_LABELS[code]}:" in message["content"]
    assert "Bước tiếp theo của bạn" in message["content"]


def test_tool_names_never_reach_the_learner(monkeypatch):
    answer = "1. **Báo cáo kỹ năng**: tự khai mức [Bước 1 trong get_career_adapt_process_guide].\nXong rồi [get_career_adapt_process_guide]. Nguồn khác [S9] giữ nguyên."
    use_fake(monkeypatch, [[call("get_career_adapt_process_guide")], answer])
    message = reply(QUESTION)
    assert "get_" not in message["content"] and "[Bước 1" not in message["content"]
    assert message["content"].startswith("1. **Báo cáo kỹ năng**: tự khai mức.")
    assert assistant.strip_tool_mentions("Mức [S1] và [ghi chú]") == "Mức [S1] và [ghi chú]"


def test_numbered_notes_that_point_nowhere_are_removed():
    assert assistant.strip_tool_mentions("Chọn JD [2]. Kết quả [3, 4] và nguồn [S1].") == "Chọn JD. Kết quả và nguồn [S1]."
