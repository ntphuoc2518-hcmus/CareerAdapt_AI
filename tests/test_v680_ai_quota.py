"""6.8: how much AI is left today.

The provider never says how many requests are left. It says which quota ran out when it refuses (HTTP 429 with
QuotaFailure and RetryInfo); the system keeps that, counts its own calls since the provider's day began, and stops
asking until the time the provider gave. The token budget is the system's own and is exact.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from backend import ai_insights, ai_quota, config
from backend.ai_service import gateway, guardrails
from backend.clock import utcnow
from backend.store import store
from v5_helpers import ADMIN, STUDENT, STUDENT_ID, client

A = "/api/v1"
# The shape Gemini returned on 2026-11-30 for the Free Tier daily limit (message shortened).
REFUSAL = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota.", "details": [
    {"@type": "type.googleapis.com/google.rpc.Help", "links": []},
    {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{
        "description": "Generate content requests per day limit exceeded on Free Tier.",
        "quotaMetric": "generativelanguage.googleapis.com/generate_content_free_tier_requests",
        "quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaDimensions": {"location": "global", "model": "gemini-3.6-flash"}, "quotaValue": "20"}]},
    {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "52922s"}]}}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    store.reset()
    monkeypatch.setattr(gateway, "is_available", lambda: True)
    yield
    store.reset()


def calls(count, task="assistant_turn", user_id=STUDENT_ID, tokens=100):
    for _ in range(count):
        gateway.trace(task, "OK", model="gemini-test", user_id=user_id, input_tokens=tokens, output_tokens=0)


def refused(quota, user_id=STUDENT_ID):
    gateway.trace("jd_analysis_summary", "FAILED", model="gemini-test", user_id=user_id, error="AI_RATE_LIMITED", detail={"quota": quota})


def test_the_refusal_names_the_daily_free_tier_quota():
    quota = gateway.quota_from(REFUSAL)
    assert quota == {"metric": "generativelanguage.googleapis.com/generate_content_free_tier_requests", "quota_id": "GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                     "model": "gemini-3.6-flash", "period": "DAY", "free_tier": True, "limit": 20, "retry_seconds": 52922}
    assert gateway.quota_from({"error": {"message": "no details"}}) is None


def test_requests_left_are_counted_from_our_calls_and_the_configured_limit(monkeypatch):
    monkeypatch.setattr(config, "AI_PROVIDER_DAILY_REQUESTS", 20, raising=False)
    calls(3)
    calls(2, task="embedding")  # a separate quota
    gateway.trace("roadmap_check", "FAILED", model="gemini-test", user_id=STUDENT_ID, error="AI_QUOTA_EXHAUSTED")  # never sent
    quota = ai_quota.provider_quota()
    assert quota["state"] == "OK" and quota["used_today"] == 3 and quota["remaining"] == 17 and quota["source"] == "CONFIG" and quota["estimated"]


def test_a_daily_refusal_marks_the_quota_exhausted_until_the_time_given():
    calls(20)
    refused({**gateway.quota_from(REFUSAL), "retry_seconds": 60})
    quota = ai_quota.provider_quota()
    assert quota["state"] == "EXHAUSTED" and quota["remaining"] == 0 and quota["limit"] == 20 and quota["free_tier"]
    assert datetime.fromisoformat(quota["resets_at"]) - datetime.fromisoformat(quota["refused_at"]) == timedelta(minutes=1)
    # After the time the provider gave, the refusal no longer blocks; only our own count (20 of 20) still says none left.
    later = ai_quota.provider_quota(utcnow() + timedelta(minutes=2))  # minutes, so the provider's day does not roll over
    assert "refused_at" not in later and later["used_today"] == 20 and later["remaining"] == 0


def test_no_call_is_sent_while_the_quota_is_exhausted(monkeypatch):
    refused({**gateway.quota_from(REFUSAL), "retry_seconds": 3600})
    monkeypatch.setattr(gateway, "structured", lambda *args, **kwargs: pytest.fail("the provider was asked although its quota is used up"))
    with pytest.raises(ai_insights.Unavailable) as error:
        ai_insights.ask("x", {}, {"type": "object"}, task="roadmap_check", user_id=STUDENT_ID)
    assert error.value.code == "AI_QUOTA_EXHAUSTED"
    assert "nhà cung cấp" in guardrails.budget_problem(STUDENT_ID)


def test_the_token_budget_applies_to_the_new_ai_features(monkeypatch):
    monkeypatch.setattr(config, "AI_DAILY_TOKENS_PER_USER", 500)
    calls(1, tokens=600)
    monkeypatch.setattr(gateway, "structured", lambda *args, **kwargs: pytest.fail("over budget but still sent"))
    with pytest.raises(ai_insights.Unavailable) as error:
        ai_insights.ask("x", {}, {"type": "object"}, task="resource_picks", user_id=STUDENT_ID)
    assert error.value.code == "AI_BUDGET"
    assert ai_quota.budget(STUDENT_ID)["user"] == {"used": 600, "limit": 500, "remaining": 0}


def test_administrators_see_everything_learners_see_their_part():
    calls(2)
    refused({**gateway.quota_from(REFUSAL), "retry_seconds": 3600})
    admin = client.get(f"{A}/assistant/admin/quota", headers=ADMIN).json()
    assert admin["provider_quota"]["state"] == "EXHAUSTED" and admin["budget"]["total"]["used"] == 200
    assert {row["task"] for row in admin["tasks"]} == {"assistant_turn", "jd_analysis_summary"}
    assert client.get(f"{A}/assistant/admin/quota", headers=STUDENT).status_code == 403
    mine = client.get(f"{A}/assistant/quota", headers=STUDENT).json()
    assert "tasks" not in mine and "total" not in mine["budget"] and mine["budget"]["user"]["used"] == 200
    assert set(mine["provider_quota"]) == {"state", "resets_at", "remaining", "limit", "estimated"}
    status = client.get(f"{A}/assistant/status", headers=STUDENT).json()
    assert status["quota"]["provider_quota"]["state"] == "EXHAUSTED" and status["budget_notice"]


def test_reading_the_quota_never_calls_the_provider(monkeypatch):
    monkeypatch.setattr(gateway, "chat", lambda *args, **kwargs: pytest.fail("reading the quota spent a request"))
    assert client.get(f"{A}/assistant/admin/quota", headers=ADMIN).status_code == 200


def test_every_ai_task_has_a_readable_name():
    assert ai_quota.task_label("assistant") == "Trợ lý AI (trả lời)" and ai_quota.task_label("grading") == "Nhận xét bài làm"
    assert ai_quota.task_label("task_jd_analysis") == "Trợ lý: Phân tích JD của tôi"
    assert ai_quota.task_label("exam_question_draft") == "Soạn đề thi"


def test_the_learner_sees_their_own_use_by_feature_and_when_it_resets():
    from pathlib import Path

    calls(2, task="assistant", tokens=300)
    calls(1, task="task_jd_analysis", tokens=900)
    calls(3, task="assistant", user_id="someone-else", tokens=5000)  # another learner's use is not shown
    mine = client.get(f"{A}/assistant/quota", headers=STUDENT).json()
    usage = mine["usage"]
    assert [(row["label"], row["calls"], row["tokens"]) for row in usage["tasks"]] == [("Trợ lý: Phân tích JD của tôi", 1, 900), ("Trợ lý AI (trả lời)", 2, 600)]
    assert usage["average_per_call"] == 500 and mine["budget"]["user"]["used"] == 1500
    assert datetime.fromisoformat(usage["resets_at"]) - datetime.fromisoformat(mine["budget"]["day_started_at"]) == timedelta(days=1)
    # 6.8.1: one button in the Assistant header instead of banners in the chat.
    root = Path(__file__).resolve().parents[1]
    page = (root / "frontend/index.html").read_text(encoding="utf-8")
    script = (root / "frontend/js/assistant.js").read_text(encoding="utf-8")
    assert 'data-assistant="quota"' in page and "quotaLine" not in script and "drawQuotaButton(); // the token count" in script


def test_every_task_the_code_sends_to_the_ai_has_a_label():
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "backend"
    names = {match for path in root.rglob("*.py") for match in re.findall(r'task="([a-z_]+)"', path.read_text(encoding="utf-8"))} - {"probe"}
    assert names and all(ai_quota.task_label(name) != name for name in names), sorted(name for name in names if ai_quota.task_label(name) == name)


def test_every_view_inside_the_assistant_panel_scrolls_itself():
    """The panel body clips its content (overflow: hidden), so a view placed in it must scroll on its own, like the
    chat log and the history list. The token detail did not, and could not be scrolled with the wheel or a finger."""
    import re
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "frontend/css/app.css").read_text(encoding="utf-8")
    assert re.search(r"\.assistant-body \{[^}]*overflow: hidden", css)
    for selector in (".chat-log", ".chat-history", ".aiq-detail"):
        rule = re.search(re.escape(selector) + r" \{([^}]*)\}", css).group(1)
        assert "overflow-y: auto" in rule and "flex: 1" in rule and ("min-height: 0" in rule or selector == ".chat-history"), selector


def test_background_embeddings_do_not_skew_average_tokens_per_call():
    calls(1, task="task_explain_result", tokens=2574)
    calls(13, task="embedding", tokens=7)
    mine = client.get(f"{A}/assistant/quota", headers=STUDENT).json()
    usage = mine["usage"]
    assert usage["calls"] == 14 and usage["interactive_calls"] == 1
    assert usage["background_tokens"] == 91 and usage["average_per_call"] == 2574
    by_task = {row["task"]: row for row in usage["tasks"]}
    assert by_task["embedding"]["background"] is True and by_task["task_explain_result"]["background"] is False


def test_estimated_turns_left_respects_both_token_budget_and_provider_quota(monkeypatch):
    monkeypatch.setattr(config, "AI_PROVIDER_DAILY_REQUESTS", 20, raising=False)
    calls(16, task="assistant", tokens=1000)
    mine = client.get(f"{A}/assistant/quota", headers=STUDENT).json()
    # Token budget has ~484,000 left (~484 turns), but shared provider quota only has 4 requests left.
    assert mine["provider_quota"]["remaining"] == 4
    assert mine["usage"]["estimated_turns_left"] == 4

    # Fixed standard denominator guarantees spending tokens never increases estimated_turns_left.
    before = client.get(f"{A}/assistant/quota", headers=STUDENT).json()["usage"]["estimated_turns_left"]
    calls(1, task="assistant", tokens=300)  # a very short call must NOT make estimated_turns_left jump up
    after = client.get(f"{A}/assistant/quota", headers=STUDENT).json()["usage"]["estimated_turns_left"]
    assert after <= before

    # When shared system token cap is exhausted by other users, effective_remaining and turns drop to 0.
    monkeypatch.setattr(config, "AI_DAILY_TOKENS_TOTAL", 20000)
    calls(5, task="assistant", user_id="another-learner", tokens=1000)
    mine2 = client.get(f"{A}/assistant/quota", headers=STUDENT).json()
    assert mine2["usage"]["system_budget_out"] is True
    assert mine2["usage"]["effective_remaining"] == 0 and mine2["usage"]["estimated_turns_left"] == 0


def test_refusal_clears_on_admin_unlock_without_deleting_audit_traces():
    refused({**gateway.quota_from(REFUSAL), "retry_seconds": 3600})
    assert ai_quota.provider_quota()["state"] == "EXHAUSTED"
    assert client.post(f"{A}/assistant/admin/quota/clear-refusal", headers=STUDENT).status_code == 403
    res = client.post(f"{A}/assistant/admin/quota/clear-refusal", headers=ADMIN)
    assert res.status_code == 200 and res.json()["cleared"] == 1
    assert res.json()["quota"]["provider_quota"]["state"] != "EXHAUSTED"
    # Historical refusal count stays intact in admin statistics.
    tasks = {row["task"]: row for row in ai_quota.tasks_today()}
    assert tasks["jd_analysis_summary"]["refused"] == 1
