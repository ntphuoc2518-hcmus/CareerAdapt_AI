"""6.7: the AI drafts exam questions for administrators; nothing reaches a learner without a person's approval.

An administrator picks a skill, a difficulty and an optional focus. The AI writes a whole question in the format
of the exam bank: the task, the grading cases with their trusted SQL, critical errors, and a reference answer for
each of the four datasets. The draft then goes through the same pipeline as a question written by an expert
(backend/contributions.py):

1. the automatic check: structure, every trusted SQL runs on all four datasets, the reference answer scores
   100/100 on each, obviously wrong answers stay under 40 points, no duplicate of an existing question;
2. when the check fails, its errors (with the expected values) go back to the AI to fix, at most twice;
3. a passing draft is sent to the review queue, marked as written by the AI; a failing one stays a draft the
   administrator can edit or discard;
4. an administrator reads it, confirms the reviewer checklist (with one more point for AI drafts: they solved it
   themselves) and approves; only then is it published to ``exam_bank_items``, from where both the entry exam of
   the Career Adapt process and the final assessment draw their questions.

Expected answers are computed by the trusted SQL on each dataset, never typed by the AI as numbers, so the AI
cannot set a wrong key without the reference-answer check catching it. The AI also offers an advisory review of
any submitted question (``review``): it lists problems a person should look at and never decides.
"""
from __future__ import annotations

import json
import time
from typing import Any

from fastapi import HTTPException, status

from backend import ai_insights, contributions
from backend.engine.exam_grader import BANK, TIER_LABELS
from backend.engine.sql_sandbox import load_dataset
from backend.store import store

AI_EVENT = "AI_GENERATED"
MAX_REPAIRS = 2
GENERATE_SYSTEM = (
    "Bạn là chuyên gia ra đề kiểm tra năng lực Data Analyst. Viết MỘT câu hỏi mới cho kỹ năng và độ khó đã cho, cùng định dạng với "
    "'examples'. Câu hỏi làm trên bảng orders_raw (xem 'datasets': bốn bộ A-D cùng cột, khác số liệu). Quy tắc: "
    "(1) tổng points của cases bằng 100, id chỉ gồm chữ thường, số, gạch dưới; chỉ dùng loại case trong 'case_types' của answer_type; "
    "mỗi loại cần các trường ở 'case_fields'. (2) expected_sql là SQLite chạy trên bảng orders_raw, trả về đáp án đúng; không ghi số đáp án vào đề. "
    "(3) patterns của text_regex so với bài làm đã bỏ dấu tiếng Việt, chữ thường (đ thành d), không dùng lượng từ lồng nhau. "
    "(4) reference_answers: bài sql/python dùng khóa '*' (một đáp án chạy đúng trên cả bốn bộ); bài text dùng khóa A, B, C, D, mỗi bài viết "
    "đúng số liệu của bộ đó. (5) Đề phải rõ ràng, một cách hiểu, đúng độ khó, không lộ đáp án, khác các chủ đề trong 'existing_topics'. "
    "(6) Bài làm sai hiển nhiên (SELECT 1, in cả bảng, chỉ liệt kê từ khóa) phải dưới 40 điểm. "
    "Trả về payload_json là chuỗi JSON của câu hỏi với các khóa: topic, prompt, answer_type, workspace, minutes, max_chars, placeholder, cases, gates, reference_answers."
)
REPAIR_NOTE = "Bản trước chưa qua kiểm tra tự động. Sửa đúng các lỗi trong 'check_errors' (xem giá trị mong đợi trong 'check_results') và trả lại toàn bộ câu hỏi."
GENERATE_SCHEMA = {"type": "object", "properties": {"payload_json": {"type": "string"}, "rationale": {"type": "string"}}, "required": ["payload_json", "rationale"]}
REVIEW_SYSTEM = (
    "Bạn là người duyệt đề kiểm tra Data Analyst. Đọc câu hỏi, tiêu chí chấm, lỗi trọng yếu, đáp án mẫu và kết quả kiểm tra tự động. "
    "Liệt kê những vấn đề người duyệt cần xem: đề mơ hồ hoặc nhiều cách hiểu, tiêu chí chấm không khớp yêu cầu của đề, đáp án mẫu sai chuyên môn, "
    "độ khó lệch mức đã chọn, đề lộ đáp án, mẫu chữ dễ đạt bằng cách nhồi từ khóa. Mỗi vấn đề: severity (HIGH, MEDIUM, LOW), where (phần nào), text. "
    "Nếu không thấy vấn đề, trả danh sách rỗng. Bạn chỉ gợi ý; quyết định thuộc về người duyệt."
)
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {"summary": {"type": "string"}, "issues": {"type": "array", "items": {"type": "object", "properties": {
        "severity": {"type": "string"}, "where": {"type": "string"}, "text": {"type": "string"}}, "required": ["severity", "where", "text"]}}},
    "required": ["summary", "issues"],
}


