"""Unit tests for the interactive backend.create_admin CLI."""
from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
import pytest

from backend import accounts, create_admin
from backend.main import app

ORIGIN = {"Origin": "http://testserver"}
STRONG = "Admin-Pass-123!"


def _feed(monkeypatch, inputs: list[str], passwords: list[str]) -> None:
    it_in = iter(inputs)
    it_pw = iter(passwords)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(it_in))
    monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt="": next(it_pw))


def _headers(client: TestClient) -> dict[str, str]:
    client.get("/api/v1/auth/csrf")
    return {**ORIGIN, "X-CSRF-Token": client.cookies.get("careeradapt_csrf")}


def test_create_admin_with_explicit_custom_username_and_login(monkeypatch, capsys):
    # Use conftest's isolated test DB via standard accounts module
    tag = uuid.uuid4().hex[:6]
    email = f"owner_{tag}@example.test"
    custom_username = f"adm_{tag}"
    _feed(monkeypatch, [email, custom_username, "Admin Owner"], [STRONG, STRONG])

    create_admin.main()
    out = capsys.readouterr().out
    assert f"Username : {custom_username}" in out
    assert f"Email    : {email}" in out

    client = TestClient(app)
    res = client.post(
        "/api/v1/auth/login",
        headers=_headers(client),
        json={"username": custom_username, "password": STRONG},
    )
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "admin"
    assert res.json()["user"]["username"] == custom_username


def test_create_admin_accepts_default_username_on_enter(monkeypatch, capsys):
    tag = uuid.uuid4().hex[:6]
    email = f"lead{tag}@example.test"
    expected = f"lead{tag}"
    _feed(monkeypatch, [email, "", "Team Lead"], [STRONG, STRONG])

    create_admin.main()
    out = capsys.readouterr().out
    assert f"Username : {expected}" in out
    assert f"Sign in at /login using Username '{expected}'" in out

    found = accounts.authenticate_by_username(expected, STRONG)
    assert found is not None
    assert found["role"] == "admin"


def test_create_admin_rejects_duplicate_and_invalid_username(monkeypatch):
    tag = uuid.uuid4().hex[:6]
    email1 = f"dup1_{tag}@example.test"
    taken = f"taken_{tag}"
    _feed(monkeypatch, [email1, taken, "Admin One"], [STRONG, STRONG])
    create_admin.main()

    # Duplicate username must fail cleanly
    email2 = f"dup2_{tag}@example.test"
    _feed(monkeypatch, [email2, taken, "Admin Two"], [STRONG, STRONG])
    with pytest.raises(SystemExit, match="already taken"):
        create_admin.main()

    # Invalid username format (contains space / too short / consecutive dots)
    for bad in ("ab", "bad user", "bad..name", "1startdigit"):
        email3 = f"bad_{uuid.uuid4().hex[:6]}@example.test"
        _feed(monkeypatch, [email3, bad, "Admin Bad"], [STRONG, STRONG])
        with pytest.raises(SystemExit, match="Invalid username"):
            create_admin.main()
