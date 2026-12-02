"""The verdict check: code confirms the LLM's final answer after the loop.

The LLM writes the answer, but code decides the facts. This compares the answer
with what score_day actually returned and lists every disagreement:
  - every weekend day appears exactly once, with the right day name
  - each verdict and best_window match score_day ("unknown" / null if it failed)
  - the weekend label follows the rule
  - the order follows verdict, then score (near-ties may swap)

It doesn't check the wording of the headline or summaries. That's the LLM's job.
"""

VERDICT_ORDER = ["go", "marginal", "no go", "unknown"]  # best first
NEAR_TIE = 0.05


def weekend_label(verdicts: list[str]) -> str:
    if "go" in verdicts:
        return "good weekend"
    if "marginal" in verdicts:
        return "marginal weekend"
    if all(v == "unknown" for v in verdicts):
        return "can't tell"
    return "not a good weekend"


def check_answer(answer: dict, days: list[dict], scores: dict[str, dict]) -> list[str]:
    """days: from get_weekend_dates. scores: date -> score_day result, for days that scored."""
    problems = []
    expected = {d["date"]: d["day"] for d in days}

    def truth(date):
        s = scores.get(date)
        return (s["verdict"], s["best_window"], s["score"]) if s else ("unknown", None, None)

    # Every day exactly once, with the right name.
    dates = [r["date"] for r in answer["ranked"]]
    if sorted(dates) != sorted(expected):
        problems.append(f"ranked dates {dates} should be {list(expected)}, each once")
    for r in answer["ranked"]:
        if r["date"] in expected and r["day"] != expected[r["date"]]:
            problems.append(f"{r['date']} is a {expected[r['date']]}, not a {r['day']}")

    # Verdicts and windows copied exactly.
    for r in answer["ranked"]:
        if r["date"] not in expected:
            continue
        verdict, window, _ = truth(r["date"])
        if r["verdict"] != verdict:
            problems.append(f"{r['date']}: verdict is {r['verdict']!r}, score_day says {verdict!r}")
        if r["best_window"] != window:
            problems.append(f"{r['date']}: best_window is {r['best_window']!r}, score_day says {window!r}")

    # Weekend label.
    label = weekend_label([truth(d)[0] for d in expected])
    if answer["weekend"] != label:
        problems.append(f"weekend is {answer['weekend']!r}, should be {label!r}")

    # Ranks are 1..n, and the order follows verdict, then score.
    if [r["rank"] for r in answer["ranked"]] != list(range(1, len(answer["ranked"]) + 1)):
        problems.append("ranks should be 1, 2, 3 in order")
    known = [r for r in answer["ranked"] if r["date"] in expected]
    for a, b in zip(known, known[1:]):
        va, _, sa = truth(a["date"])
        vb, _, sb = truth(b["date"])
        if VERDICT_ORDER.index(va) > VERDICT_ORDER.index(vb):
            problems.append(f"{a['day']} ({va}) is ranked above {b['day']} ({vb})")
        elif va == vb and sa is not None and sb is not None and sb - sa > NEAR_TIE:
            problems.append(f"{a['day']} ({sa}) is ranked above {b['day']} ({sb}), more than a near-tie apart")

    return problems
