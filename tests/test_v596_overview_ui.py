"""5.96: Khai báo và JD shows each skill as two three-step ladders (declared, JD target) with their difference, the
JD's own weights as one bar, and points to Khoảng cách kỹ năng for verified levels. Nothing is scored or verified here."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = (ROOT / "frontend/js/pages/plan.js").read_text(encoding="utf-8")
CHARTS = (ROOT / "frontend/js/charts.js").read_text(encoding="utf-8")
CSS = (ROOT / "frontend/css/app.css").read_text(encoding="utf-8")
EN = json.loads((ROOT / "frontend/js/lang/en.json").read_text(encoding="utf-8"))


def section(start: str, end: str) -> str:
    return PLAN[PLAN.index(start):PLAN.index(end)]


def test_difference_uses_only_the_two_declared_numbers():
    body = section("function compareChip", "function skillTable")
    assert "const diff = Number(self.level) - Number(need.target_level);" in body
    for text in ("Không có trong JD", "Chưa khai", "Bằng mức JD"):
        assert text in body
    assert "Thấp hơn JD ${-diff} mức" in body and "Cao hơn JD ${diff} mức" in body


def test_self_reported_levels_are_labelled_unverified_and_link_to_the_gap():
    body = section("function skillTable", "function weightBar")
    assert "Mức tự khai chưa được xác thực." in body
    assert 'href="#/plan/da/gap"' in body
    # Rows keep the JD's order, then skills only the learner declared; nothing is sorted.
    assert "const codes = [...required.keys(), ...[...declared.keys()].filter(code => !required.has(code))];" in body
    assert ".sort(" not in body


def test_weight_bar_shows_the_server_weights():
    body = section("function weightBar", "function jdCard")
    assert "Math.round(Number(item.weight) * 100)" in body
    assert "(Number(item.weight) / total) * 100" in body  # geometry only
    assert "export const SERIES" in CHARTS and 'import { SERIES } from "../charts.js";' in PLAN
    # Identity never by colour alone: every segment has a named legend entry with its value.
    assert "<li><i style=\"background:${colour(item.skill_code)}\"></i><span>${esc(skillName(item.skill_code))}</span><b>" in body
    assert re.search(r"\.ov-weight-bar \{[^}]*gap: 2px", CSS)


def test_exam_result_still_uses_the_shared_meter():
    # Kết quả bài làm draws its levels with meter() and the .ov-meter/.ov-col styles; 5.96 leaves them in place.
    assert "function meter(level, kind)" in PLAN and 'meter(item.verified_level, "verified")' in PLAN
    for rule in (".ov-meter {", ".ov-dots i {", ".ov-col {"):
        assert rule in CSS, rule


def test_new_strings_are_translated():
    for text in ("Bạn khai so với JD", "JD mục tiêu", "Bằng mức JD", "Thấp hơn JD {0} mức", "Cao hơn JD {0} mức", "Trọng số kỹ năng trong JD",
                 "Yêu cầu khác chưa có bài đo", "Xem mức đã xác thực", "Tự khai bằng hoặc cao hơn JD", "Tự khai thấp hơn JD", "{0}: bạn khai {1}, JD cần {2}"):
        assert EN.get(text), text
