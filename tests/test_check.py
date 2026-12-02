"""The verdict check on hand-written answers. No LLM here."""
import copy

import pytest

from sailing.check import check_answer, weekend_label

DAYS = [{"day": "Friday", "date": "2026-12-04"},
        {"day": "Saturday", "date": "2026-12-05"},
        {"day": "Sunday", "date": "2026-12-06"}]

# What score_day returned in the first live run (2026-12-02).
SCORES = {
    "2026-12-04": {"verdict": "no go", "score": 0.07, "best_window": "12:00–14:00"},
    "2026-12-05": {"verdict": "no go", "score": 0.08, "best_window": "14:00–16:00"},
    "2026-12-06": {"verdict": "no go", "score": 0.0, "best_window": "08:00–10:00"},
}


def item(rank, day, date, verdict, window):
    return {"rank": rank, "day": day, "date": date, "verdict": verdict,
            "best_window": window, "summary": "..."}


GOOD_ANSWER = {
    "weekend": "not a good weekend",
    "headline": "...",
    "ranked": [item(1, "Saturday", "2026-12-05", "no go", "14:00–16:00"),
               item(2, "Friday", "2026-12-04", "no go", "12:00–14:00"),
               item(3, "Sunday", "2026-12-06", "no go", "08:00–10:00")],
}


def test_the_first_live_answer_passes():
    assert check_answer(GOOD_ANSWER, DAYS, SCORES) == []


def test_a_changed_verdict_is_caught():
    bad = copy.deepcopy(GOOD_ANSWER)
    bad["ranked"][0]["verdict"] = "marginal"
    assert any("score_day says 'no go'" in p for p in check_answer(bad, DAYS, SCORES))


def test_a_changed_window_is_caught():
    bad = copy.deepcopy(GOOD_ANSWER)
    bad["ranked"][0]["best_window"] = "10:00–12:00"
    assert any("best_window" in p for p in check_answer(bad, DAYS, SCORES))


def test_a_missing_day_is_caught():
    bad = copy.deepcopy(GOOD_ANSWER)
    bad["ranked"] = bad["ranked"][:2]
    assert any("each once" in p for p in check_answer(bad, DAYS, SCORES))


def test_a_wrong_day_name_is_caught():
    bad = copy.deepcopy(GOOD_ANSWER)
    bad["ranked"][0]["day"] = "Sunday"
    assert any("is a Saturday" in p for p in check_answer(bad, DAYS, SCORES))


def test_a_wrong_weekend_label_is_caught():
    bad = copy.deepcopy(GOOD_ANSWER)
    bad["weekend"] = "marginal weekend"
    assert any("should be 'not a good weekend'" in p for p in check_answer(bad, DAYS, SCORES))


def test_a_near_tie_may_swap():
    swapped = copy.deepcopy(GOOD_ANSWER)
    swapped["ranked"][0], swapped["ranked"][1] = swapped["ranked"][1], swapped["ranked"][0]
    swapped["ranked"][0]["rank"], swapped["ranked"][1]["rank"] = 1, 2
    assert check_answer(swapped, DAYS, SCORES) == []  # 0.07 vs 0.08 is within 0.05


def test_a_bad_order_is_caught():
    scores = copy.deepcopy(SCORES)
    scores["2026-12-04"] = {"verdict": "go", "score": 0.8, "best_window": "12:00–14:00"}
    answer = copy.deepcopy(GOOD_ANSWER)
    answer["weekend"] = "good weekend"
    answer["ranked"][1]["verdict"] = "go"   # Friday is go but ranked 2nd, below a no go
    assert any("is ranked above" in p for p in check_answer(answer, DAYS, scores))


def test_the_july_run_would_now_fail():
    # All tools failed, but the LLM guessed "marginal". The check catches the guess.
    july_days = [{"day": "Saturday", "date": "2026-07-11"}, {"day": "Sunday", "date": "2026-07-12"}]
    answer = {"weekend": "marginal weekend", "headline": "...",
              "ranked": [item(1, "Saturday", "2026-07-11", "marginal", None),
                         item(2, "Sunday", "2026-07-12", "marginal", None)]}
    problems = check_answer(answer, july_days, scores={})
    assert any("score_day says 'unknown'" in p for p in problems)
    assert any("should be \"can't tell\"" in p for p in problems)


def test_an_honest_unknown_passes():
    july_days = [{"day": "Saturday", "date": "2026-07-11"}, {"day": "Sunday", "date": "2026-07-12"}]
    answer = {"weekend": "can't tell", "headline": "...",
              "ranked": [item(1, "Saturday", "2026-07-11", "unknown", None),
                         item(2, "Sunday", "2026-07-12", "unknown", None)]}
    assert check_answer(answer, july_days, scores={}) == []


@pytest.mark.parametrize("verdicts, label", [
    (["no go", "go", "unknown"], "good weekend"),
    (["no go", "marginal"], "marginal weekend"),
    (["no go", "no go", "no go"], "not a good weekend"),
    (["no go", "unknown"], "not a good weekend"),
    (["unknown", "unknown"], "can't tell"),
])
def test_weekend_label(verdicts, label):
    assert weekend_label(verdicts) == label
