"""6.2: the Lộ trình học tập toolbar dialogs share one header and lay out evenly.

The progress summary is a ring plus four tiles (no fifth tile alone on a row); the final-assessment panel states its
state, rules and attempts from the server's status, and has one header (no card repeating the dialog title)."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = (ROOT / "frontend/js/pages/roadmap.js").read_text(encoding="utf-8")
CSS = (ROOT / "frontend/css/app.css").read_text(encoding="utf-8")


def body(name: str) -> str:
    start = ROADMAP.index(f"function {name}(")
    return ROADMAP[start:ROADMAP.index("\nfunction ", start + 10)]


def test_every_dialog_has_one_header_with_a_close_button():
    assert 'class="jr-modal-head"' in ROADMAP and 'class="icon-btn jr-modal-close"' in ROADMAP
    # Every toolbar panel gives a subtitle (fourth entry), so the header always says what the dialog shows.
    panels = body("overviewPanels")
    assert set(re.findall(r"panels\.(\w+) = \[", panels)) == {"next", "summary", "week", "behind", "final", "unscheduled", "history"}
    for subtitle in ("Bài đầu tiên chưa đạt theo thứ tự lộ trình", "Bài đã đạt, thời gian học và lịch của lộ trình", "Giờ học và bài của tuần đang diễn ra",
                     "Các tuần đã qua mà còn bài chưa đạt", "Bài cuối lộ trình, mô phỏng công việc theo JD", "Hoạt động không xếp kịp vào lịch, kèm lý do",
                     "Những gì thay đổi khi lộ trình được lập lại"):
        assert f'"{subtitle}"]' in panels, subtitle


def test_the_summary_has_a_ring_and_four_even_tiles():
    summary = body("summaryPanel")
    assert summary.count('${tile("') == 4 and 'class="jr-sum-ring"' in summary
    assert re.search(r"\.jr-sum-tiles \{[^}]*repeat\(4, minmax\(0, 1fr\)\)", CSS)
    assert "jr-summary-grid" not in ROADMAP and "jr-summary-grid" not in CSS  # the old auto-fit grid left a tile alone


def test_the_final_panel_reads_the_servers_status_and_has_no_nested_title():
    final = body("finalCard")
    for field in ("passed_attempt_id", "current", "retake_at", "eligible", "pass_rules", "attempts", "lessons_remaining"):
        assert f"final.{field}" in final, field
    assert "sectionHead(" not in final  # the dialog header is the only title
    for state in ("Đã đạt", "Đang chấm", "Đang làm", "Chờ làm lại", "Đã mở", "Chưa mở"):
        assert f'"{state}"' in final, state
