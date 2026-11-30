"""6.0: lesson content written by the AI, approved by an administrator.

A draft is never shown to learners; every suggested course link goes through the link checker and a clearly broken
link is never shown; a draft that still keeps a broken link cannot be approved; the AI only receives the lesson's
catalogue fields; only administrators can draft, edit, approve, reject or retire."""
from __future__ import annotations

import pytest

from backend import lesson_content
from backend.ai_service import gateway
from backend.engine import link_checker
from backend.store import store
from v4_helpers import ADMIN
from v5_helpers import STUDENT, STUDENT_ID, client, complete_process

GOOD = "https://www.example-courses.test/sql-joins"
DEAD = "https://www.example-courses.test/does-not-exist"
BLOCKED = "https://www.example-courses.test/blocks-bots"


def ai_answer(**changes):
    answer = {
        "summary": "Bài này dạy cách nối bảng bằng JOIN để ghép dữ liệu từ nhiều nguồn.",
        "sections": [
            {"heading": "INNER JOIN", "body": "- Chỉ giữ dòng khớp ở cả hai bảng.\n- Dùng khi cần dữ liệu đầy đủ hai phía.", "example_language": "sql",
             "example_code": "SELECT o.id, c.name\nFROM orders o\nJOIN customers c ON c.id = o.customer_id;", "example_note": "Mỗi đơn hàng kèm tên khách."},
            {"heading": "LEFT JOIN", "body": "Giữ mọi dòng của bảng bên trái, thiếu dữ liệu bên phải thì để NULL."},
        ],
        "key_points": ["JOIN cần điều kiện khớp rõ ràng.", "LEFT JOIN giữ toàn bộ bảng trái."],
        "common_mistakes": ["Quên điều kiện ON làm nhân bản dòng."],
        "courses": [
            {"title": "SQL Joins", "provider": "Example", "url": GOOD, "why": "Luyện JOIN.", "level": "BEGINNER", "language": "en", "cost": "FREE"},
            {"title": "Trang không tồn tại", "provider": "Example", "url": DEAD, "why": "-", "level": "BEGINNER", "language": "en", "cost": "UNKNOWN"},
            {"title": "Trang chặn bot", "provider": "Example", "url": BLOCKED, "why": "Học thêm.", "level": "INTERMEDIATE", "language": "vi", "cost": "PAID"},
        ],
    }
    answer.update(changes)
    return answer


@pytest.fixture(autouse=True)
def clean():
    store.reset()
    yield
    store.reset()


@pytest.fixture
def ai(monkeypatch):
    seen = {"inputs": [], "checked": []}

    def fake_structured(system, payload, schema, **kwargs):
        seen["inputs"].append(payload)
        return seen.get("answer") or ai_answer()

    def fake_check(url):
        seen["checked"].append(url)
        if url == DEAD:
            return {"link_status": "BROKEN", "http_status": 404, "detail": "Trang không còn tồn tại."}
        if url == BLOCKED:
            return {"link_status": "UNKNOWN", "http_status": 403, "detail": "Trang từ chối kiểm tra tự động."}
        return {"link_status": "OK", "http_status": 200, "detail": "URL phản hồi."}

    monkeypatch.setattr(gateway, "is_available", lambda: True)
    monkeypatch.setattr(gateway, "structured", fake_structured)
    monkeypatch.setattr(link_checker, "check_url", fake_check)
    return seen


def a_lesson() -> str:
    complete_process(kind="wrong")
    return next(iter(store.roadmaps[STUDENT_ID]["activity_plan"]))


def learner_view(activity_id):
    response = client.get(f"/api/v1/me/journey/lessons/{activity_id}", headers=STUDENT)
    assert response.status_code == 200, response.text
    return response.json()["lesson_content"]


def generate(activity_id):
    response = client.post(f"/api/v1/admin/activities/{activity_id}/lesson-content/generate", headers=ADMIN)
    assert response.status_code == 201, response.text
    return response.json()


def test_a_draft_checks_every_link_and_stays_hidden_until_approved(ai):
    lesson = a_lesson()
    draft = generate(lesson)
    assert draft["status"] == "DRAFT" and draft["source"] == "AI" and draft["prompt_version"] == lesson_content.PROMPT_VERSION
    statuses = {course["url"]: course["link_status"] for course in draft["content"]["courses"]}
    assert statuses == {GOOD: "OK", DEAD: "BROKEN", BLOCKED: "UNKNOWN"}
    assert set(ai["checked"]) == {GOOD, DEAD, BLOCKED}
    assert learner_view(lesson) is None  # a draft is never shown


def test_the_ai_only_receives_the_lessons_catalogue_fields(ai):
    lesson = a_lesson()
    generate(lesson)
    # 6.6: building the roadmap may call the AI too (roadmap_ai); this test is about the lesson-content call.
    sent = next(payload for payload in ai["inputs"] if isinstance(payload, dict) and "lesson_title" in payload)
    assert set(sent) == {"lesson_title", "skill", "target_level", "estimated_hours", "learning_objectives", "learning_outcome", "existing_resources"}
    assert str(STUDENT_ID) not in str(sent)


def test_links_already_in_the_lessons_resources_are_not_suggested_again(ai):
    lesson = a_lesson()
    known = lesson_content.lesson_input(store.get_activity(lesson))["existing_resources"]
    assert known, "the seed lesson has approved resources"
    ai["answer"] = ai_answer(courses=[{"title": "Đã có", "provider": "X", "url": known[0]["url"], "why": "-", "level": "BEGINNER", "language": "en", "cost": "FREE"}])
    assert generate(lesson)["content"]["courses"] == []


