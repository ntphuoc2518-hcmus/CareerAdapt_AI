"""5.66: fixes from the user's own testing.

1. A skill the learner writes about is declared (level 0 "Chưa biết" when no level shows), never "Không khai báo".
2. "python" alone is general programming: level 1 needs a data context.
3. Every roadmap lesson carries its first approved resources, so the roadmap says where to learn it.
"""
import pytest

from backend.engine.skill_report import analyze_experience
from backend.store import store
from v4_helpers import STUDENT, STUDENT_ID, client

USER_TEXT = "- chỉ mới học vài câu lệnh sql cơ bản (chưa áp dụng được bài tập lớn)\n- python chỉ biết code cơ bản như cơ sở lập trình"


@pytest.fixture(autouse=True)
def fresh():
    store.reset()
    yield
    store.reset()


def levels(text):
    return {item["skill_code"]: (item["suggested_level"], item["detected"]) for item in analyze_experience(text, store.skills)["suggestions"]}


def test_python_mentioned_without_data_is_declared_at_level_zero():
    found = levels(USER_TEXT)
    assert found["PYTHON"] == (0, True)
    assert found["SQL"] == (1, True)
    assert found["DATA_VIZ"] == (0, False)  # not written about: still left undeclared


def test_python_with_a_data_context_is_level_one():
    assert levels("Dùng Python để phân tích dữ liệu bán hàng.")["PYTHON"] == (1, True)
    assert levels("Đọc file csv bằng pandas.")["PYTHON"] == (1, True)


def test_the_analysis_endpoint_returns_the_declared_level_zero():
    response = client.post("/api/v1/me/skill-report/analyze", headers=STUDENT, json={"experience_text": USER_TEXT})
    assert response.status_code == 200
    python = next(item for item in response.json()["suggestions"] if item["skill_code"] == "PYTHON")
    assert python["detected"] is True and python["suggested_level"] == 0
    assert any("python" in sentence.lower() for sentence in python["evidence"])


def test_roadmap_lessons_say_where_to_learn():
    profile = store.get_or_create_profile(STUDENT_ID)
    profile["assessed_skills"] = {code: {"level": level} for code, level in {"SQL": 0, "DATA_QUALITY": 2, "PYTHON": 1, "DATA_VIZ": 2, "WRITTEN_COMM": 2}.items()}
    assert client.post("/roadmaps", headers=STUDENT).status_code in (200, 201)
    journey = client.get("/me/journey", headers=STUDENT).json()
    lessons = [lesson for week in journey["weeks"] for topic in week["topics"] for lesson in topic["lessons"]]
    assert lessons
    for lesson in lessons:
        assert "resources" in lesson and "resources_total" in lesson
        assert len(lesson["resources"]) == min(2, lesson["resources_total"])
        for resource in lesson["resources"]:
            assert resource["url"].startswith("http") and resource["title"]
    assert any(lesson["resources"] for lesson in lessons)
    assert journey["next_lesson"]["resources"] == next(lesson for lesson in lessons if lesson["activity_id"] == journey["next_lesson"]["activity_id"])["resources"]
