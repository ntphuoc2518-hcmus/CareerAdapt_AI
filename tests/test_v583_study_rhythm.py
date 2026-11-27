"""5.83: the study rhythm — weekday calendar, longest streak, weekly totals and summary figures, all from sessions."""
from datetime import date, timedelta

from test_learning_roadmap_2 import START, act, clock, fresh, sql_only, start, study  # noqa: F401  (fixtures)
from v5_helpers import STUDENT, client


def rhythm():
    return client.get("/me/journey", headers=STUDENT).json()["rhythm"]


def study_minutes(clock, minutes):
    session = start().json()["session"]
    study(session["session_id"], clock, minutes)
    act(session["session_id"], "end")


def test_calendar_runs_monday_to_sunday_with_today_and_future_marked(clock):
    sql_only()
    data = rhythm()
    cells = data["calendar"]
    assert len(cells) == 28
    assert date.fromisoformat(cells[0]["date"]).weekday() == 0 and date.fromisoformat(cells[-1]["date"]).weekday() == 6
    today = [cell for cell in cells if cell["today"]]
    assert len(today) == 1
    position = cells.index(today[0])
    assert all(not cell["future"] for cell in cells[:position + 1]) and all(cell["future"] for cell in cells[position + 1:])
    assert [week["current"] for week in data["weeks"]] == [False, False, False, True]
    assert data["weekly_budget_hours"] is not None


def test_longest_streak_survives_a_break_and_weeks_add_up(clock):
    sql_only()
    for _ in range(3):  # three days in a row
        study_minutes(clock, 20)
        clock.advance(days=1)
    clock.advance(days=1)  # a day off breaks the current run
    study_minutes(clock, 50)  # today
    data = rhythm()
    assert data["streak_days"] == 1 and data["longest_streak"] == 3 and data["studied_today"] is True
    assert data["active_days"] == 4 and data["total_seconds"] == (3 * 20 + 50) * 60
    assert data["average_active_seconds"] == round((3 * 20 + 50) * 60 / 4)
    assert data["best_day"]["seconds"] == 50 * 60
    assert sum(week["seconds"] for week in data["weeks"]) == data["total_seconds"]


def test_a_day_not_yet_studied_keeps_the_streak_until_it_is_over(clock):
    sql_only()
    study_minutes(clock, 10)
    clock.advance(days=1)
    data = rhythm()
    assert data["studied_today"] is False and data["streak_days"] == 1
    clock.advance(days=1)
    assert rhythm()["streak_days"] == 0 and rhythm()["longest_streak"] == 1


def test_no_sessions_means_zeros_not_guesses(clock):
    sql_only()
    data = rhythm()
    assert data["streak_days"] == 0 and data["longest_streak"] == 0 and data["total_seconds"] == 0
    assert data["average_active_seconds"] == 0 and data["best_day"] is None
    assert all(cell["seconds"] == 0 for cell in data["calendar"])