def _datasets() -> dict:
    view = {}
    for variant, name in BANK["datasets"].items():
        columns, rows = load_dataset(name)
        view[variant] = {"columns": columns, "rows": [[row.get(column, "") for column in columns] for row in rows]}
    return view


def _examples(skill_code: str, level: int) -> list[dict]:
    keys = ("topic", "prompt", "answer_type", "workspace", "minutes", "max_chars", "placeholder", "cases", "gates")
    items = sorted((item for item in BANK["items"] if item["skill_code"] == skill_code), key=lambda item: abs(item["tier"] - level))
    return [{"tier": item["tier"], **{key: item.get(key) for key in keys}} for item in items[:2]]


def _topics(skill_code: str) -> list[str]:
    seed = [item["topic"] for item in BANK["items"] if item["skill_code"] == skill_code]
    rows = store.db.query("SELECT payload FROM question_contributions WHERE skill_code = ? AND bank = 'EXAM' AND status != 'REJECTED'", (skill_code,))
    return list(dict.fromkeys([*seed, *(json.loads(row["payload"]).get("topic", "") for row in rows)]))


def _context(skill_code: str, level: int, focus: str) -> dict:
    skill = store.get_skill(skill_code) or {}
    answer_types = sorted({item["answer_type"] for item in BANK["items"] if item["skill_code"] == skill_code})
    return {
        "skill": {"code": skill_code, "name": skill.get("skill_name"), "level": level, "difficulty": TIER_LABELS[level]},
        "focus_from_admin": focus, "allowed_answer_types": answer_types,
        "case_types": {kind: sorted(types) for kind, types in contributions.TYPES_BY_ANSWER.items()},
        "case_fields": contributions.CASE_FIELDS, "workspaces": {kind: sorted(values) for kind, values in contributions.WORKSPACES_BY_ANSWER.items()},
        "gate_types": contributions.GATE_FIELDS, "examples": _examples(skill_code, level), "existing_topics": _topics(skill_code), "datasets": _datasets(),
    }


def _parse(reply: dict) -> dict:
    try:
        payload = json.loads(reply.get("payload_json") or "")
    except json.JSONDecodeError:
        raise ai_insights.Unavailable("AI_INVALID_JSON", "AI trả về câu hỏi không phải JSON hợp lệ.") from None
    if not isinstance(payload, dict):
        raise ai_insights.Unavailable("AI_INVALID_SCHEMA", "AI trả về câu hỏi sai cấu trúc.")
    return payload


def _check_results(report: dict) -> dict:
    return {variant: [case for case in data.get("cases", []) if not case["passed"]] for variant, data in (report.get("datasets") or {}).items()}


def generate(admin, skill_code: str, level: int, focus: str = "") -> dict:
    """Draft one exam question with the AI, check it, let the AI fix what the check found, and queue it for review."""
    if skill_code not in {item["skill_code"] for item in BANK["items"]}:
        raise HTTPException(status_code=422, detail="Kỹ năng này chưa có trong đề thi Career Adapt.")
    if level not in (1, 2, 3):
        raise HTTPException(status_code=422, detail="Độ khó phải là 1, 2 hoặc 3.")
    if not ai_insights.available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Dịch vụ AI chưa được cấu hình nên chưa tạo được đề.")
    focus = (focus or "").strip()[:300]
    context = _context(skill_code, level, focus)
    started = time.monotonic()
    attempts: list[dict] = []
    payload, report, rationale = None, None, ""
    for round_number in range(MAX_REPAIRS + 1):
        request = context if payload is None else {**context, "previous_question": payload, "check_errors": report["errors"][:8], "check_results": _check_results(report)}
        system = GENERATE_SYSTEM if payload is None else f"{GENERATE_SYSTEM}\n\n{REPAIR_NOTE}"
        try:
            reply = ai_insights.ask(system, request, GENERATE_SCHEMA, task="exam_question_draft", user_id=admin.user_id, max_output_tokens=8000, deadline=time.monotonic() + 90, localize=False)
            candidate = contributions._clean_payload("EXAM", _parse(reply))
        except ai_insights.Unavailable as error:
            if payload is None:
                code = 503 if error.code == "AI_NOT_CONFIGURED" else 502
                raise HTTPException(status_code=code, detail=f"AI chưa soạn được đề ({error.code}). Hãy thử lại.") from None
            attempts.append({"round": round_number + 1, "error": error.code})
            break
        except HTTPException as error:
            attempts.append({"round": round_number + 1, "error": str(error.detail)[:200]})
            if payload is None:
                raise HTTPException(status_code=502, detail=f"AI trả về câu hỏi chưa đúng định dạng: {error.detail}") from None
            break
        payload, rationale = candidate, ai_insights.clip(reply.get("rationale"), 600)
        report = contributions.validate("EXAM", skill_code, level, payload)
        attempts.append({"round": round_number + 1, "ok": report["ok"], "errors": len(report["errors"])})
        if report["ok"] or time.monotonic() - started > 240:
            break
    return _store_draft(admin, skill_code, level, payload, report, focus, rationale, attempts)


