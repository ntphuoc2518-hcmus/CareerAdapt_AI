"""5.95: the Khoảng cách kỹ năng chart is a three-step ladder per skill, with a status filter, priority tags and a
next-step strip. The page still only arranges /me/gap: no level, gap or order is computed in the browser."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHARTS = (ROOT / "frontend/js/charts.js").read_text(encoding="utf-8")
GAP = (ROOT / "frontend/js/pages/gap.js").read_text(encoding="utf-8")
CSS = (ROOT / "frontend/css/app.css").read_text(encoding="utf-8")
EN = json.loads((ROOT / "frontend/js/lang/en.json").read_text(encoding="utf-8"))


def chart_body() -> str:
    start = CHARTS.index("export function gapChart")
    return CHARTS[start:CHARTS.index("export function levelHistory")]


def test_ladder_steps_follow_the_server_levels():
    body = chart_body()
    # Each of the three steps is classified only from the server's current and target level.
    assert "[1, 2, 3].map(step =>" in body
    assert '!progress ? "unknown" : step <= skill.current_level ? "have" : step <= skill.target_level ? "miss" : "over"' in body
    # An unmeasured skill has no dot (never drawn as level 0).
    assert '${progress ? `<span class="gap-dot"' in body
    for kind in ("have", "miss", "over", "unknown"):
        assert f".gap-step.is-{kind}" in CSS, kind


def test_missing_steps_have_a_texture_not_only_a_colour():
    rule = re.search(r"\.gap-step\.is-miss \{([^}]*)\}", CSS).group(1)
    assert "repeating-linear-gradient" in rule


def test_priority_and_order_come_from_the_server():
    # The two priority skills are the first measured gaps in the server's order, shared by the chart, the strip and the panel.
    assert 'const topGaps = gap => gap.skill_evaluations.filter(item => item.status === "ASSESSED" && item.gap > 0).slice(0, 2);' in GAP
    assert "priority: topGaps(gap).map(item => item.skill_code)" in GAP
    assert GAP.count("topGaps(gap)") >= 3
    assert ".sort(" not in GAP and ".sort(" not in chart_body()


def test_filter_only_hides_rows():
    body = GAP[GAP.index("function wireFilter"):GAP.index("function nextStep")]
    assert 'row.hidden = filter !== "all" && row.dataset.state !== filter;' in body
    assert "aria-pressed" in body
    assert "insertBefore" not in body and "append" not in body  # rows are never moved
    assert 'data-state="${state}"' in chart_body()
    assert re.search(r"\[hidden\] \{ display: none !important; \}", CSS)


def test_companion_and_effect_hooks_still_match():
    # companion.js points at ".gap-row.is-todo" and reads ".gap-name > span"; effects.js counts ".gap-count b".
    body = chart_body()
    assert 'class="gap-row is-${state}' in body and '<span class="gap-name"><span>' in body
    assert "<b>${value}</b>" in GAP


def test_new_strings_are_translated():
    for text in ("Nên học trước", "Mức đã có", "Bậc trên mức JD cần (không bắt buộc)", "Lọc kỹ năng theo trạng thái", "Không có kỹ năng nào ở nhóm này.",
                 "Mục tiêu mức {0}", "Mức {0} · JD cần {1}", "thiếu {0} mức", "Còn {0} kỹ năng chưa có bằng chứng", "Bạn đã đạt mức JD yêu cầu ở mọi kỹ năng."):
        assert EN.get(text), text
