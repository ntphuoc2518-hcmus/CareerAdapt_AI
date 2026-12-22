"""6.8.4: Kế hoạch Career Adapt tidied. Core content stays on the page; what is not used every time moves behind a
button, and nothing is lost: every panel, the leaderboard, the legend, the sources and all companies still open."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READ = lambda path: (ROOT / path).read_text(encoding="utf-8")  # noqa: E731
CSS = READ("frontend/css/app.css")


def test_the_advisor_strip_is_one_compact_row_with_its_notes_as_tooltips():
    advisor = READ("frontend/js/plan-advisor.js")
    assert 'class="pa-card is-compact"' in advisor and 'class="pa-text"' not in advisor
    assert 'title="${esc(advice.text)}"' in advisor and 'title="Chỉ đọc dữ liệu của bạn"' in advisor


def test_the_roadmap_toolbar_keeps_the_main_actions_and_a_menu_for_the_rest():
    roadmap = READ("frontend/js/pages/roadmap.js")
    toolbar = roadmap[roadmap.index('<div class="jr-toolbar-btns">'):roadmap.index("</details>", roadmap.index('<div class="jr-toolbar-btns">'))]
    assert "jr-next" in toolbar and 'button("week")' in toolbar and '<details class="jr-more">' in toolbar
    # The leaderboard button sits directly on the toolbar bar (outside the "Tùy chọn" menu).
    assert toolbar.index('data-act="pb-open"') < toolbar.index('<details class="jr-more">')
    menu = toolbar[toolbar.index('<details class="jr-more">'):]
    for item in ('menuItem("summary")', 'menuItem("final")', 'menuItem("history")', 'data-act="replan"'):
        assert item in menu, item
    # The leaderboard opens in a dialog instead of filling the page.
    assert 'id="pb-slot"' in roadmap[roadmap.index('"pb-open": element =>'):] and '<div id="pb-slot"></div>\n        ${rhythmCard' not in roadmap
    base_menu = re.search(r"(?m)^\.jr-more-menu\s*\{([^}]*)\}", CSS)
    right_menu = re.search(r"(?m)^\.jr-more\.is-right \.jr-more-menu\s*\{([^}]*)\}", CSS)
    assert base_menu and right_menu
    def props(body):
        return {k.strip(): v.strip() for d in body.split(";") if ":" in d for k, v in (d.split(":", 1),)}
    base_props = props(base_menu.group(1))
    right_props = props(right_menu.group(1))
    assert base_props.get("max-width") == "calc(100vw - 32px)"
    assert base_props.get("left") == "0" and base_props.get("right") == "auto"
    assert right_props.get("left") == "auto" and right_props.get("right") == "0"
    assert 'classList.toggle("is-right"' in roadmap


def test_the_gap_legend_and_the_salary_notes_open_from_buttons():
    charts = READ("frontend/js/charts.js")
    assert '<details class="gap-legend-fold">' in charts and "Hiện tại (đã xác thực)" in charts
    salary = READ("frontend/js/pages/salary.js")
    assert "const FIRST_COMPANIES = 8;" in salary and '"sal-more": () => { filters.all = true; redraw(); }' in salary
    assert "function sourcesDialog(market, data)" in salary and "esc(data.scope_note)" in salary[salary.index("function sourcesDialog"):]
    # A search or a city filter always shows every match.
    assert "!filters.all && !query && !filters.city" in salary


def test_the_details_deck_is_a_row_of_pills_whose_hint_is_the_tooltip():
    disclose = READ("frontend/js/disclose.js")
    assert 'title="${esc(group.hint)}"' in disclose
    assert re.search(r"\.pl-deck \.pl-tile-text > span \{ display: none; \}", CSS)


def test_the_roadmap_page_has_no_ai_check_card_and_no_rule_plan_note():
    """6.8.5: the learner asked to remove the "Trợ lý AI theo dõi lộ trình" card and the "Lộ trình đang xếp theo quy tắc." line."""
    roadmap = READ("frontend/js/pages/roadmap.js")
    coach = READ("frontend/js/ai-coach.js")
    assert 'id="ai-coach"' not in roadmap and "mountRoadmapCoach" not in roadmap and "mountRoadmapCoach" not in coach
    assert "Lộ trình đang xếp theo quy tắc." not in coach
    # The note of a roadmap the AI really arranged still shows.
    assert 'data.planned_by === "AI" && plan' in coach


def test_the_exam_result_is_one_block_with_the_score_verdict_facts_and_actions():
    """6.8.6: the empty dark hero, the score card and the strip that repeated it became one block."""
    plan = READ("frontend/js/pages/plan.js")
    block = plan[plan.index("function resultHero(data, insights)"):plan.index("function resultTable(data, insights)")]
    for part in ("scoreRing(data)", "Còn thiếu ${Math.abs(gap)} điểm", "Kỹ năng đạt JD", "Ưu tiên học", 'href="#/plan/da/review"', 'href="#/plan/da/roadmap"', "data.critical_violations"):
        assert part in block, part
    assert "examHero" not in plan and "scoreCard" not in plan and "nextStrip" not in plan
    assert '${resultHero(data, insights)}${resultTable(data, insights)}' in plan
    # Each task can still be reviewed on its own, from its skill row.
    assert 'href="#/plan/da/review?q=${index}"' in plan


def test_the_advisor_uses_the_round_avatar_at_full_size():
    advisor = READ("frontend/js/plan-advisor.js")
    assert '${aiAvatar("md")}' in advisor and "expressiveHead" not in advisor and ":scope > .rs-hero" in advisor
    # The side-layout rule scaled the old robot head to 58% and pulled the text over it; the compact strip undoes it.
    assert re.search(r"\.view-shell\.has-side \.pa-card\.is-compact \.pa-bot \{[^}]*margin: 0; transform: none;", CSS)


def test_the_reason_of_a_skill_is_a_small_panel_with_a_review_button():
    """6.8.7: the reason, the comparison with the declared level as a coloured chip, and a button to that task."""
    plan = READ("frontend/js/pages/plan.js")
    note = plan[plan.index("function whyNote(item, question, index)"):plan.index("function resultTable(data, insights)")]
    assert "esc(item.reason)" in note and "esc(compare)" in note and 'class="btn btn-secondary btn-sm rs-note-link"' in note
    assert "${whyNote(item, question, index)}" in plan and "rs-why-link" not in plan
    assert re.search(r"\.rs-row > \.rs-note \{[^}]*grid-template-columns: auto minmax\(0, 1fr\) auto", CSS)


def test_the_overview_drops_the_redundant_top_block_and_keeps_balanced_columns():
    """Khai báo và JD goes straight to the AI advisor strip and the two balanced columns (skills + JD card)."""
    plan = READ("frontend/js/pages/plan.js")
    assert "overviewHero(" not in plan
    assert "${jdCard(run.jd || {}, verifyNote(run))}" in plan
    assert re.search(r"@media \(min-width: 981px\) \{ \.ov-grid\.ov-grid \{ grid-template-columns", CSS)


def test_the_exam_scope_note_is_a_quiet_footer_line():
    plan = READ("frontend/js/pages/plan.js")
    assert '<p class="rs-scope">${icon("shield")}' in plan and "ov-foot-note" not in plan
    assert re.search(r"\.rs-scope \{[^}]*border-top: 1px dashed", CSS)


def test_only_the_sections_that_need_one_have_a_top_block():
    """6.8.10-6.8.11: Khai báo và JD, Kết quả bài làm and Tham khảo lương keep a top block; Khoảng cách kỹ năng and
    Nhắc nhở drop theirs (their counts repeated the chips and tabs below) and say their status in the main card."""
    hero = READ("frontend/js/hero.js")
    assert "export function lightHero(" in hero and "export function heroRing(" in hero and "${part > 0 ?" in hero
    gap = READ("frontend/js/pages/gap.js")
    assert "pageHero" not in gap and "lightHero" not in gap and "${gapSummary(gap)}" in gap and "gap.coverage * 100" in gap
    progress = READ("frontend/js/pages/progress.js")
    assert "rm-hero" not in progress and 'class="sub small rm-summary">${summaryLine(reminders)}' in progress
    salary = READ("frontend/js/pages/salary.js")
    assert "lightHero({" in salary and 'class="sal-hero-mark"' in salary and "median >= span[0] && median <= span[1]" in salary and "pageHero" not in salary
    assert ":scope > .lt-hero" in READ("frontend/js/plan-advisor.js")
