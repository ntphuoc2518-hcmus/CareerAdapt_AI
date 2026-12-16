"""6.8: how much AI is left today, from what the system recorded and what the provider said.

Two limits apply:

1. The provider's quota (Gemini). Google does not publish "requests left"; it says which quota ran out only when a
   request is refused (HTTP 429 with QuotaFailure and RetryInfo), e.g. the Free Tier's 20 requests per day per model.
   So: the limit is the one the provider named in its last refusal (or AI_PROVIDER_DAILY_REQUESTS when set), the
   requests used are counted from our own trace of every call since the provider's day began (midnight Pacific
   time), and the remaining number is labelled as an estimate (other apps on the same key also use it). When the
   provider refused for the day, the state is EXHAUSTED until the time it gave (retryDelay).
2. The system's own daily token budget (AI_DAILY_TOKENS_PER_USER, AI_DAILY_TOKENS_TOTAL), exactly as
   guardrails.budget_problem enforces it.

Nothing here calls the provider: reading the quota never spends it.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

from backend import config
from backend.clock import utcnow
from backend.store import store

PROVIDER_DAY_ZONE = ZoneInfo("America/Los_Angeles")  # Google's quotas reset at midnight Pacific time
NOT_REQUESTS = ("AI_RATE_LIMITED", "AI_NOT_CONFIGURED", "AI_QUOTA_EXHAUSTED", "AI_BUDGET")
STANDARD_TOKENS_PER_TURN = 2500  # fixed unit so estimated turns left decreases monotonically as tokens are spent
TASK_LABELS = {
    "assistant_turn": "Trợ lý AI (lượt hỏi)", "assistant": "Trợ lý AI (trả lời)", "grading": "Nhận xét bài làm", "lesson_feedback": "Nhận xét bài học", "assistant_summary": "Tóm tắt hội thoại", "embedding": "Tạo vector tri thức", "lesson_content": "Soạn nội dung bài học",
    "jd_analysis_summary": "Phân tích JD", "exam_ai_regrade": "Chấm lại tiêu chí chữ", "roadmap_personalize": "Cá nhân hóa lộ trình",
    "roadmap_check": "Theo dõi lộ trình", "resource_picks": "Gợi ý học liệu", "exam_question_draft": "Soạn đề thi", "exam_question_review": "Soát đề thi", "en_translate": "Dịch sang tiếng Anh",
}


def provider_day_start(now: Optional[datetime] = None) -> datetime:
    now = now or utcnow()
    local = now.astimezone(PROVIDER_DAY_ZONE)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def _budget_day_start() -> str:
    return utcnow().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()


def _latest_refusal() -> Optional[dict]:
    """The last active quota refusal from the provider (ignored once cleared or followed by a successful generation call)."""
    row = store.db.one("SELECT trace_id, detail, created_at FROM ai_usage_traces WHERE error = 'AI_RATE_LIMITED' AND detail IS NOT NULL ORDER BY created_at DESC LIMIT 1")
    if not row:
        return None
    try:
        parsed = json.loads(row["detail"]) or {}
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, dict) or parsed.get("cleared_at"):
        return None
    quota = parsed.get("quota")
    if not isinstance(quota, dict):
        return None
    later_ok = store.db.one(
        "SELECT 1 AS ok FROM ai_usage_traces WHERE created_at > ? AND status = 'OK' AND model IS NOT NULL AND task != 'embedding' LIMIT 1",
        (row["created_at"],),
    )
    if later_ok:
        return None
    return {**quota, "refused_at": row["created_at"]}


def clear_refusal() -> int:
    """Clear active provider-refusal blocks (e.g. after switching API key or upgrading tier) without deleting usage traces."""
    now = utcnow().isoformat()
    rows = store.db.query("SELECT trace_id, detail FROM ai_usage_traces WHERE error = 'AI_RATE_LIMITED' AND detail IS NOT NULL")
    cleared = 0
    for row in rows:
        try:
            parsed = json.loads(row["detail"]) or {}
        except (TypeError, ValueError):
            continue
        if isinstance(parsed, dict) and not parsed.get("cleared_at") and isinstance(parsed.get("quota"), dict):
            parsed["cleared_at"] = now
            store.db.execute("UPDATE ai_usage_traces SET detail = ? WHERE trace_id = ?", (json.dumps(parsed, ensure_ascii=False), row["trace_id"]))
            cleared += 1
    return cleared


def provider_quota(now: Optional[datetime] = None) -> dict:
    from backend.ai_service import gateway

    now = now or utcnow()
    if not gateway.is_available():
        return {"state": "NOT_CONFIGURED", "limit": None, "used_today": 0, "remaining": None}
    start = provider_day_start(now)
    used = store.db.one(
        f"""SELECT COALESCE(SUM(attempts), 0) AS n FROM ai_usage_traces WHERE created_at >= ? AND model IS NOT NULL AND task != 'embedding'
            AND COALESCE(error, '') NOT IN ({', '.join('?' * len(NOT_REQUESTS))})""", (start.isoformat(), *NOT_REQUESTS))["n"]
    refusal = _latest_refusal()
    daily = refusal if refusal and refusal.get("period") == "DAY" else None
    configured = int(getattr(config, "AI_PROVIDER_DAILY_REQUESTS", 0) or 0)
    limit = configured or (daily or {}).get("limit")
    view: dict[str, Any] = {
        "period": "DAY", "limit": limit, "used_today": int(used), "day_started_at": start.isoformat(),
        "next_reset_at": (start + timedelta(days=1)).isoformat(), "source": "CONFIG" if configured else ("PROVIDER" if limit else None),
        "free_tier": bool((daily or {}).get("free_tier")), "provider_model": (daily or {}).get("model"), "estimated": True,
    }
    if daily and daily.get("retry_seconds") is not None:
        resets = datetime.fromisoformat(daily["refused_at"]) + timedelta(seconds=int(daily["retry_seconds"]))
        if resets > now:
            return {**view, "state": "EXHAUSTED", "remaining": 0, "resets_at": resets.isoformat(), "refused_at": daily["refused_at"]}
    if refusal and refusal.get("period") != "DAY" and datetime.fromisoformat(refusal["refused_at"]) > now - timedelta(minutes=1):
        return {**view, "state": "BUSY", "remaining": max(0, limit - int(used)) if limit else None}
    if not limit:
        return {**view, "state": "UNKNOWN", "remaining": None}
    remaining = max(0, limit - int(used))
    return {**view, "state": "EXHAUSTED" if remaining == 0 else "LOW" if remaining <= max(2, limit // 5) else "OK", "remaining": remaining,
            "resets_at": view["next_reset_at"] if remaining == 0 else None}


def _tokens(user_id: Optional[uuid.UUID] = None) -> int:
    sql = "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) AS n FROM ai_usage_traces WHERE created_at >= ?"
    params: list[Any] = [_budget_day_start()]
    if user_id is not None:
        sql += " AND user_id = ?"
        params.append(str(user_id))
    return int(store.db.one(sql, params)["n"])


def budget(user_id: Optional[uuid.UUID] = None) -> dict:
    total_used = _tokens()
    out = {"total": {"used": total_used, "limit": config.AI_DAILY_TOKENS_TOTAL, "remaining": max(0, config.AI_DAILY_TOKENS_TOTAL - total_used)}}
    if user_id is not None:
        used = _tokens(user_id)
        out["user"] = {"used": used, "limit": config.AI_DAILY_TOKENS_PER_USER, "remaining": max(0, config.AI_DAILY_TOKENS_PER_USER - used)}
    out["day_started_at"] = _budget_day_start()
    return out


def tasks_today() -> list[dict]:
    rows = store.db.query(
        """SELECT task, COUNT(*) AS calls, SUM(CASE WHEN status IN ('FAILED', 'REJECTED') THEN 1 ELSE 0 END) AS failed,
                  SUM(CASE WHEN error = 'AI_RATE_LIMITED' THEN 1 ELSE 0 END) AS refused, COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens
           FROM ai_usage_traces WHERE created_at >= ? AND (model IS NOT NULL OR error IS NOT NULL) GROUP BY task ORDER BY calls DESC""", (provider_day_start().isoformat(),))
    return [{**row, "label": task_label(row["task"])} for row in rows]


def task_label(task: str) -> str:
    if task in TASK_LABELS:
        return TASK_LABELS[task]
    if task.startswith("task_"):
        from backend.ai_service.task_engine import TASKS

        found = TASKS.get(task[5:])
        if found:
            return f"Trợ lý: {found['label']}"
    return task


def exhausted_until() -> Optional[str]:
    """When the provider's daily quota is known to be used up: the time it comes back. Used to skip calls that would be refused."""
    quota = provider_quota()
    return quota.get("resets_at") if quota["state"] == "EXHAUSTED" else None


