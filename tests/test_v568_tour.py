"""5.68: the beginner's tour points at parts of the page that exist, and only opens by itself for a new learner."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOUR = (ROOT / "frontend/js/tour.js").read_text(encoding="utf-8")
INDEX = (ROOT / "frontend/index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "frontend/js/main.js").read_text(encoding="utf-8")


def test_every_tour_target_exists_on_the_page():
    targets = re.findall(r"targets: \[(.*)\],\s*$", TOUR, re.M)
    selectors = [single or double for group in targets for single, double in re.findall(r"'([^']+)'|\"([^\"]+)\"", group)]
    assert len(selectors) >= 10
    for selector in selectors:
        nav = re.match(r'#nav \[data-nav="(#/[a-z]*)"\]', selector)
        if nav:
            assert f'["{nav.group(1)}",' in MAIN, selector  # a menu link drawn by main.js
            continue
        token = re.findall(r"[#.]([\w-]+)|\[([\w-]+)", selector)[-1]
        name = token[0] or token[1]
        assert (f'id="{name}"' in INDEX) or re.search(rf'class="[^"]*\b{re.escape(name)}\b', INDEX) or name in INDEX, selector


def test_tour_is_wired_and_opens_by_itself_only_for_a_new_learner():
    assert 'from "./tour.js"' in MAIN and "initTour()" in MAIN and "maybeAutoStartTour" in MAIN and "closeTour()" in MAIN
    auto = TOUR[TOUR.index("export async function maybeAutoStartTour"):]
    assert "/career-process/state" in auto and "if (state.run) { markSeen(); return; }" in auto
    assert 'role === "admin"' in auto


def test_tour_has_no_made_up_progress():
    # The process diagram and the last step come from the server's state, not from fixed values.
    assert "state?.run" in TOUR and "STEP_CODES.indexOf(state.run.step)" in TOUR
    assert "localStorage" in TOUR and "careeradapt_tour_seen_" in TOUR  # only the "seen" convenience is stored


def test_role_steps_are_only_for_their_roles():
    # 5.81: the contribution step needs the contributor right and the admin step the admin role; anyone else never
    # sees them, because steps with a "when" that is false are dropped before the tour starts.
    assert 'title: "Đóng góp câu hỏi", when: () => Boolean(app.user?.contributor)' in TOUR
    assert 'title: "Quản trị nội dung", when: () => app.user?.role === "admin"' in TOUR
    assert ".filter(step => !step.when || step.when())" in TOUR
    for title in ("Bảng điều khiển", "Kiểm tra kiến thức", "Hồ sơ của bạn"):
        assert f'title: "{title}"' in TOUR
