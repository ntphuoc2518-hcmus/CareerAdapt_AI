"""5.86: how to move up the ranking, and the salary groups the source does not publish."""
from __future__ import annotations

import json
import uuid

from backend import insights
from backend.store import store
from test_insights import P, SALARY, add_result, me
from v4_helpers import ADMIN, STUDENT, client


def setup_function():
    store.reset()


def climb_of(**query) -> dict:
    ranking = client.get(f"{P}/insights", headers=STUDENT, params=query).json()["ranking"]
    return ranking, ranking["climb"]


def test_no_graded_exam_means_no_climb():
    ranking, climb = climb_of()
    assert ranking["me"] is None and climb is None


def test_points_to_the_next_place_and_to_each_top_mark_come_from_the_ranked_group():
    for levels, score in (([3, 3, 3], 99), ([3, 3, 2], 90), ([2, 2, 2], 70), ([1, 1, 1], 40)):
        add_result(str(uuid.uuid4()), levels, score)
    add_result(me(), [2, 2, 1], 80)
    ranking, climb = climb_of(rank_basis="exam")
    assert ranking["me"]["rank"] == 4 and ranking["enough"] is True
    # The place above has 6 points and a lower entry score than mine, so 1 point passes it.
    assert climb["is_first"] is False and climb["next_rank"] == 3 and climb["points_needed"] == 1
    assert climb["room"] == 4 and climb["reachable"] is True
    # 5 learners: Top 10% and 25% are the first place (9 points, higher score), Top 50% the second place (8 points).
    assert [(m["percent"], m["reached"], m["points_needed"]) for m in climb["milestones"]] == [(10, False, 5), (25, False, 5), (50, False, 4)]


def test_an_equal_total_with_a_lower_score_needs_one_more_point_and_too_few_levels_left_is_flagged():
    add_result(str(uuid.uuid4()), [3, 3, 3], 100)
    add_result(me(), [3, 3, 2], 10)
    _, climb = climb_of(rank_basis="exam")
    assert climb["points_needed"] == 2 and climb["room"] == 1 and climb["reachable"] is False
    store.reset()
    add_result(str(uuid.uuid4()), [2, 2, 2], 95)
    add_result(me(), [2, 2, 2], 60)
    _, climb = climb_of(rank_basis="exam")
    assert climb["points_needed"] == 1


def test_first_place_has_reached_every_mark_and_small_groups_get_no_marks():
    for index in range(4):
        add_result(str(uuid.uuid4()), [1, 1, 1], 40 + index)
    add_result(me(), [3, 3, 3], 100)
    _, climb = climb_of(rank_basis="exam")
    assert climb["is_first"] is True and climb["next_rank"] is None and climb["points_needed"] == 0
    assert all(item["reached"] for item in climb["milestones"]) and len(climb["milestones"]) == 3
    store.reset()
    add_result(str(uuid.uuid4()), [3, 3, 3], 100)
    add_result(me(), [1, 1, 1], 50)
    ranking, climb = climb_of(rank_basis="exam")
    assert ranking["enough"] is False and climb["milestones"] == []


def test_sharing_first_place_needs_one_level_to_be_alone_at_the_top():
    for _ in range(2):
        add_result(str(uuid.uuid4()), [2, 2, 2], 70)
    add_result(me(), [2, 2, 2], 70)
    _, climb = climb_of(rank_basis="exam")
    assert climb["is_first"] is True and climb["tied"] == 2 and climb["points_needed"] == 1


def test_a_salary_saved_before_the_field_existed_reuses_the_reviewed_files_groups_only_for_the_same_report():
    reviewed = json.loads(insights.SALARY_FILE.read_text(encoding="utf-8"))
    old = {key: value for key, value in reviewed.items() if key != "missing_bands"}
    insights.save_salary_reference(old)
    assert insights.salary_reference()["missing_bands"] == reviewed["missing_bands"]
    insights.save_salary_reference({**old, "source": {**old["source"], "url": "https://example.org/other"}})
    assert insights.salary_reference()["missing_bands"] == []


def test_the_climb_names_nobody_and_lists_only_the_learners_own_skills_below_the_jd():
    other = str(uuid.uuid4())
    add_result(other, [3, 3, 3], 99)
    add_result(me(), [1, 1, 1], 50)
    response = client.get(f"{P}/insights", headers=STUDENT, params={"rank_basis": "current"})
    climb = response.json()["ranking"]["climb"]
    assert set(climb) == {"is_first", "tied", "next_rank", "points_needed", "reachable", "room", "milestones", "skills"}
    assert other not in json.dumps(climb) and insights.ANONYMOUS not in json.dumps(climb)
    assert len(climb["skills"]) <= 3
    codes = {skill["skill_code"] for skill in store.skills}
    assert all(item["skill_code"] in codes and item["level"] < item["target_level"] for item in climb["skills"])
    weights = [item["weight"] for item in climb["skills"]]
    assert weights == sorted(weights, reverse=True)


def test_salary_lists_the_unpublished_experience_groups_without_inventing_figures():
    salary = client.get(f"{P}/insights", headers=STUDENT).json()["salary"]
    assert salary["missing_bands"] == ["Dưới 1 năm kinh nghiệm", "3-4 năm kinh nghiệm", "Trên 8 năm kinh nghiệm"]
    published = {band["label"] for band in salary["bands"]}
    assert not published & set(salary["missing_bands"]) and all(band["value"] > 0 for band in salary["bands"])


def test_an_administrator_can_save_the_unpublished_groups_within_limits():
    saved = client.put(f"{P}/admin/salary-reference", headers=ADMIN, json={**SALARY, "missing_bands": ["Dưới 1 năm"]})
    assert saved.status_code == 200 and saved.json()["salary"]["missing_bands"] == ["Dưới 1 năm"]
    assert client.put(f"{P}/admin/salary-reference", headers=ADMIN, json={**SALARY, "missing_bands": ["x"] * 9}).status_code == 422
    # An older saved version without the field still reads, with an empty list.
    assert client.put(f"{P}/admin/salary-reference", headers=ADMIN, json=SALARY).json()["salary"]["missing_bands"] == []
