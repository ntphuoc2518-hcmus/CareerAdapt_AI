"""6.6: the AI reads a JD the learner typed, pasted or uploaded, and writes a summary of it.

The rule-based parser (engine/jd_parser.py) still decides which skills the JD requires and with what weight: those
feed the gap and the roadmap and stay reproducible. The AI adds what rules read badly: a plain summary, the main
duties, must-have and nice-to-have requirements in the JD's own words, tools, conditions and points to watch.

Every requirement the AI lists must quote the JD: a quote that is not in the JD text is dropped. Skill codes must
be codes of the catalogue. Requirements the AI found but the rules did not map are shown as suggestions to check,
never added to the target by themselves.
"""
from __future__ import annotations

import time
from typing import Optional

from fastapi import HTTPException, status

from backend import ai_insights
from backend.ai_service.security import anonymize_submission
from backend.store import store

KIND = "JD_ANALYSIS"
MAX_TEXT = 12000
SYSTEM = (
    "Bạn là chuyên viên tuyển dụng ngành dữ liệu. Đọc mô tả công việc (JD) và tóm tắt cho người học. "
    "Mỗi yêu cầu phải kèm 'quote' là một đoạn chép nguyên văn từ JD (10-160 ký tự). "
    "skill_code chỉ được là một mã trong skill_catalog, hoặc chuỗi rỗng nếu không khớp mã nào. "
    "missed_by_rules: chỉ những kỹ năng trong skill_catalog mà JD yêu cầu nhưng không có trong rule_requirements."
)
_REQ = {"type": "object", "properties": {"text": {"type": "string"}, "skill_code": {"type": "string"}, "quote": {"type": "string"}}, "required": ["text", "skill_code", "quote"]}
SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "role": {"type": "string"},
        "seniority": {"type": "string"},
        "responsibilities": {"type": "array", "items": {"type": "string"}},
        "must_have": {"type": "array", "items": _REQ},
        "nice_to_have": {"type": "array", "items": _REQ},
        "tools": {"type": "array", "items": {"type": "string"}},
        "conditions": {"type": "array", "items": {"type": "string"}},
        "watch_outs": {"type": "array", "items": {"type": "string"}},
        "missed_by_rules": {"type": "array", "items": {"type": "object", "properties": {"skill_code": {"type": "string"}, "quote": {"type": "string"}}, "required": ["skill_code", "quote"]}},
    },
    "required": ["summary", "role", "seniority", "responsibilities", "must_have", "nice_to_have", "tools", "conditions", "watch_outs", "missed_by_rules"],
}


def _catalog() -> dict[str, str]:
    return {skill["skill_code"]: skill.get("skill_name", skill["skill_code"]) for skill in store.skills}


def _subject(jd_id: str, version: int) -> str:
    return f"{jd_id}@{version}"


def _scope(jd: dict) -> str:
    return jd["owner_user_id"] if jd["origin"] == "USER" and jd.get("owner_user_id") else "catalog"


def check(raw: dict, text: str, rule_codes: set[str]) -> dict:
    """Keep only what the JD backs up. Returns the clean analysis plus how many items were dropped."""
    catalog = _catalog()
    dropped = 0

    def requirements(items: list, limit: int) -> list[dict]:
        nonlocal dropped
        kept = []
        for item in items[:limit * 2]:
            quote = ai_insights.clip(item.get("quote"), 300)
            if not ai_insights.quote_found(quote, text, 8):
                dropped += 1
                continue
            code = item.get("skill_code") if item.get("skill_code") in catalog else None
            kept.append({"text": ai_insights.clip(item.get("text"), 220), "skill_code": code, "skill_name": catalog.get(code) if code else None, "quote": quote})
        return kept[:limit]

    tools = []
    for tool in raw.get("tools", [])[:20]:
        name = ai_insights.clip(tool, 40)
        if name and ai_insights.quote_found(name, text, 1):
            tools.append(name)
        elif name:
            dropped += 1
    missed = []
    for item in raw.get("missed_by_rules", [])[:6]:
        code, quote = item.get("skill_code"), ai_insights.clip(item.get("quote"), 300)
        if code in catalog and code not in rule_codes and ai_insights.quote_found(quote, text, 8) and code not in {entry["skill_code"] for entry in missed}:
            missed.append({"skill_code": code, "skill_name": catalog[code], "quote": quote})
        else:
            dropped += 1
    lines = lambda key, limit, size: [ai_insights.clip(line, size) for line in raw.get(key, [])[:limit] if str(line or "").strip()]
    return {
        "summary": ai_insights.clip(raw.get("summary"), 900), "role": ai_insights.clip(raw.get("role"), 120), "seniority": ai_insights.clip(raw.get("seniority"), 80),
        "responsibilities": lines("responsibilities", 6, 220), "must_have": requirements(raw.get("must_have", []), 8),
        "nice_to_have": requirements(raw.get("nice_to_have", []), 6), "tools": list(dict.fromkeys(tools))[:12],
        "conditions": lines("conditions", 5, 200), "watch_outs": lines("watch_outs", 4, 220), "missed_by_rules": missed, "dropped": dropped,
    }


def _inputs(jd: dict, version: dict, requirements: list[dict]) -> dict:
    return {
        "title": version.get("title") or jd.get("title"), "employer": jd.get("employer"),
        "jd_text": anonymize_submission((version.get("raw_text") or "")[:MAX_TEXT]),
        "rule_requirements": [{"skill_code": item.get("skill_code"), "label": item.get("label"), "type": item.get("requirement_type"), "excerpt": (item.get("source_excerpt") or "")[:200]}
                              for item in requirements if item.get("in_catalog")],
        "skill_catalog": [{"skill_code": code, "name": name} for code, name in _catalog().items()],
    }


def analysis(jd: dict, version: dict) -> Optional[dict]:
    """The stored analysis of this JD version, if the AI has written one."""
    return ai_insights.stored(_scope(jd), KIND, _subject(jd["jd_id"], version["jd_version"]), ai_insights.fingerprint([version["raw_text_hash"], ai_insights.PROMPT_VERSION]))


def analyze(jd: dict, version: dict, requirements: list[dict], user_id) -> dict:
    """Ask the AI once per JD version; later calls return the stored analysis."""
    found = analysis(jd, version)
    if found:
        return found
    if not (version.get("raw_text") or "").strip():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="JD này không có nội dung gốc để AI phân tích.")
    try:
        raw = ai_insights.ask(SYSTEM, _inputs(jd, version, requirements), SCHEMA, task="jd_analysis_summary", user_id=user_id, max_output_tokens=3000, deadline=time.monotonic() + 60)
    except ai_insights.Unavailable as error:
        if error.code == "AI_NOT_CONFIGURED":
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Dịch vụ AI chưa được cấu hình nên chưa phân tích được JD.") from None
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"AI chưa phân tích được JD ({error.code}). Hãy thử lại.") from None
    clean = check(raw, version.get("raw_text") or "", {item.get("skill_code") for item in requirements if item.get("in_catalog")})
    if not clean["summary"] or not (clean["must_have"] or clean["responsibilities"]):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="AI trả về bản phân tích không bám vào nội dung JD nên đã bị loại. Hãy thử lại.")
    return ai_insights.keep(_scope(jd), KIND, _subject(jd["jd_id"], version["jd_version"]), ai_insights.fingerprint([version["raw_text_hash"], ai_insights.PROMPT_VERSION]), clean)
