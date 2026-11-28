"""5.94: ranks are worked out in one pass over the sorted list; they must equal the definition used before
(1 + the number of learners strictly ahead on (level points, score)), and stay fast for a large group."""
from __future__ import annotations

import random
import time

from backend import insights


def naive_ranks(entries):
    return [1 + sum(1 for other in entries if (other["level_points"], other["score"]) > (entry["level_points"], entry["score"])) for entry in entries]


def people(n, seed):
    rng = random.Random(seed)
    skills = ["SQL", "DATA_QUALITY", "PYTHON", "DATA_VIZ", "WRITTEN_COMM"]
    result = []
    for index in range(n):
        levels = {code: rng.randint(0, 3) for code in skills}
        # Few distinct scores, so many exact ties on both points and score.
        result.append({"user_id": f"u{index}", "score": float(rng.choice([40, 55, 70, 85])), "exam_overall": min(levels.values()),
                       "exam_levels": levels, "current_levels": dict(levels)})
    return result


def test_one_pass_ranks_equal_the_definition_with_many_ties():
    for seed in range(20):
        for basis, skill in (("current", None), ("exam", None), ("current", "SQL")):
            entries = insights._ranked(people(60, seed), basis, skill)
            assert [entry["rank"] for entry in entries] == naive_ranks(entries)


def test_ties_share_a_place_and_the_next_place_skips():
    entries = insights._ranked([
        {"user_id": "a", "score": 90.0, "exam_overall": 3, "exam_levels": {"SQL": 3}, "current_levels": {"SQL": 3}},
        {"user_id": "b", "score": 80.0, "exam_overall": 2, "exam_levels": {"SQL": 2}, "current_levels": {"SQL": 2}},
        {"user_id": "c", "score": 80.0, "exam_overall": 2, "exam_levels": {"SQL": 2}, "current_levels": {"SQL": 2}},
        {"user_id": "d", "score": 50.0, "exam_overall": 1, "exam_levels": {"SQL": 1}, "current_levels": {"SQL": 1}},
    ], "current", None)
    assert [(entry["user_id"], entry["rank"]) for entry in entries] == [("a", 1), ("b", 2), ("c", 2), ("d", 4)]


def test_three_thousand_learners_rank_quickly():
    population = people(3000, 7)
    start = time.perf_counter()
    insights._ranked(population, "current", None)
    # Was about 1.6 s with the pairwise comparison; one pass takes a few milliseconds.
    assert time.perf_counter() - start < 0.5
