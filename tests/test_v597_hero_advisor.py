"""5.97: the summary band and the AI advisor strip. Words and dates in a band tile fit the tile even with the plan
menu open; the overview band lists the JD's facts as chips; the advisor strip states that it only reads the learner's
data, makes its first question the main one and keeps every button wired to the real Assistant."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERO = (ROOT / "frontend/js/hero.js").read_text(encoding="utf-8")
ADVISOR = (ROOT / "frontend/js/plan-advisor.js").read_text(encoding="utf-8")
PLAN = (ROOT / "frontend/js/pages/plan.js").read_text(encoding="utf-8")
CSS = (ROOT / "frontend/css/app.css").read_text(encoding="utf-8")
EN = json.loads((ROOT / "frontend/js/lang/en.json").read_text(encoding="utf-8"))


def rule(selector: str) -> str:
    match = re.search(re.escape(selector) + r" \{([^}]*)\}", CSS)
    assert match, selector
    return match.group(1)


def test_words_and_dates_fit_the_tile_with_the_menu_open():
    # Before 5.97 ".view-shell.has-side .rm-kpi b" (20px) also won over ".rm-kpi b.is-text", so a date overflowed.
    assert "font-size: var(--fs-base)" in rule(".view-shell.has-side .rm-kpi b.is-text")
    assert "font-size: var(--fs-lg)" in rule(".rm-kpi b.is-text")


def test_meta_chips_are_optional_and_used_by_the_overview():
    assert 'meta = [], stats = []' in HERO and 'class="rm-hero-meta"' in HERO
    assert 'meta: [jd.employer ? ["dashboard", esc(jd.employer)] : null' in PLAN


def test_advisor_buttons_still_reach_the_assistant():
    assert 'index === 0 ? " is-primary" : ""' in ADVISOR
    assert 'class="pa-ask is-open" data-pa-open' in ADVISOR
    # One click handler for every button: the task or the fixed question goes to the real Assistant.
    assert 'const button = event.target.closest(".pa-ask");' in ADVISOR
    assert "askAssistant(translateText(ask.label), ask.task, translateText(ask.label))" in ADVISOR
    assert "Chỉ đọc dữ liệu của bạn" in ADVISOR and EN.get("Chỉ đọc dữ liệu của bạn")
