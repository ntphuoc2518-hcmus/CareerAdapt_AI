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
# 6.3: VND figures are in million VND per month; a USD figure is kept in USD per month as the posting states it.
CURRENCIES = {"VND": ("triệu", "triệu đồng/tháng", 1000), "USD": ("USD", "USD/tháng", 100000)}


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def stated(low: Any, high: Any, currency: str) -> str:
    """The range in words, as a posting would say it: "15 - 25 triệu", "Từ 25 triệu", "Tới 2000 USD"."""
    unit = CURRENCIES[currency][0]
    if low is not None and high is not None:
        return f"{low:g} - {high:g} {unit}" if low != high else f"{low:g} {unit}"
    return f"Từ {low:g} {unit}" if low is not None else f"Tới {high:g} {unit}"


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
            currency = posting.get("currency") or "VND"
            if currency not in CURRENCIES:
                fail(f"{name}: đơn vị tiền không hợp lệ: {currency}.")
            given = [value for value in (low, high) if value is not None]
            # 6.3: one side may be missing ("Từ 25 triệu", "Tới 20 triệu"), never both.
            if not given or not all(_number(value) and 0 < value <= CURRENCIES[currency][2] for value in given) or (len(given) == 2 and low > high):
                fail(f"{name}: khoảng lương phải có ít nhất một mức là số dương, tối thiểu ≤ tối đa (triệu đồng/tháng hoặc USD/tháng).")
            if not str(posting.get("title", "")).strip():
                fail(f"{name}: mỗi vị trí cần tên.")
            if posting.get("source_id") not in sources:
                fail(f"{name}: vị trí '{posting.get('title')}' trỏ tới nguồn không có.")
            if not re.fullmatch(r"https://\S+", str(posting.get("url", ""))) or not _date(posting.get("checked_at")):
                fail(f"{name}: vị trí '{posting.get('title')}' cần liên kết tin gốc https và ngày kiểm tra.")
            clean.append({"title": str(posting["title"]).strip()[:200], "salary_min": low, "salary_max": high, "currency": currency,
                          "salary_text": str(posting.get("salary_text") or stated(low, high, currency))[:60], "city": str(posting.get("city", "")).strip()[:60],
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
        postings = [{**posting, "currency": posting.get("currency") or "VND", "unit": CURRENCIES[posting.get("currency") or "VND"][1],
                     "expired": bool(posting.get("deadline") and posting["deadline"] < today),
                     "source_label": sources[posting["source_id"]]["label"], "source_kind": SOURCE_KINDS[sources[posting["source_id"]]["kind"]]} for posting in company["postings"]]
        # A posting may name several cities ("Hồ Chí Minh, Hà Nội"); each one counts for the city filter.
        cities = sorted({city.strip() for posting in postings for city in posting["city"].split(",") if city.strip()})
        # Ranges and bars use the VND figures only; a one-sided figure counts at the side it states.
        vnd = [posting for posting in postings if posting["currency"] == "VND"]
        lows = [posting["salary_min"] if posting["salary_min"] is not None else posting["salary_max"] for posting in vnd]
        highs = [posting["salary_max"] if posting["salary_max"] is not None else posting["salary_min"] for posting in vnd]
        low, high = (min(lows), max(highs)) if vnd else (None, None)
        if len(postings) == 1:
            range_text = postings[0]["salary_text"]
        elif vnd:
            range_text = stated(low, high, "VND")
        else:
            range_text = " · ".join(posting["salary_text"] for posting in postings)
        companies.append({"company_id": company["company_id"], "name": company["name"], "cities": cities, "postings": postings,
                          "salary_min": low, "salary_max": high, "range_text": range_text, "has_vnd": bool(vnd)})
    companies.sort(key=lambda item: (not item["has_vnd"], -(item["salary_max"] or 0), item["name"]))
    return {"unit": data["unit"], "scope_note": data["scope_note"], "sources": data["sources"], "companies": companies,
            "cities": sorted({city for company in companies for city in company["cities"]}),
            "company_count": len(companies),
            "posting_count": sum(len(company["postings"]) for company in companies),
            "salary_min": min((company["salary_min"] for company in companies if company["has_vnd"]), default=None),
            "salary_max": max((company["salary_max"] for company in companies if company["has_vnd"]), default=None),
            "checked_at": max((posting["checked_at"] for company in companies for posting in company["postings"]), default=None)}
