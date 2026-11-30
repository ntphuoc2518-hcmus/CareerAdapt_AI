"""6.0.2: "Xem lại từng bài" of the final assessment crashed with "Cannot read properties of undefined (reading 'flag')".

The final assessment is graded by test cases only, so its review has no "ai" block, while the shared review page read
data.ai.flag unconditionally. The page now handles a review without an AI block."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAM = (ROOT / "frontend/js/pages/exam.js").read_text(encoding="utf-8")
FINAL = (ROOT / "backend/final_assessment.py").read_text(encoding="utf-8")


def test_the_final_review_has_no_ai_block():
    body = FINAL[FINAL.index("def review(user_id"):]
    body = body[:body.index("\ndef ")] if "\ndef " in body else body
    assert '"ai":' not in body and '"ai_comment": None' in body


def test_the_shared_review_page_reads_the_ai_block_only_when_present():
    review = EXAM[EXAM.index("export function renderReview"):EXAM.index("export function resultSummary")]
    # Every read of data.ai inside the review page is behind a check that it exists.
    reads = re.findall(r"[!?]?data\.ai(?:\?)?\.\w+", review)
    assert reads, "the review page still explains the AI state"
    assert "!data.ai ?" in review
    position = review.index("!data.ai ?")
    assert all(review.index(read) > position or read.startswith("data.ai?") for read in reads if "data.ai." in read)
