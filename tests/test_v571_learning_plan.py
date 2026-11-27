"""5.71: today's plan, the 28-day study rhythm, lesson notes and resource marks. None of it is evidence."""
from test_learning_roadmap_2 import LESSON, act, clock, fresh, sql_only, start, study  # noqa: F401  (fixtures)
from backend.store import store
from v5_helpers import STUDENT, STUDENT_2, STUDENT_ID, client


def journey():
    return client.get("/me/journey", headers=STUDENT).json()


def lesson(headers=STUDENT):
    return client.get(f"/me/journey/lessons/{LESSON}", headers=headers).json()


def test_today_splits_the_hours_left_this_week_over_the_days_left(clock):
    sql_only()
    data = journey()
    budget_minutes = data["weekly_hours_budget"] * 60
    assert data["today"]["studied_seconds"] == 0
    assert data["today"]["week_left_minutes"] == budget_minutes
    assert data["today"]["suggested_minutes"] == -(-budget_minutes // 7)
    assert data["today"]["next_lesson"]["activity_id"] == LESSON
    session = start().json()["session"]
    study(session["session_id"], clock, 40)
    act(session["session_id"], "end")
    today = journey()["today"]
    assert today["studied_seconds"] == 40 * 60
    assert today["week_left_minutes"] == budget_minutes - 40
    # Today's own minutes are part of today's share, so the advice for today does not drop after studying.
    assert today["suggested_minutes"] == -(-budget_minutes // 7)


def test_rhythm_counts_days_and_the_streak_of_consecutive_days(clock):
    sql_only()
    rhythm = journey()["rhythm"]
    assert len(rhythm["days"]) == 28 and rhythm["active_days"] == 0 and rhythm["streak_days"] == 0
    for _ in range(3):
        session = start().json()["session"]
        study(session["session_id"], clock, 5)
        act(session["session_id"], "end")
        clock.advance(days=1)
    rhythm = journey()["rhythm"]
    # Three days studied and today not yet: the streak still holds until today is over.
    assert rhythm["active_days"] == 3 and rhythm["streak_days"] == 3 and rhythm["today_seconds"] == 0
    assert [day["seconds"] for day in rhythm["days"][-4:]] == [300, 300, 300, 0]
    clock.advance(days=1)
    assert journey()["rhythm"]["streak_days"] == 0


def test_notes_are_private_saved_and_limited():
    sql_only()
    assert lesson()["note"] is None
    saved = client.put(f"/me/journey/lessons/{LESSON}/note", json={"body": "  HAVING lọc sau GROUP BY.  "}, headers=STUDENT)
    assert saved.status_code == 200 and saved.json()["body"] == "HAVING lọc sau GROUP BY."
    assert lesson()["note"]["body"] == "HAVING lọc sau GROUP BY."
    assert client.put(f"/me/journey/lessons/{LESSON}/note", json={"body": "Sửa lại."}, headers=STUDENT).status_code == 200
    assert store.db.one("SELECT COUNT(*) AS n FROM lesson_notes WHERE user_id = ?", (str(STUDENT_ID),))["n"] == 1
    assert client.put(f"/me/journey/lessons/{LESSON}/note", json={"body": "a" * 5001}, headers=STUDENT).status_code == 422
    assert client.put("/me/journey/lessons/ACT_NOT_PLANNED/note", json={"body": "x"}, headers=STUDENT).status_code == 404
    # Another learner without this lesson in a roadmap cannot write to it.
    assert client.put(f"/me/journey/lessons/{LESSON}/note", json={"body": "x"}, headers=STUDENT_2).status_code == 404
    assert client.put(f"/me/journey/lessons/{LESSON}/note", json={"body": "   "}, headers=STUDENT).json()["updated_at"] is None
    assert lesson()["note"] is None


def test_resource_marks_only_for_the_lessons_own_resources():
    sql_only()
    resources = [item["resource_id"] for item in lesson()["resources"]]
    assert resources and lesson()["resource_marks"] == []
    url = f"/me/journey/lessons/{LESSON}/resources/{resources[0]}"
    assert client.post(url, json={"done": True}, headers=STUDENT).json()["resource_marks"] == [resources[0]]
    assert client.post(url, json={"done": True}, headers=STUDENT).json()["resource_marks"] == [resources[0]]  # idempotent
    assert client.post(f"/me/journey/lessons/{LESSON}/resources/NOT_A_RESOURCE", json={"done": True}, headers=STUDENT).status_code == 404
    assert client.post(url, json={"done": False}, headers=STUDENT).json()["resource_marks"] == []
    # A mark changes no skill level and no lesson state.
    assert lesson()["state"]["learning_state"] == "NOT_STARTED"


def test_new_tables_are_part_of_the_roadmap_schema_and_reset():
    from backend import database

    assert database.ROADMAP_SCHEMA_VERSION == 2
    assert {"lesson_notes", "resource_marks"} <= set(database.ROADMAP_ARCHIVABLE_TABLES)
    assert {"lesson_notes", "resource_marks"} <= {table for table, _ in database.USER_TABLES}
    assert store.db.get_meta("roadmap_schema_version") == "2"
