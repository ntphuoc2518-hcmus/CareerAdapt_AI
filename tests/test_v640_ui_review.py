"""6.4: fixes from a page-by-page UI review (57 page views: learner and admin, desktop and phone, light and dark).

- The dashboard welcome took two columns on phones (a fixed 340px column for the hidden art), so its text was one
  word per line and its figures overlapped. Below 981px it is one column, and the 290px column is limited to 981-1100px.
- Resources list 54 items in 7 groups: a jump bar links to each group and scrolls inside the page.
- Phone tap targets reach 40px (AI advisor questions, "see all" links, resource titles, reminders links)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "frontend/css/app.css").read_text(encoding="utf-8")
RESOURCES = (ROOT / "frontend/js/pages/resources.js").read_text(encoding="utf-8")


def test_the_dashboard_welcome_is_one_column_on_phones():
    assert "@media (max-width: 980px) { .hero.hero-v3 { grid-template-columns: minmax(0, 1fr); } }" in CSS
    assert "@media (max-width: 1100px) and (min-width: 981px) { .hero.hero-v3 { grid-template-columns: minmax(0, 1fr) 290px; }" in CSS
    # The one-column rule comes after every rule that gives the welcome a fixed art column.
    one_column = CSS.index("@media (max-width: 980px) { .hero.hero-v3")
    for fixed in re.finditer(r"\.hero\.hero-v3 \{ grid-template-columns: minmax\(0, 1fr\) \d+px", CSS):
        assert fixed.start() < one_column


def test_resources_have_a_jump_bar_to_each_group():
    assert 'class="res-jump"' in RESOURCES and '"res-jump": element =>' in RESOURCES
    assert 'id="res-${esc(skill || "other")}"' in RESOURCES and 'id="res-week"' in RESOURCES
    assert re.search(r"\.res-jump \{[^}]*position: sticky", CSS)


def test_phone_tap_targets_are_at_least_40px():
    phone = CSS[CSS.index("/* --- 6.4: UI review"):]
    for selector in (".view-shell.has-side .pa-ask", ".card-head > a.small", ".res-jump-chip", ".pb-visible"):
        assert re.search(re.escape(selector) + r" \{[^}]*min-height: 40px", phone), selector
    assert "    .pa-ask { min-height: 40px;" in CSS
