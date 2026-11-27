"""5.88 (group B): this week's resources first, robots/sitemap/favicon, old links, dashboard reschedule, tap targets."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from backend import config
from backend.main import app
from backend.store import store
from test_learning_roadmap_2 import LESSON, clock, fresh, sql_only  # noqa: F401  (fixtures)
from v5_helpers import STUDENT, client

ROOT = Path(__file__).resolve().parents[1]


def test_without_a_roadmap_there_is_no_week_section():
    assert client.get("/api/v1/learning-resources", headers=STUDENT).json()["this_week"] is None


def test_this_week_lists_the_approved_resources_of_the_current_weeks_lessons(clock):
    sql_only()
    data = client.get("/api/v1/learning-resources", headers=STUDENT).json()
    week = data["this_week"]
    assert week["week_number"] == 1
    approved = {item["resource_id"] for item in data["items"]}
    lesson_resources = store.get_activity(LESSON)["resource_ids"]
    assert week["resource_ids"] == [rid for rid in dict.fromkeys(lesson_resources) if rid in approved]
    assert week["resource_ids"] and set(week["resource_ids"]) <= approved


def test_filters_still_narrow_the_list_and_the_week_ids_stay_within_the_catalogue(clock):
    sql_only()
    filtered = client.get("/api/v1/learning-resources", headers=STUDENT, params={"level": 3}).json()
    assert all(item["level"] == 3 for item in filtered["items"])
    every = {item["resource_id"] for item in client.get("/api/v1/learning-resources", headers=STUDENT).json()["items"]}
    assert set(filtered["this_week"]["resource_ids"]) <= every


def test_robots_keeps_the_app_and_api_out_and_points_to_the_sitemap(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", "https://careeradapt.example.vn")
    plain = TestClient(app)
    robots = plain.get("/robots.txt")
    assert robots.status_code == 200 and robots.headers["content-type"].startswith("text/plain")
    lines = robots.text.splitlines()
    for rule in ("Disallow: /app", "Disallow: /api/", "Disallow: /login", "Allow: /gioi-thieu", "Allow: /chinh-sach"):
        assert rule in lines
    assert "Sitemap: https://careeradapt.example.vn/sitemap.xml" in lines
    sitemap = plain.get("/sitemap.xml")
    assert sitemap.headers["content-type"].startswith("application/xml")
    assert re.findall(r"<loc>([^<]+)</loc>", sitemap.text) == ["https://careeradapt.example.vn/gioi-thieu", "https://careeradapt.example.vn/chinh-sach"]


def test_in_production_without_a_public_address_the_host_header_never_builds_links(monkeypatch):
    monkeypatch.setattr(config, "PUBLIC_URL", "")
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    plain = TestClient(app, base_url="http://evil.example")
    assert plain.get("/sitemap.xml").status_code == 404
    assert "evil.example" not in plain.get("/robots.txt").text


def test_favicon_is_a_real_icon():
    response = TestClient(app).get("/favicon.ico")
    assert response.status_code == 200 and response.headers["content-type"] == "image/x-icon"
    assert response.content[:4] == b"\x00\x00\x01\x00"


def test_old_links_without_an_id_go_to_the_page_they_belong_to():
    main = (ROOT / "frontend" / "js" / "main.js").read_text(encoding="utf-8")
    moved = main[main.index("const MOVED"):main.index("};", main.index("const MOVED"))]
    for old, new in (("/result", "/plan/da/exam"), ("/mini", "/plan/da/progress"), ("/tests/run", "/tests"), ("/tests/report", "/tests")):
        assert f'"{old}": "{new}"' in moved
    # Links with an id still open their page.
    assert r"/^\/result\/([^/]+)$/" in main and r"/^\/mini\/([^/]+)$/" in main


def test_the_dashboard_offers_to_reschedule_next_to_the_behind_label():
    dashboard = (ROOT / "frontend" / "js" / "pages" / "dashboard.js").read_text(encoding="utf-8")
    assert 'data-act="replan"' in dashboard and '"/me/journey/replan"' in dashboard and "confirmDialog(" in dashboard


def test_small_controls_reach_the_minimum_target_size():
    css = (ROOT / "frontend" / "css" / "app.css").read_text(encoding="utf-8")
    assert ".card-title h3 a { display: inline-block; padding-block: 2px;" in css
    assert re.search(r":is\(\.ai-moment-mute, \.ai-moment-off\) \{[^}]*min-height: 28px", css)
    assert ".card-head > a.small { display: inline-flex; align-items: center; min-height: 28px;" in css


def test_the_greeting_uses_the_given_name_and_keeps_the_full_name_in_the_tooltip():
    dashboard = (ROOT / "frontend" / "js" / "pages" / "dashboard.js").read_text(encoding="utf-8")
    assert 'title="${esc(app.user.full_name)}">${esc(givenName(app.user.full_name))}' in dashboard
    rule = dashboard[dashboard.index("export const givenName"):].split("\n")[0]
    assert r"split(/\s+/).pop()" in rule
