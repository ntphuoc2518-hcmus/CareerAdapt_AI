"""5.89: learners' feedback with an administrator inbox, and usage statistics computed from real rows only."""
from __future__ import annotations

import json
import uuid

from backend import accounts
from backend.clock import utcnow
from backend.store import store
from test_insights import add_result
from v4_helpers import ADMIN, STUDENT, STUDENT_ID, client

F = "/api/v1/feedback"


def setup_function():
    store.reset()


def send(message="Nút lưu ghi chú không phản hồi khi mất mạng", kind="BUG", page="#/plan/da/roadmap?tab=x", headers=STUDENT):
    return client.post(F, headers=headers, json={"kind": kind, "message": message, "page": page})


def test_a_learner_sends_feedback_and_sees_the_answer():
    created = send()
    assert created.status_code == 201
    item = created.json()["feedback"]
    assert item["status"] == "NEW" and item["page"] == "/plan/da/roadmap" and item["kind"] == "BUG"
    inbox = client.get("/api/v1/admin/feedback", headers=ADMIN).json()["items"]
    # The demo learner of the test client has no row in the accounts database, so there is no email to show.
    assert inbox[0]["feedback_id"] == item["feedback_id"] and "author_email" in inbox[0] and "author_name" in inbox[0]
    answered = client.patch(f"/api/v1/admin/feedback/{item['feedback_id']}", headers=ADMIN, json={"status": "DONE", "admin_note": "Đã sửa ở bản 5.89."})
    assert answered.status_code == 200
    mine = client.get("/api/v1/me/feedback", headers=STUDENT).json()["items"]
    assert mine[0]["status"] == "DONE" and mine[0]["admin_note"] == "Đã sửa ở bản 5.89."
    # The learner's own list never shows who handled it or other people's email.
    assert "author_email" not in mine[0] and "handled_by" not in json.dumps(mine)


def test_feedback_is_checked_and_rate_limited():
    assert send(message="ok").status_code == 422
    assert client.post(F, headers=STUDENT, json={"kind": "SPAM", "message": "Một góp ý đủ dài"}).status_code == 422
    assert client.post(F, json={"kind": "BUG", "message": "Không đăng nhập"}).status_code in (401, 403)
    # Only an in-app address is kept.
    assert send(page="https://evil.example/x").json()["feedback"]["page"] == ""
    assert send(page="javascript:alert(1)").json()["feedback"]["page"] == ""
    codes = [send(message=f"Góp ý số {index} về giao diện").status_code for index in range(5)]
    assert codes == [201, 201, 201, 429, 429]  # 2 of the 5 per hour were sent just above


def test_only_administrators_read_and_answer_feedback():
    item = send().json()["feedback"]
    assert client.get("/api/v1/admin/feedback", headers=STUDENT).status_code == 403
    assert client.patch(f"/api/v1/admin/feedback/{item['feedback_id']}", headers=STUDENT, json={"status": "DONE"}).status_code == 403
    assert client.patch("/api/v1/admin/feedback/missing", headers=ADMIN, json={"status": "DONE"}).status_code == 404
    assert client.patch(f"/api/v1/admin/feedback/{item['feedback_id']}", headers=ADMIN, json={"status": "WHATEVER"}).status_code == 422
    assert client.get("/api/v1/admin/feedback?status=NEW", headers=ADMIN).json()["items"][0]["feedback_id"] == item["feedback_id"]
    assert client.get("/api/v1/admin/feedback?status=DONE", headers=ADMIN).json()["items"] == []


def test_statistics_count_real_rows_and_name_nobody():
    assert client.get("/api/v1/admin/stats", headers=STUDENT).status_code == 403
    before = client.get("/api/v1/admin/stats", headers=ADMIN).json()
    assert before["funnel"][1]["count"] == 0 and before["learning_7d"] == {"learners": 0, "study_hours": 0.0, "checks_submitted": 0}
    assert len(before["daily"]) == 14 and all(set(day) == {"date", "new_accounts", "active_learners"} for day in before["daily"])
    send()
    # Statistics count learner accounts only; a real account is made for this.
    learner = accounts.create_account(f"stats-{uuid.uuid4().hex[:8]}@example.test", "Học Viên Thống Kê", "Strong-Pass-123")["id"]
    add_result(learner, [2, 2, 1], 70)  # a graded exam on a completed (archived) run
    now = utcnow().isoformat()
    store.db.execute("INSERT INTO study_sessions(session_id, user_id, activity_id, status, started_at, accumulated_seconds, updated_at) VALUES (?, ?, 'A1', 'ENDED', ?, 1800, ?)",
                     (str(uuid.uuid4()), learner, now, now))
    after = client.get("/api/v1/admin/stats", headers=ADMIN).json()
    funnel = {row["key"]: row["count"] for row in after["funnel"]}
    assert funnel["examined"] == before["funnel"][2]["count"] + 1 and funnel["finished"] == before["funnel"][3]["count"] + 1
    assert after["learning_7d"]["learners"] == 1 and after["learning_7d"]["study_hours"] == 0.5
    assert after["daily"][-1]["active_learners"] == 1 and after["accounts"]["new_7d"] == before["accounts"]["new_7d"] + 1
    assert after["feedback"]["NEW"] == 1
    text = json.dumps(after)
    assert learner not in text and "@" not in text