def _store_draft(admin, skill_code: str, level: int, payload: dict, report: dict, focus: str, rationale: str, attempts: list[dict]) -> dict:
    import uuid

    contribution_id = str(uuid.uuid4())
    now = contributions._now()
    model = ai_insights.model_name()
    note = json.dumps({"model": model, "focus": focus, "rationale": rationale, "attempts": attempts}, ensure_ascii=False)[:1900]
    ok = bool(report and report["ok"])
    with store.db.transaction():
        store.db.execute(
            """INSERT INTO question_contributions(contribution_id, bank, author_id, author_name, skill_code, level, status, payload, validation, fingerprint,
                   revision, created_at, updated_at, submitted_at) VALUES (?, 'EXAM', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (contribution_id, str(admin.user_id), f"Trợ lý AI (theo yêu cầu của {admin.full_name or admin.email})", skill_code, level,
             "SUBMITTED" if ok else "DRAFT", contributions.dumps(payload), contributions.dumps(report) if report else None,
             contributions.fingerprint("EXAM", payload), 1 if ok else 0, now, now, now if ok else None),
        )
        contributions._event(contribution_id, admin.user_id, AI_EVENT, note)
        if ok:
            contributions._event(contribution_id, admin.user_id, "SUBMITTED", "Bản nháp do AI soạn đã qua kiểm tra tự động.")
    return {**contributions.view(contributions._row(contribution_id), for_reviewer=True), "ai_attempts": attempts, "ai_rationale": rationale}


def is_ai_draft(contribution_id: str) -> bool:
    return store.db.one("SELECT 1 AS yes FROM contribution_events WHERE contribution_id = ? AND action = ?", (contribution_id, AI_EVENT)) is not None


def review(admin, contribution_id: str) -> dict:
    """The AI's advisory reading of a question waiting for review. Stored until the question changes."""
    row = contributions._row(contribution_id)
    if row["bank"] != "EXAM":
        raise HTTPException(status_code=422, detail="AI soát đề hiện dùng cho câu đề thi.")
    payload = json.loads(row["payload"])
    given: dict[str, Any] = {
        "skill": row["skill_code"], "level": row["level"], "difficulty": TIER_LABELS[row["level"]], "question": payload,
        "automatic_check": {key: (json.loads(row["validation"]) if row["validation"] else {}).get(key) for key in ("ok", "errors", "warnings", "weak")},
        "dataset_A": _datasets()["A"],
    }
    print_ = ai_insights.fingerprint([row["fingerprint"], row["validation"], ai_insights.PROMPT_VERSION])
    found = ai_insights.stored("review", "QUESTION_REVIEW", contribution_id, print_)
    if found:
        return found
    if not ai_insights.available():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Dịch vụ AI chưa được cấu hình.")
    try:
        reply = ai_insights.ask(REVIEW_SYSTEM, given, REVIEW_SCHEMA, task="exam_question_review", user_id=admin.user_id, max_output_tokens=3000, deadline=time.monotonic() + 60)
    except ai_insights.Unavailable as error:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"AI chưa soát được đề ({error.code}). Hãy thử lại.") from None
    issues = [{"severity": item.get("severity") if item.get("severity") in ("HIGH", "MEDIUM", "LOW") else "MEDIUM",
               "where": ai_insights.clip(item.get("where"), 80), "text": ai_insights.clip(item.get("text"), 400)}
              for item in reply.get("issues", [])[:8] if str(item.get("text") or "").strip()]
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    issues.sort(key=lambda item: order[item["severity"]])
    return ai_insights.keep("review", "QUESTION_REVIEW", contribution_id, print_, {"summary": ai_insights.clip(reply.get("summary"), 500), "issues": issues})
