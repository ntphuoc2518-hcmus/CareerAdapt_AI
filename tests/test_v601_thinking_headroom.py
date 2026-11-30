"""6.0.1: Gemini counts a model's thinking inside maxOutputTokens. With gemini-3.5-flash the lesson feedback (900
tokens) was used up by thinking and the JSON came back cut, shown to the learner as "AI chưa phản hồi".

The gateway adds thinking headroom on top of what a feature asks for, and a reply cut by the token limit is reported
as AI_TRUNCATED, not as invalid JSON."""
from __future__ import annotations

import json

import pytest

from backend import config
from backend.ai_service import gateway

SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"], "additionalProperties": False}


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "LLM_API_KEY", "test-key")
    monkeypatch.setattr(config, "LLM_MODEL", "gemini-3.5-flash")
    sent = []

    def answer(finish, text):
        def fake_post(url, body, headers, timeout):
            sent.append(body)
            return {"candidates": [{"finishReason": finish, "content": {"parts": [{"text": "đang nghĩ", "thought": True}, {"text": text}]}}],
                    "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 40, "thoughtsTokenCount": 860}}
        monkeypatch.setattr(gateway, "_post", fake_post)

    return sent, answer


def test_the_limit_sent_to_gemini_leaves_room_for_thinking(gemini, monkeypatch):
    sent, answer = gemini
    monkeypatch.setattr(config, "AI_THINKING_HEADROOM_TOKENS", 4096)
    answer("STOP", json.dumps({"summary": "Bạn làm đúng cả 8 câu."}, ensure_ascii=False))
    result = gateway.structured("Nhận xét", {"facts": {}}, SCHEMA, task="lesson_feedback", max_output_tokens=900)
    assert result == {"summary": "Bạn làm đúng cả 8 câu."}
    assert sent[-1]["generationConfig"]["maxOutputTokens"] == 900 + 4096


def test_a_reply_cut_by_the_limit_is_reported_as_truncated(gemini):
    _, answer = gemini
    answer("MAX_TOKENS", '{"summary": "Bạn làm đúng')
    with pytest.raises(gateway.GatewayError) as caught:
        gateway.structured("Nhận xét", {"facts": {}}, SCHEMA, task="lesson_feedback", max_output_tokens=900)
    assert caught.value.code == "AI_TRUNCATED"


def test_the_headroom_can_be_turned_off(gemini, monkeypatch):
    sent, answer = gemini
    monkeypatch.setattr(config, "AI_THINKING_HEADROOM_TOKENS", 0)
    answer("STOP", json.dumps({"summary": "ok"}))
    gateway.structured("Nhận xét", {}, SCHEMA, task="lesson_feedback", max_output_tokens=900)
    assert sent[-1]["generationConfig"]["maxOutputTokens"] == 900
