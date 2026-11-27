"""5.70: "Tuần này" on the roadmap overview counts real study sessions of the week that holds today."""
from datetime import timedelta

from test_learning_roadmap_2 import LESSON, act, clock, fresh, sql_only, start, study  # noqa: F401  (fixtures)
from v5_helpers import STUDENT, client


def week_now():
    return client.get("/me/journey", headers=STUDENT).json()["this_week"]


def test_this_week_is_the_week_holding_today_and_counts_its_sessions(clock):
    sql_only()
    week = week_now()
    assert week["week_number"] == 1 and week["study_seconds"] == 0 and not week["is_past"]
    assert week["days_left"] == 7 and week["budget_hours"] is not None
    assert [lesson["activity_id"] for lesson in week["lessons"]] == [LESSON]
    session = start().json()["session"]
    study(session["session_id"], clock, 30)
    act(session["session_id"], "end")
    assert week_now()["study_seconds"] == 30 * 60
    clock.advance(days=3)
    assert week_now()["days_left"] == 4


def test_after_the_last_week_the_last_week_stays_and_new_time_counts_elsewhere(clock):
    sql_only()
    session = start().json()["session"]
    study(session["session_id"], clock, 10)
    act(session["session_id"], "end")
    journey = client.get("/me/journey", headers=STUDENT).json()
    clock.advance(days=7 * journey["total_weeks"] + 2)
    week = week_now()
    assert week["is_past"] is True and week["days_left"] == 0
    assert week["week_number"] == journey["weeks"][-1]["week_number"]
    # The old session was in week 1: a past-due last week (unless it is week 1) does not claim it.
    if week["week_number"] != 1:
        assert week["study_seconds"] == 0


def test_no_week_before_the_roadmap_starts(clock):
    sql_only()
    clock.advance(days=-3)
    assert week_now() is None
