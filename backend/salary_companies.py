"""Salary reference by company (6.1): what companies state in public job postings for data roles.

The reviewed file data/salary_companies_v1.json holds postings that were opened and checked one by one (salary, city,
experience and deadline read from the posting page itself). An administrator can replace the list; every save is
validated: each posting needs a public https source link, a salary range with min <= max, and a checked date.
Learners see the figures with their source and date, never a figure without one. Nothing here is estimated.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException

from backend.clock import utcnow
from backend.database import dumps
from backend.store import store

FILE = Path(__file__).resolve().parents[1] / "data" / "salary_companies_v1.json"
KEY = "salary_companies"
MAX_COMPANIES = 200
MAX_POSTINGS = 30
SOURCE_KINDS = {"JOB_POSTING": "Tin tuyển dụng", "SALARY_REPORT": "Báo cáo lương", "SALARY_SURVEY": "Khảo sát lương"}


def _date(value: Any) -> Optional[str]:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        return None


def validate(data: Any) -> dict:
    """The list as stored. Raises 422 with the first problem."""
    def fail(message: str):
        raise HTTPException(status_code=422, detail=message)

    if not isinstance(data, dict) or not isinstance(data.get("companies"), list) or not isinstance(data.get("sources"), list):
        fail("Cần có danh sách sources và companies.")
    sources = {}
    for source in data["sources"]:
        if not isinstance(source, dict) or not str(source.get("source_id", "")).strip():
            fail("Mỗi nguồn cần source_id.")
        if source.get("kind") not in SOURCE_KINDS:
            fail(f"Loại nguồn không hợp lệ: {source.get('kind')}.")
        if not re.fullmatch(r"https://\S+", str(source.get("url", ""))) or not _date(source.get("checked_at")):
            fail(f"Nguồn {source['source_id']} cần liên kết https và ngày kiểm tra (YYYY-MM-DD).")
        sources[source["source_id"]] = {key: str(source.get(key, ""))[:400] for key in ("source_id", "kind", "label", "url", "checked_at", "note")}
    if len(data["companies"]) > MAX_COMPANIES:
        fail(f"Tối đa {MAX_COMPANIES} công ty.")
    companies, seen = [], set()
    for company in data["companies"]:
        cid = str((company or {}).get("company_id", "")).strip()
        name = str((company or {}).get("name", "")).strip()
        if not re.fullmatch(r"[a-z0-9-]{2,60}", cid) or cid in seen:
            fail(f"Mã công ty không hợp lệ hoặc bị trùng: {cid or '(trống)'}.")
        if not name:
            fail(f"Công ty {cid} cần tên.")
        seen.add(cid)
        postings = company.get("postings") or []
        if not postings or len(postings) > MAX_POSTINGS:
            fail(f"Công ty {name} cần từ 1 đến {MAX_POSTINGS} vị trí.")
        clean = []
        for posting in postings:
            low, high = posting.get("salary_min"), posting.get("salary_max")
            if not all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in (low, high)) or not 0 < low <= high <= 1000:
                fail(f"{name}: khoảng lương phải là số, 0 < tối thiểu ≤ tối đa (đơn vị triệu đồng/tháng).")
            if not str(posting.get("title", "")).strip():
                fail(f"{name}: mỗi vị trí cần tên.")
            if posting.get("source_id") not in sources:
                fail(f"{name}: vị trí '{posting.get('title')}' trỏ tới nguồn không có.")
            if not re.fullmatch(r"https://\S+", str(posting.get("url", ""))) or not _date(posting.get("checked_at")):
                fail(f"{name}: vị trí '{posting.get('title')}' cần liên kết tin gốc https và ngày kiểm tra.")
            clean.append({"title": str(posting["title"]).strip()[:200], "salary_min": low, "salary_max": high,
                          "salary_text": str(posting.get("salary_text") or f"{low:g} - {high:g} triệu")[:60], "city": str(posting.get("city", "")).strip()[:60],
                          "experience": str(posting.get("experience", "")).strip()[:60], "deadline": _date(posting.get("deadline")),
                          "url": posting["url"], "source_id": posting["source_id"], "checked_at": _date(posting["checked_at"])})
        companies.append({"company_id": cid, "name": name[:200], "postings": clean})
    return {"version": str(data.get("version") or "SALARY-COMPANIES-ADMIN")[:60], "unit": "triệu đồng/tháng",
            "scope_note": str(data.get("scope_note") or "")[:1000], "sources": list(sources.values()), "companies": companies}


def load() -> dict:
    """The administrator's version if one was saved, otherwise the reviewed file."""
    row = store.db.one("SELECT payload FROM content_state WHERE key = ?", (KEY,))
    return json.loads(row["payload"]) if row else validate(json.loads(FILE.read_text(encoding="utf-8")))


def save(data: Any) -> dict:
    clean = validate(data)
    store.db.execute("INSERT INTO content_state(key, payload, updated_at) VALUES (?, ?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at", (KEY, dumps(clean), utcnow().isoformat()))
    return clean


def view() -> dict:
    """What a learner sees: each company with its range across postings, plus the sources. Only stated figures."""
    data = load()
    sources = {source["source_id"]: source for source in data["sources"]}
    today = utcnow().date().isoformat()
    companies = []
    for company in data["companies"]:
        postings = [{**posting, "expired": bool(posting.get("deadline") and posting["deadline"] < today),
                     "source_label": sources[posting["source_id"]]["label"], "source_kind": SOURCE_KINDS[sources[posting["source_id"]]["kind"]]} for posting in company["postings"]]
        cities = sorted({posting["city"] for posting in postings if posting["city"]})
        companies.append({"company_id": company["company_id"], "name": company["name"], "cities": cities, "postings": postings,
                          "salary_min": min(posting["salary_min"] for posting in postings), "salary_max": max(posting["salary_max"] for posting in postings)})
    companies.sort(key=lambda item: (-item["salary_max"], item["name"]))
    all_postings = [posting for company in companies for posting in company["postings"]]
    return {"unit": data["unit"], "scope_note": data["scope_note"], "sources": data["sources"], "companies": companies,
            "cities": sorted({city for company in companies for city in company["cities"]}),
            "posting_count": len(all_postings), "company_count": len(companies),
            "salary_min": min((posting["salary_min"] for posting in all_postings), default=None),
            "salary_max": max((posting["salary_max"] for posting in all_postings), default=None),
            "checked_at": max((posting["checked_at"] for posting in all_postings), default=None)}
