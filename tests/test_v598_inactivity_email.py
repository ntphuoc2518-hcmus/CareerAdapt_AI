"""5.98: the opt-in email sent when a learner has not studied for the number of days they chose.

Off by default; the last study moment is read from the learner's own rows; one email per break in study, after the
local reminder hour, only to a confirmed address while lessons are left; a failed send is logged and not retried."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from backend import accounts, config, learning_cycle_service as cycle, mailer
from backend.database import USER_TABLES
from backend.store import store
from v5_helpers import STUDENT, STUDENT_ID, client, complete_process

KEY = str(STUDENT_ID)
LOCAL = ZoneInfo("Asia/Ho_Chi_Minh")


@pytest.fixture(autouse=True)
def clean():
    store.reset()
    yield
    store.reset()


class Outbox(list):
    profile: dict


@pytest.fixture
def outbox(monkeypatch):
    sent = Outbox()

    def fake(email, name, days, next_title, base, language="vi"):
        sent.append({"email": email, "days": days, "next": next_title, "base": base})
        return True

    monkeypatch.setattr(mailer, "send_inactivity_reminder", fake)
    monkeypatch.setattr(config, "PUBLIC_URL", "https://careeradapt.example.vn")
    monkeypatch.setattr(config, "REQUIRE_EMAIL_VERIFICATION", True)
    # The demo learner of the test helpers has no row in the accounts database; stand one in.
    profile = {"id": KEY, "email": "hoc.vien@example.test", "full_name": "Học Viên", "preferred_language": "vi", "email_verified_at": 1}
    monkeypatch.setattr(accounts, "get_account_profile", lambda user_id: dict(profile) if user_id == KEY else None)
    monkeypatch.setattr(accounts, "account_for_external_sign_in", lambda email: {"disabled": 0})
    sent.profile = profile
    return sent


@pytest.fixture
def plan():
    complete_process(kind="wrong")
    return cycle.last_learning_at(KEY)


def turn_on(days=7):
    response = client.put("/api/v1/me/reminder-preferences", headers=STUDENT, json={"inactivity_email": True, "inactivity_days": days})
    assert response.status_code == 200, response.text


def morning_after(moment: datetime, days: int) -> datetime:
    """The first moment at least `days` after `moment` that is past the 08:00 local reminder hour."""
    at = moment + timedelta(days=days, minutes=1)
    local = at.astimezone(LOCAL)
    if local.hour < cycle.REMINDER_LOCAL_HOUR:
        at += timedelta(hours=cycle.REMINDER_LOCAL_HOUR - local.hour)
    return at


def test_off_by_default_and_the_number_of_days_is_checked(plan):
    preferences = client.get("/api/v1/me/reminder-preferences", headers=STUDENT).json()
    assert preferences["inactivity_email"] is False and preferences["inactivity_days"] == 7
    assert preferences["inactivity_day_choices"] == [3, 5, 7, 14]
    assert client.put("/api/v1/me/reminder-preferences", headers=STUDENT, json={"inactivity_days": 4}).status_code == 422
    assert client.put("/api/v1/me/reminder-preferences", headers=STUDENT, json={"inactivity_email": "maybe"}).status_code == 422
    turn_on(3)
    saved = client.get("/api/v1/me/reminders", headers=STUDENT).json()
    assert saved["preferences"]["inactivity_email"] is True and saved["preferences"]["inactivity_days"] == 3
    # The settings card shows the last study moment the server read.
    assert datetime.fromisoformat(saved["last_learning_at"]) == plan


def test_one_email_per_break_after_the_chosen_days(plan, outbox):
    turn_on(7)
    assert cycle.send_inactivity_emails(plan + timedelta(days=6, hours=23)) == 0 and outbox == []
    first = morning_after(plan, 7)
    assert cycle.send_inactivity_emails(first) == 1
    assert outbox[0]["email"] == "hoc.vien@example.test" and outbox[0]["days"] >= 7 and outbox[0]["next"]
    assert outbox[0]["base"] == "https://careeradapt.example.vn"
    # Still away a week later: no second email for the same break.
    assert cycle.send_inactivity_emails(first + timedelta(days=7)) == 0 and len(outbox) == 1
    log = store.db.query("SELECT since, status FROM inactivity_emails WHERE user_id = ?", (KEY,))
    assert log == [{"since": plan.isoformat(), "status": "SENT"}]
    # Studying again starts a new break, which gets its own email once it is long enough.
    studied = first + timedelta(days=8)
    store.db.execute("INSERT INTO history_events(event_id, user_id, event, time, version, detail) VALUES (?, ?, 'STUDY_STARTED', ?, 'test', 'Bắt đầu học')",
                     (str(uuid.uuid4()), KEY, studied.isoformat()))
    assert cycle.last_learning_at(KEY) == studied
    assert cycle.send_inactivity_emails(studied + timedelta(days=3)) == 0
    assert cycle.send_inactivity_emails(morning_after(studied, 7)) == 1 and len(outbox) == 2


def test_not_before_the_local_reminder_hour(plan, outbox):
    turn_on(3)
    day = (plan + timedelta(days=4)).astimezone(LOCAL).replace(hour=6, minute=0)
    assert cycle.send_inactivity_emails(day.astimezone(timezone.utc)) == 0
    assert cycle.send_inactivity_emails(day.replace(hour=9).astimezone(timezone.utc)) == 1


def test_no_email_when_off_unconfirmed_or_without_a_plan(plan, outbox, monkeypatch):
    later = morning_after(plan, 30)
    assert cycle.send_inactivity_emails(later) == 0  # not turned on
    turn_on(3)
    outbox.profile["email_verified_at"] = None
    assert cycle.send_inactivity_emails(later) == 0
    outbox.profile["email_verified_at"] = 1
    monkeypatch.setattr("backend.learning_journey.journey", lambda user_id: None)
    assert cycle.send_inactivity_emails(later) == 0
    monkeypatch.setattr("backend.learning_journey.journey", lambda user_id: {"lessons_total": 4, "lessons_done": 4, "next_lesson": None})
    assert cycle.send_inactivity_emails(later) == 0  # every lesson done
    assert outbox == [] and store.db.query("SELECT 1 FROM inactivity_emails") == []


def test_a_failed_send_is_logged_and_not_retried(plan, outbox, monkeypatch):
    calls = []
    monkeypatch.setattr(mailer, "send_inactivity_reminder", lambda *args, **kwargs: calls.append(1) or False)
    turn_on(3)
    at = morning_after(plan, 3)
    assert cycle.send_inactivity_emails(at) == 0
    assert cycle.send_inactivity_emails(at + timedelta(hours=2)) == 0 and len(calls) == 1
    assert store.db.one("SELECT status FROM inactivity_emails WHERE user_id = ?", (KEY,))["status"] == "FAILED"


def test_a_running_study_timer_counts_as_studying(plan):
    beat = plan + timedelta(days=2)
    store.db.execute("INSERT INTO study_sessions(session_id, user_id, activity_id, status, started_at, last_heartbeat_at, updated_at) VALUES (?, ?, 'ACT_X', 'RUNNING', ?, ?, ?)",
                     (str(uuid.uuid4()), KEY, plan.isoformat(), beat.isoformat(), beat.isoformat()))
    assert cycle.last_learning_at(KEY) == beat
    # Another learner's rows never count.
    store.db.execute("INSERT INTO history_events(event_id, user_id, event, time, version, detail) VALUES (?, ?, 'STUDY_STARTED', ?, 'test', '')",
                     (str(uuid.uuid4()), str(uuid.uuid4()), (beat + timedelta(days=1)).isoformat()))
    assert cycle.last_learning_at(KEY) == beat


def test_the_email_names_the_days_the_next_lesson_and_how_to_turn_it_off(monkeypatch):
    captured = {}
    monkeypatch.setattr(mailer, "_send", lambda email, subject, body, label: captured.update(email=email, subject=subject, body=body) or True)
    assert mailer.send_inactivity_reminder("a@example.test", "An", 7, "Truy vấn SQL cơ bản", "https://careeradapt.example.vn", "vi")
    assert "7 ngày" in captured["subject"] and "Truy vấn SQL cơ bản" in captured["body"]
    assert "https://careeradapt.example.vn/app#/plan/da/roadmap" in captured["body"] and "https://careeradapt.example.vn/app#/plan/da/progress" in captured["body"]
    mailer.send_inactivity_reminder("a@example.test", "An", 5, None, "https://x.example", "en")
    assert "5 days" in captured["subject"] and "Next lesson" not in captured["body"]


def test_the_log_is_erased_and_exported_with_the_learner(plan):
    assert ("inactivity_emails", "user_id") in USER_TABLES
    store.db.execute("INSERT INTO inactivity_emails(email_id, user_id, since, idle_days, status, created_at) VALUES (?, ?, ?, 7, 'SENT', ?)",
                     (str(uuid.uuid4()), KEY, plan.isoformat(), plan.isoformat()))
    from backend.api.profiles import _more_exported

    assert _more_exported(KEY)["inactivity_emails"][0]["idle_days"] == 7
    store.db.purge_user(KEY)
    assert store.db.query("SELECT 1 FROM inactivity_emails WHERE user_id = ?", (KEY,)) == []