def test_a_broken_link_blocks_approval_until_dropped_and_learners_never_see_it(ai):
    lesson = a_lesson()
    draft = generate(lesson)
    content_id = draft["content_id"]
    refused = client.post(f"/api/v1/admin/lesson-content/{content_id}/decision", headers=ADMIN, json={"decision": "APPROVE"})
    assert refused.status_code == 422 and "Trang không tồn tại" in refused.json()["error"]["message"]
    edited = {**draft["content"], "courses": [course for course in draft["content"]["courses"] if course["url"] != DEAD]}
    checks_before = len(ai["checked"])
    saved = client.put(f"/api/v1/admin/lesson-content/{content_id}", headers=ADMIN, json={"content": edited})
    assert saved.status_code == 200 and len(ai["checked"]) == checks_before  # unchanged links keep their result
    approved = client.post(f"/api/v1/admin/lesson-content/{content_id}/decision", headers=ADMIN, json={"decision": "APPROVE"})
    assert approved.status_code == 200 and approved.json()["status"] == "APPROVED"
    shown = learner_view(lesson)
    assert shown["summary"].startswith("Bài này dạy") and len(shown["sections"]) == 2 and shown["approved_at"]
    assert {course["url"] for course in shown["courses"]} == {GOOD, BLOCKED}
    assert all("link_status" not in course for course in shown["courses"])


def test_an_edit_is_validated_and_a_changed_link_is_checked_again(ai):
    lesson = a_lesson()
    draft = generate(lesson)
    content_id = draft["content_id"]
    bad = {**draft["content"], "courses": [{**draft["content"]["courses"][0], "url": "javascript:alert(1)"}]}
    assert client.put(f"/api/v1/admin/lesson-content/{content_id}", headers=ADMIN, json={"content": bad}).status_code == 422
    empty = {**draft["content"], "sections": [{"heading": " ", "body": " "}]}
    assert client.put(f"/api/v1/admin/lesson-content/{content_id}", headers=ADMIN, json={"content": empty}).status_code == 422
    moved = {**draft["content"], "courses": [{**draft["content"]["courses"][0], "url": "https://www.example-courses.test/new-page"}]}
    saved = client.put(f"/api/v1/admin/lesson-content/{content_id}", headers=ADMIN, json={"content": moved}).json()
    assert ai["checked"][-1] == "https://www.example-courses.test/new-page" and saved["content"]["courses"][0]["link_status"] == "OK"


def test_a_new_approval_replaces_the_old_and_retire_hides_it(ai):
    lesson = a_lesson()
    ai["answer"] = ai_answer(courses=[])
    first = generate(lesson)["content_id"]
    client.post(f"/api/v1/admin/lesson-content/{first}/decision", headers=ADMIN, json={"decision": "APPROVE"})
    ai["answer"] = ai_answer(courses=[], summary="Bản thứ hai của bài học.")
    second = generate(lesson)["content_id"]
    client.post(f"/api/v1/admin/lesson-content/{second}/decision", headers=ADMIN, json={"decision": "APPROVE"})
    assert learner_view(lesson)["summary"] == "Bản thứ hai của bài học."
    assert store.db.one("SELECT status FROM lesson_contents WHERE content_id = ?", (first,))["status"] == "RETIRED"
    assert client.post(f"/api/v1/admin/lesson-content/{second}/retire", headers=ADMIN).status_code == 200
    assert learner_view(lesson) is None


def test_a_rejected_draft_is_never_shown_and_cannot_be_edited(ai):
    lesson = a_lesson()
    draft = generate(lesson)
    assert client.post(f"/api/v1/admin/lesson-content/{draft['content_id']}/decision", headers=ADMIN, json={"decision": "REJECT", "note": "Chưa đúng mức"}).json()["status"] == "REJECTED"
    assert client.put(f"/api/v1/admin/lesson-content/{draft['content_id']}", headers=ADMIN, json={"content": draft["content"]}).status_code == 409
    assert learner_view(lesson) is None


def test_bad_ai_output_or_no_ai_stores_nothing(ai, monkeypatch):
    lesson = a_lesson()
    ai["answer"] = ai_answer(sections=[])
    assert client.post(f"/api/v1/admin/activities/{lesson}/lesson-content/generate", headers=ADMIN).status_code == 502
    monkeypatch.setattr(gateway, "is_available", lambda: False)
    assert client.post(f"/api/v1/admin/activities/{lesson}/lesson-content/generate", headers=ADMIN).status_code == 503
    assert store.db.query("SELECT 1 FROM lesson_contents") == []


def test_only_administrators_can_use_the_content_routes(ai):
    lesson = a_lesson()
    for method, path in (("get", "/api/v1/admin/lesson-content"), ("get", f"/api/v1/admin/activities/{lesson}/lesson-content"),
                         ("post", f"/api/v1/admin/activities/{lesson}/lesson-content/generate"), ("post", "/api/v1/admin/lesson-content/x/decision"),
                         ("post", "/api/v1/admin/lesson-content/x/retire"), ("put", "/api/v1/admin/lesson-content/x")):
        response = getattr(client, method)(path, headers=STUDENT, **({"json": {}} if method in ("post", "put") else {}))
        assert response.status_code in (403, 422), (path, response.status_code)
        assert response.status_code == 403 or method != "get"
    assert store.db.query("SELECT 1 FROM lesson_contents") == []
