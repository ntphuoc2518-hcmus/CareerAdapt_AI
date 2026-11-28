"""5.90: a learner may share a link to their verified skill levels; off by default, revocable, nothing private."""
from __future__ import annotations

import json
import uuid

from fastapi.testclient import TestClient

from backend import accounts
from backend.main import app
from backend.store import store
from v4_helpers import STUDENT, client

P = "/api/v1/me/public-profile"


def setup_function():
    store.reset()


def learner_with_levels():
    """A real account (the public page reads the name from it) with two verified skills and one self-reported."""
    email = f"share-{uuid.uuid4().hex[:8]}@example.test"
    account = accounts.create_account(email, "Nguyễn Văn Chia Sẻ", "Strong-Pass-123")
    token, csrf = accounts.create_session(account["id"])
    user_id = uuid.UUID(account["id"])
    profile = store.get_or_create_profile(user_id)
    profile["assessed_skills"] = {"SQL": {"level": 2, "assessed_at": "2026-11-20T10:00:00+00:00", "score": 81, "submission_id": "secret-sub"},
                                  "DATA_QUALITY": {"level": 1, "assessed_at": "2026-11-21T10:00:00+00:00", "score": 55}}
    profile["self_reported_skills"] = [{"skill_code": "PYTHON", "level": 3}]
    store.profiles[user_id] = profile
    store.persist_user_runtime(user_id)
    headers = {"Origin": "http://testserver", "X-CSRF-Token": csrf, "Cookie": f"careeradapt_session={token}; careeradapt_csrf={csrf}"}
    return account, headers


def test_sharing_is_off_until_the_learner_turns_it_on():
    assert client.get(P, headers=STUDENT).json() == {"active": False, "created_at": None, "show_full_name": False}


def test_the_shared_page_shows_verified_levels_only_and_no_private_data():
    account, headers = learner_with_levels()
    plain = TestClient(app)
    made = plain.post(P, headers=headers, json={"show_full_name": False}).json()
    assert made["active"] is True and made["path"].startswith("/ho-so/")
    token = made["path"].rsplit("/", 1)[1]
    public = TestClient(app).get(f"/api/v1/public/profile/{token}")
    assert public.status_code == 200
    data = public.json()
    assert data["name"] == "Sẻ"  # the given name only, by default
    levels = {item["skill_code"]: item["level"] for item in data["skills"]}
    assert levels["SQL"] == 2 and levels["DATA_QUALITY"] == 1 and levels["PYTHON"] is None and data["verified_count"] == 2
    text = json.dumps(data, ensure_ascii=False)
    for private in (account["email"], account["id"], "secret-sub", "81", "score", "Nguyễn Văn"):
        assert private not in text
    # The page itself is static, never indexed, and keeps the link out of referrers.
    page = TestClient(app).get(f"/ho-so/{token}")
    assert page.status_code == 200 and page.headers["x-robots-tag"] == "noindex, nofollow" and page.headers["referrer-policy"] == "no-referrer"


def test_full_name_only_when_chosen_and_a_new_link_replaces_the_old_one():
    account, headers = learner_with_levels()
    plain = TestClient(app)
    first = plain.post(P, headers=headers, json={"show_full_name": False}).json()["path"].rsplit("/", 1)[1]
    second = plain.post(P, headers=headers, json={"show_full_name": True}).json()["path"].rsplit("/", 1)[1]
    assert TestClient(app).get(f"/api/v1/public/profile/{first}").status_code == 404
    assert TestClient(app).get(f"/api/v1/public/profile/{second}").json()["name"] == "Nguyễn Văn Chia Sẻ"


def test_turning_sharing_off_stops_the_link_and_only_a_hash_is_stored():
    account, headers = learner_with_levels()
    plain = TestClient(app)
    token = plain.post(P, headers=headers, json={}).json()["path"].rsplit("/", 1)[1]
    stored = store.db.query("SELECT * FROM public_profiles WHERE user_id = ?", (account["id"],))
    assert stored and token not in json.dumps(stored)
    assert plain.delete(P, headers=headers).json()["active"] is False
    gone = TestClient(app).get(f"/api/v1/public/profile/{token}")
    assert gone.status_code == 404 and "email" not in gone.text


def test_unknown_or_malformed_links_reveal_nothing():
    viewer = TestClient(app)
    assert viewer.get("/api/v1/public/profile/" + "x" * 32).status_code == 404
    assert viewer.get("/api/v1/public/profile/" + "y" * 80).status_code == 404
    assert client.post(P, json={}).status_code in (401, 403)
