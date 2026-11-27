"""The lesson page: a list of what to study (5.75), its guide (5.72) and the shared tour engine.

5.75 replaced the 5.72 "Việc cần làm bây giờ" panel, at the user's request, with a plain list: each item is one approved
resource with a link and a "studied" mark. The guide was rewritten to point at the new parts.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = (ROOT / "frontend/js/pages/roadmap.js").read_text(encoding="utf-8")
TOUR = (ROOT / "frontend/js/tour.js").read_text(encoding="utf-8")
CSS = (ROOT / "frontend/css/app.css").read_text(encoding="utf-8")


def block(name):
    start = ROADMAP.index(name)
    return ROADMAP[start:ROADMAP.index("\n}\n", start)]


def test_every_guide_target_is_drawn_by_the_lesson_page():
    selectors = re.findall(r'targets: \["([^"]+)"\]', block("function lessonGuideSteps()"))
    assert len(selectors) == 4
    for selector in selectors:
        for part in re.findall(r"[#.]([\w-]+)", selector):
            assert f'id="{part}"' in ROADMAP or re.search(rf'class="[^"]*\b{re.escape(part)}\b', ROADMAP), selector


def test_the_guide_opens_once_and_never_over_a_requested_start():
    assert 'import { startTour, wasSeen } from "../tour.js";' in ROADMAP
    assert '!startNow && tab === "overview" && !wasSeen("lesson")' in ROADMAP
    assert 'name: "lesson"' in ROADMAP and 'data-act="lesson-guide"' in ROADMAP
    assert "markSeen(tour.name)" in TOUR and "options.steps || buildSteps" in TOUR


def test_the_lesson_is_a_list_of_resources_to_study():
    body = block("function studyList(detail)")
    # Only approved, reachable resources; each item links to the resource itself and can be marked as studied.
    assert "detail.resources.filter(item => item.available)" in body
    assert 'href="${safeUrl(resource.url)}" target="_blank" rel="noopener noreferrer"' in body
    assert 'data-act="mark-resource"' in body
    assert "nowPanel" not in ROADMAP and "jr-now" not in ROADMAP
    # Three tabs; old ?tab=content and ?tab=resources links fall back to the list.
    assert '[["overview", "Bài cần học", "book"], ["practice", "Thực hành", "code"], ["progress", "Tiến độ", "clock"]]' in ROADMAP
    assert 'TABS.some(([key]) => key === tab) ? tab : "overview"' in ROADMAP


def test_lesson_tabs_fit_without_a_visible_scrollbar():
    rule = re.search(r"\.jr-tabs \{([^}]*)\}", CSS).group(1)
    assert "flex-wrap: nowrap" in rule and "scrollbar-width: none" in rule
    assert ".jr-lesson-grid > .stack { container-type: inline-size; }" in CSS
