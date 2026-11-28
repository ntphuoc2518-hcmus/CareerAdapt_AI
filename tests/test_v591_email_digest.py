"""5.91: the opt-in morning email of open reminders — off by default, once a day, only with something to do."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from backend import accounts, config, learning_cycle_service as cycle, mailer
from backend.store import store
from v4_helpers import STUDENT, client


@pytest.fixture
def outbox(monkeypatch):
    sent = []

    def fake(email, name, titles, base, language="vi"):
        sent.append({"email": email, "titles": titles, "base": base})
        return True

    monkeypatch.setattr(mailer, "send_reminder_digest", fake)
    monkeypatch.setattr(config, "PUBLIC_URL", "https://careeradapt.example.vn")
    return sent


def setup_function():
    store.reset()


def learner(digest=True, verified=True, reminders=("Ôn tập SQL đến hạn",), timezone_name="Asia/Ho_Chi_Minh"):
    account = accounts.create_account(f"digest-{uuid.uuid4().hex[:8]}@example.test", "Học Viên Nhắc", "Strong-Pass-123", verified=verified)
    user_id = uuid.UUID(account["id"])
    cycle.save_preferences(user_id, {**cycle.get_preferences(user_id), "email_digest": digest, "timezone": timezone_name})
    for index, title in enumerate(reminders):
        store.db.execute("INSERT INTO reminder_jobs(reminder_id, user_id, kind, ref_id, dedupe_key, scheduled_at, status, title, body, payload, updated_at) "
                         "VALUES (?, ?, 'MINI_TEST', NULL, ?, '2026-11-27T00:00:00+00:00', 'ACTIVE', ?, '', '{}', '2026-11-27T00:00:00+00:00')",
                         (str(uuid.uuid4()), account["id"], f"k-{uuid.uuid4().hex}", title))
    return account


# 02:00 UTC = 09:00 in Ho Chi Minh City (after the 08:00 reminder hour); 23:00 UTC the day before = 06:00 local.
MORNING = datetime(2026, 11, 28, 2, 0, tzinfo=timezone.utc)
EARLY = datetime(2026, 11, 27, 23, 0, tzinfo=timezone.utc)


def test_the_digest_is_off_by_default_and_can_be_turned_on():
    assert client.get("/api/v1/me/reminder-preferences", headers=STUDENT).json()["email_digest"] is False
    assert client.put("/api/v1/me/reminder-preferences", headers=STUDENT, json={"email_digest": True}).json()["email_digest"] is True
    assert client.put("/api/v1/me/reminder-preferences", headers=STUDENT, json={"email_digest": "yes please"}).status_code == 422


def test_one_email_a_day_after_the_local_reminder_hour(outbox):
    account = learner(reminders=("Ôn tập SQL đến hạn", "Mini-test Python"))
    assert cycle.send_email_digests(EARLY) == 0 and outbox == []
    assert cycle.send_email_digests(MORNING) == 1
    assert outbox[0]["email"] == account["email"] and outbox[0]["titles"] == ["Ôn tập SQL đến hạn", "Mini-test Python"]
    assert outbox[0]["base"] == "https://careeradapt.example.vn"
    # Later the same day: nothing more.
    assert cycle.send_email_digests(MORNING.replace(hour=10)) == 0 and len(outbox) == 1
    log = store.db.query("SELECT local_date, items, status FROM reminder_emails WHERE user_id = ?", (account["id"],))
    assert log == [{"local_date": "2026-11-28", "items": 2, "status": "SENT"}]


def test_no_email_without_opting_in_without_reminders_or_without_a_confirmed_address(outbox, monkeypatch):
    learner(digest=False)
    learner(reminders=())
    monkeypatch.setattr(config, "REQUIRE_EMAIL_VERIFICATION", True)
    learner(verified=False)
    assert cycle.send_email_digests(MORNING) == 0 and outbox == []


def test_a_failed_send_is_logged_and_not_retried_the_same_day(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", "https://careeradapt.example.vn")
    calls = []
    monkeypatch.setattr(mailer, "send_reminder_digest", lambda *args, **kwargs: calls.append(1) or False)
    account = learner()
    assert cycle.send_email_digests(MORNING) == 0
    assert cycle.send_email_digests(MORNING.replace(hour=5)) == 0 and len(calls) == 1
    assert store.db.one("SELECT status FROM reminder_emails WHERE user_id = ?", (account["id"],))["status"] == "FAILED"


def test_in_production_without_a_public_address_nothing_is_sent(outbox, monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", "")
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    learner()
    assert cycle.send_email_digests(MORNING) == 0 and outbox == []


def test_the_email_lists_the_items_links_to_the_plan_and_explains_how_to_stop(monkeypatch):
    captured = {}
    monkeypatch.setattr(mailer, "_send", lambda email, subject, body, kind: captured.update(subject=subject, body=body) or True)
    assert mailer.send_reminder_digest("a@example.test", "An", ["Ôn tập SQL"], "https://careeradapt.example.vn") is True
    assert captured["subject"] == "CareerAdapt AI: 1 việc cần làm hôm nay"
    assert "- Ôn tập SQL" in captured["body"] and "https://careeradapt.example.vn/app#/plan/da/progress" in captured["body"]
    assert "Tắt bất cứ lúc nào" in captured["body"]
