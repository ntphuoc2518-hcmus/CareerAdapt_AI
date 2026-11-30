"""6.1: the leaderboard compares how learners study (on the roadmap page), and Tham khảo lương lists what companies
state in public job postings, each figure with its source.

Progress board: counted from each learner's own sessions and checks, in the chosen period; ties share a place; other
people stay anonymous unless they chose otherwise; the status follows the learner's own activity.
Salary: the reviewed file passes validation; every posting has an https link, a salary range and a checked date;
an administrator's save is validated; learners only read."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

from backend import progress_board, salary_companies
from backend.clock import utcnow
from backend.store import store
from v4_helpers import ADMIN
from v5_helpers import STUDENT, STUDENT_ID, client, complete_process

ROOT = Path(__file__).resolve().parents[1]
KEY = str(STUDENT_ID)


@pytest.fixture(autouse=True)
def clean():
    store.reset()
    yield
    store.reset()


def session(user_id: str, hours: float, days_ago: float, activity: str = "ACT_SQL_01"):
    started = utcnow() - timedelta(days=days_ago)
    store.db.execute("INSERT INTO study_sessions(session_id, user_id, activity_id, status, started_at, ended_at, accumulated_seconds, updated_at) VALUES (?, ?, ?, 'ENDED', ?, ?, ?, ?)",
                     (str(uuid.uuid4()), user_id, activity, started.isoformat(), (started + timedelta(hours=hours)).isoformat(), int(hours * 3600), started.isoformat()))


def check(user_id: str, days_ago: float, passed: bool, kind: str = "LESSON_CHECK", activity: str = "ACT_SQL_01"):
    at = (utcnow() - timedelta(days=days_ago)).isoformat()
    store.db.execute("INSERT INTO micro_assessments(micro_id, user_id, checkin_id, due_at, skill_code, activity_id, status, payload, created_at, submitted_at) VALUES (?, ?, ?, ?, 'SQL', ?, ?, ?, ?, ?)",
                     (str(uuid.uuid4()), user_id, str(uuid.uuid4()), at, activity, "PASSED" if passed else "FAILED", json.dumps({"kind": kind}), at, at))


def other_learner() -> str:
    user = str(uuid.uuid4())
    now = utcnow().isoformat()
    store.db.execute("INSERT INTO career_runs(run_id, user_id, career_code, status, step, payload, created_at, updated_at, completed_at, archived_at) VALUES (?, ?, 'DATA_ANALYST', 'COMPLETED', 'DONE', '{}', ?, ?, ?, NULL)",
                     (str(uuid.uuid4()), user, now, now, now))
    return user


def board(period="all", sort="hours"):
    response = client.get(f"/api/v1/me/journey/leaderboard?period={period}&sort={sort}", headers=STUDENT)
    assert response.status_code == 200, response.text
    return response.json()


def test_figures_come_from_each_learners_own_sessions_and_checks():
    complete_process(kind="wrong")
    session(KEY, 2.5, 1)
    session(KEY, 1.0, 40)  # outside the 30-day window
    check(KEY, 1, passed=True)
    check(KEY, 2, passed=False, kind="MINI_TEST", activity="ACT_DQ_01")
    me = board("all")["me"]
    assert me["study_hours"] == 3.5 and me["study_days"] == 2 and me["checks"] == 2 and me["lesson_checks"] == 1 and me["reviews"] == 1
    assert me["lessons_passed"] == 1 and me["lessons_total"] >= 1 and me["status"] == "ACTIVE"
    recent = board("30")["me"]
    assert recent["study_hours"] == 2.5 and recent["study_days"] == 1
    assert "level" not in json.dumps(board("all")).lower().replace("lessons", "")  # no skill level anywhere


def test_others_are_ranked_with_shared_places_and_stay_anonymous():
    complete_process(kind="wrong")
    session(KEY, 3, 1)
    a, b = other_learner(), other_learner()
    session(a, 5, 1)
    session(b, 3, 1)
    data = board("all", "hours")
    places = [(row["rank"], row["is_me"]) for row in data["board"]]
    assert places[0] == (1, False) and sorted(rank for rank, _ in places[1:]) == [2, 2]
    names = {row["name"] for row in data["board"] if not row["is_me"]}
    assert names == {"Học viên ẩn danh"} and all(row["avatar"] is None for row in data["board"] if not row["is_me"])
    assert data["enough"] is False and data["group"] is None  # fewer than five learners: no group figures


def test_sorting_by_checks_and_status_from_activity():
    complete_process(kind="wrong")
    quiet = other_learner()
    session(quiet, 10, 20)  # studied a lot, but long ago
    check(KEY, 1, passed=False)
    check(KEY, 1, passed=False)
    data = board("all", "checks")
    assert data["board"][0]["is_me"] and data["board"][0]["checks"] == 2
    statuses = {row["is_me"]: row["status"] for row in data["board"]}
    assert statuses[False] == "PAUSED"
    never = other_learner()
    assert next(item for item in progress_board.ranked(list(progress_board._figures([never], None, utcnow()).values()), "hours"))["status"] == "NOT_STARTED"


def test_bad_period_or_sort_is_refused():
    assert client.get("/api/v1/me/journey/leaderboard?period=year", headers=STUDENT).status_code == 422
    assert client.get("/api/v1/me/journey/leaderboard?sort=level", headers=STUDENT).status_code == 422


def test_the_reviewed_salary_file_is_valid_and_every_posting_has_a_source():
    data = salary_companies.validate(json.loads((ROOT / "data/salary_companies_v1.json").read_text(encoding="utf-8")))
    assert len(data["companies"]) >= 10
    for company in data["companies"]:
        for posting in company["postings"]:
            # 6.3: one side of the range may be missing ("Từ 25 triệu", "Tới 20 triệu"), never both.
            given = [value for value in (posting["salary_min"], posting["salary_max"]) if value is not None]
            assert posting["url"].startswith("https://") and posting["checked_at"] and given and all(value > 0 for value in given)
            assert len(given) == 1 or posting["salary_min"] <= posting["salary_max"]
    view = client.get("/api/v1/career-process/salary", headers=STUDENT).json()
    assert view["companies"]["company_count"] == len(data["companies"]) and view["market"]["source"]["url"].startswith("https://")
    first = view["companies"]["companies"][0]
    assert first["salary_max"] == max(company["salary_max"] for company in view["companies"]["companies"] if company["has_vnd"])
    assert {"source_label", "source_kind", "expired"} <= set(first["postings"][0])


def test_an_administrators_save_is_validated_and_learners_cannot_write():
    current = client.get("/api/v1/career-process/admin/salary-companies", headers=ADMIN).json()
    broken = json.loads(json.dumps(current))
    broken["companies"][0]["postings"][0]["salary_min"] = 999
    assert client.put("/api/v1/career-process/admin/salary-companies", headers=ADMIN, json=broken).status_code == 422
    unsourced = json.loads(json.dumps(current))
    unsourced["companies"][0]["postings"][0]["url"] = "http://not-secure.example"
    assert client.put("/api/v1/career-process/admin/salary-companies", headers=ADMIN, json=unsourced).status_code == 422
    smaller = {**current, "companies": current["companies"][:2]}
    assert client.put("/api/v1/career-process/admin/salary-companies", headers=ADMIN, json=smaller).status_code == 200
    assert client.get("/api/v1/career-process/salary", headers=STUDENT).json()["companies"]["company_count"] == 2
    assert client.put("/api/v1/career-process/admin/salary-companies", headers=STUDENT, json=current).status_code == 403


def test_the_old_rank_section_now_opens_the_salary_page():
    plan = (ROOT / "frontend/js/pages/plan.js").read_text(encoding="utf-8")
    assert '["salary", "Tham khảo lương", "growth"]' in plan and 'if (section === "rank") section = "salary";' in plan
    assert "renderRank" not in plan
    roadmap = (ROOT / "frontend/js/pages/roadmap.js").read_text(encoding="utf-8")
    assert 'mountProgressBoard(document.getElementById("pb-slot"))' in roadmap


def test_the_router_opens_every_plan_section():
    # 6.2.1: "#/plan/da/salary" opened Khai báo và JD because the router only knew the old section names.
    import re

    plan = (ROOT / "frontend/js/pages/plan.js").read_text(encoding="utf-8")
    main = (ROOT / "frontend/js/main.js").read_text(encoding="utf-8")
    sections = re.findall(r'\["([a-z]+)", "[^"]+", "[a-z]+"\]', plan[plan.index("const SECTIONS"):plan.index("\n", plan.index("const SECTIONS"))])
    route = re.search(r"\(overview\|[a-z|]+\)", main).group(0)
    assert "salary" in sections
    for section in sections:
        assert f"|{section}|" in f"|{route.strip('()')}|", section


def test_one_sided_and_usd_figures_are_kept_as_stated():
    """6.3: "Từ 25 triệu", "Tới 20 triệu" and "Tới 2,000 USD" are stored as the postings state them; USD is never converted."""
    view = salary_companies.view()
    by_id = {company["company_id"]: company for company in view["companies"]}
    assert by_id["an-viet-long"]["range_text"] == "Từ 25 triệu" and by_id["an-viet-long"]["salary_max"] == 25
    assert by_id["hpt"]["range_text"] == "Tới 20 triệu" and by_id["hpt"]["salary_min"] == 20
    usd = by_id["insight-data"]
    assert usd["has_vnd"] is False and usd["salary_min"] is None and usd["postings"][0]["unit"] == "USD/tháng"
    assert view["companies"][-1]["has_vnd"] is False  # USD-only companies are listed after the VND ones
    assert view["salary_max"] == max(company["salary_max"] for company in view["companies"] if company["has_vnd"])
    assert "Hồ Chí Minh" in by_id["finpros"]["cities"] and "Hà Nội" in by_id["finpros"]["cities"]
    assert sum(1 for company in view["companies"] if "Hồ Chí Minh" in company["cities"]) >= 8


def test_a_posting_without_any_salary_or_with_a_reversed_range_is_refused():
    base = json.loads((ROOT / "data/salary_companies_v1.json").read_text(encoding="utf-8"))
    for broken in ({"salary_min": None, "salary_max": None}, {"salary_min": 30, "salary_max": 20}, {"currency": "EUR"}):
        data = json.loads(json.dumps(base))
        data["companies"][0]["postings"][0].update(broken)
        with pytest.raises(Exception) as caught:
            salary_companies.validate(data)
        assert getattr(caught.value, "status_code", None) == 422, broken
