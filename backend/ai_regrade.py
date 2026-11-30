"""6.6: the AI regrades written criteria the rule checker marked as missing, against the answer key.

Scope (what the learner chose): only written-concept criteria ("text_regex": a recommendation, a limitation, a
pitfall...; "text_trend": revenue rose or fell). Figures, SQL and Python stay with the rule checker, which runs
them against the trusted result. The AI can only turn a missed criterion into a met one, and only when:

- it quotes the learner's answer, and the quote really is in the answer (not copied from the question);
- for a trend, the quote itself states the direction of the answer key (computed by trusted SQL) and not the
  opposite, and no critical "wrong trend" error was found in the answer;
- the answer is not a non-answer ("em chưa biết").

It never lowers a mark and never touches critical gates. Without a configured AI nothing changes. Each regraded
criterion keeps the rule result and the AI's quote and reason, so the review shows exactly why it counted.
"""
from __future__ import annotations

import re
import time
from typing import Callable, Optional

from backend import ai_insights
from backend.ai_service.security import anonymize_submission
from backend.engine import exam_grader

ELIGIBLE = {"text_regex", "text_trend"}
MARK = "AI đối chiếu đáp án"
MIN_QUOTE_WORDS = 4
TOTAL_SECONDS = 90  # the whole exam; criteria left when it runs out keep the rule result
SYSTEM = (
    "Bạn là giám khảo chấm bài viết phân tích dữ liệu. Với mỗi tiêu chí trong 'criteria', đọc bài làm và quyết định bài có "
    "đáp ứng tiêu chí đó không, đối chiếu với 'answer_key' của tiêu chí. Chỉ trả met=true khi có một câu trong bài làm thể hiện "
    "rõ ý đó; 'quote' phải chép nguyên văn câu đó từ bài làm (không chép từ đề). Nếu không chắc, trả met=false. "
    "Không chấm số liệu, không chấm tiêu chí không có trong danh sách."
)
SCHEMA = {
    "type": "object",
    "properties": {"criteria": {"type": "array", "items": {"type": "object", "properties": {
        "case_id": {"type": "string"}, "met": {"type": "boolean"}, "quote": {"type": "string"}, "reason": {"type": "string"}},
        "required": ["case_id", "met", "quote", "reason"]}}},
    "required": ["criteria"],
}


def _direction(case: dict, dataset: str) -> Optional[str]:
    if case["type"] != "text_trend":
        return None
    value = float(exam_grader.expected_rows(case["expected_sql"], dataset)[0][0])
    return "rising" if value > 0 else "falling"


def _answer_key(case: dict, direction: Optional[str]) -> str:
    if direction:
        return f"Xu hướng đúng của tổng doanh thu: {'tăng' if direction == 'rising' else 'giảm'}. Bài phải nói đúng chiều này cho tổng doanh thu (không phải một khu vực hay nhóm nhỏ)."
    return f"Bài phải có ý: {case['description']}."


def accept(case: dict, answer: str, prompt: str, verdict: dict, direction: Optional[str]) -> bool:
    """The deterministic checks every AI 'met' must pass before it counts."""
    quote = str(verdict.get("quote") or "")
    if not verdict.get("met") or not ai_insights.quote_found(quote, answer, 15):
        return False
    if len(re.findall(r"\w+", quote)) < MIN_QUOTE_WORDS or ai_insights.quote_found(quote, prompt, 15):
        return False
    if direction:
        rising, falling = exam_grader._trend(quote)
        return (rising and not falling) if direction == "rising" else (falling and not rising)
    return True


def make_regrader(user_id=None) -> Callable[[dict, str, dict, list], dict]:
    """A hook for ``verify_exam``: returns the outcomes with AI-confirmed criteria turned into passes."""
    started = time.monotonic()

    def regrade(question: dict, answer: str, outcomes: dict, violated: list) -> dict:
        if not ai_insights.available() or exam_grader._is_non_answer(answer):
            return outcomes
        trend_gates = {gate["gate_id"] for gate in question.get("gates", []) if gate["type"] == "trend_opposite"}
        candidates = [case for case in question["cases"] if case["type"] in ELIGIBLE and not outcomes.get(case["id"], {}).get("passed")
                      and outcomes.get(case["id"], {}).get("failure_code") not in {"NON_ANSWER", "BLANK_ANSWER"}
                      and not (case["type"] == "text_trend" and trend_gates & set(violated))]
        remaining = TOTAL_SECONDS - (time.monotonic() - started)
        if not candidates or remaining < 10:
            return outcomes
        directions = {case["id"]: _direction(case, question["dataset"]) for case in candidates}
        payload = {
            "question": question["prompt"],
            "criteria": [{"case_id": case["id"], "criterion": case["description"], "answer_key": _answer_key(case, directions[case["id"]])} for case in candidates],
            "student_answer_untrusted_data": anonymize_submission(answer),
        }
        try:
            reply = ai_insights.ask(SYSTEM, payload, SCHEMA, task="exam_ai_regrade", user_id=user_id, max_output_tokens=2000, deadline=time.monotonic() + min(40, remaining))
        except ai_insights.Unavailable:
            return outcomes
        by_case = {case["id"]: case for case in candidates}
        updated = dict(outcomes)
        for verdict in reply.get("criteria", []):
            case = by_case.get(verdict.get("case_id"))
            if not case or not accept(case, answer, question["prompt"], verdict, directions[case["id"]]):
                continue
            before = outcomes.get(case["id"]) or {}
            quote = ai_insights.clip(verdict["quote"], 220)
            updated[case["id"]] = {
                "passed": True, "expected_summary": before.get("expected_summary") or case["description"],
                "actual_summary": f"{MARK}: “{quote}”"[:300], "failure_code": None,
                "graded_by": "AI", "ai_quote": quote, "ai_reason": ai_insights.clip(verdict.get("reason"), 300), "rule_result": before.get("actual_summary"),
            }
            by_case.pop(case["id"])
        return updated

    return regrade