def my_usage(user_id: uuid.UUID, bud: Optional[dict] = None, pquota: Optional[dict] = None) -> dict:
    """The learner's own AI use in the current budget day: interactive calls separated from background embedding,
    realistic turns remaining, and when the budget resets."""
    start = _budget_day_start()
    rows = store.db.query(
        """SELECT task, COUNT(*) AS calls, COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens FROM ai_usage_traces
           WHERE user_id = ? AND created_at >= ? AND (input_tokens + output_tokens) > 0 GROUP BY task ORDER BY tokens DESC""", (str(user_id), start))
    tasks = [{"task": row["task"], "label": task_label(row["task"]), "calls": row["calls"], "tokens": row["tokens"],
              "background": row["task"] == "embedding"} for row in rows]
    calls = sum(row["calls"] for row in tasks)
    interactive = [row for row in tasks if not row["background"]]
    interactive_calls = sum(row["calls"] for row in interactive)
    interactive_tokens = sum(row["tokens"] for row in interactive)
    background_tokens = sum(row["tokens"] for row in tasks if row["background"])
    avg = round(interactive_tokens / interactive_calls) if interactive_calls else None

    bud = bud or budget(user_id)
    pquota = pquota or provider_quota()
    user_rem = bud["user"]["remaining"] if "user" in bud else 0
    total_rem = bud["total"]["remaining"] if "total" in bud else user_rem
    effective_remaining = min(user_rem, total_rem)
    system_budget_out = total_rem <= 0 < user_rem
    if pquota.get("state") in ("EXHAUSTED", "NOT_CONFIGURED") or effective_remaining <= 0:
        estimated_turns_left = 0
    else:
        # Fixed standard denominator (2,500 tokens/turn) so spending tokens never makes the remaining count jump up.
        turns = effective_remaining // STANDARD_TOKENS_PER_TURN
        if turns == 0 and effective_remaining > 0:
            turns = 1
        if pquota.get("remaining") is not None:
            turns = min(turns, int(pquota["remaining"]))
        estimated_turns_left = int(turns)

    return {
        "tasks": tasks,
        "calls": calls,
        "interactive_calls": interactive_calls,
        "background_tokens": background_tokens,
        "average_per_call": avg,
        "effective_remaining": effective_remaining,
        "system_budget_out": system_budget_out,
        "estimated_turns_left": estimated_turns_left,
        "rate_per_minute": config.AI_CHAT_PER_MINUTE,
        "resets_at": (datetime.fromisoformat(start) + timedelta(days=1)).isoformat(),
    }


def overview(user_id: Optional[uuid.UUID] = None, admin: bool = False) -> dict:
    from backend.ai_service import gateway

    pquota = provider_quota()
    bud = budget(user_id)
    view = {"provider": gateway.provider_name() or None, "model": config.LLM_MODEL or gateway.default_model(gateway.provider_name()) or None,
            "provider_quota": pquota, "budget": bud, "checked_at": utcnow().isoformat()}
    if admin:
        view["tasks"] = tasks_today()
    else:
        if user_id is not None:
            view["usage"] = my_usage(user_id, bud=bud, pquota=pquota)
        # A learner sees their own budget and whether AI works now, not the system's totals.
        view["budget"] = {key: value for key, value in bud.items() if key != "total"}
        view["provider_quota"] = {key: pquota.get(key) for key in ("state", "resets_at", "remaining", "limit", "estimated")}
    return view
