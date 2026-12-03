"""The sailing agent: the LLM drives, code is only reached through tools.

  main() picks as_of  ->  build_tools(as_of) binds it into 3 tools  ->  run_agent()
  The LLM decides which tool to call next, observes the result, and writes the
  final answer as JSON matching OUTPUT_SCHEMA.

Run:  .venv/bin/python -m sailing.agent              (as_of = today in Seattle)
      .venv/bin/python -m sailing.agent --as-of 2026-11-29
"""
import argparse
import json
from datetime import date as Date, datetime
from zoneinfo import ZoneInfo

import anthropic

from sailing.agent_loop import Tool, run_agent
from sailing.check import check_answer
from sailing.dates import get_weekend_dates
from sailing.forecast import get_forecast
from sailing.scoring import score_day

MODEL = "claude-haiku-5-5"
TIMEZONE = "America/Los_Angeles"
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Stable text only (no dates), so the prompt cache can reuse it.
SYSTEM = """You help one sailor decide which day this weekend is best for sailing a keelboat on Elliott Bay, Seattle.

How to work:
- Call get_weekend_dates first. It returns the days to rank (1 to 3 of Friday, Saturday, Sunday).
- For every one of those days, call score_day and get_forecast. You may call tools for several days at once.

Code decides; you explain:
- Copy each day's verdict and best_window exactly from score_day. Never change a verdict.
- If score_day fails for a day, that day's verdict is "unknown" and its best_window is null. Never guess a verdict. Don't retry a call that already failed with the same date.
- weekend: "good weekend" if any day is "go"; otherwise "marginal weekend" if any day is "marginal"; otherwise "can't tell" if every day is "unknown"; otherwise "not a good weekend".
- Rank by verdict (go, then marginal, then no go, then unknown), then by score, highest first. Only if two scores are within 0.05 may you swap them, and that day's summary must say why.
- Even on a bad weekend, rank every day and say in the headline which is least bad.

Write for the sailor, in plain words:
- The headline is one sentence: the best day and why, or on a bad weekend, the least bad day and why.
- Each summary is 1 to 3 short sentences telling the day's hourly story from get_forecast: when the wind fills in and dies, its speed and direction, when rain arrives, and the temperature. Say "calm" when the forecast does. Use plain times ("around 11"). For example: "Wind picks up around 11 at 12-15 kt from the south, dies off by 2. Rain arrives about 1, so go early. Around 50°F."
- Never mention scores, tool names, field names, or the words "lead_days", "outlook" or "plan". Those are for you, not the sailor.
- Every claim must come from the tool results. When you say why one day ranks above another, name a difference you can see in the data (for example, warmer, drier, more wind, a longer dry stretch). If the only difference is small, say so plainly ("only a degree warmer"). Never give a reason the data doesn't show.

How far ahead: lead_days is the number of days from today (0 is today, 1 is tomorrow). If it is 4 or more, end that day's summary with a short plain warning, such as "It's 4 days out, so the timing will likely change." If it is 3 or less, add nothing about reliability.

Use knots and °F. If a tool returns an error, say so in that day's summary and don't invent numbers."""

DATE_INPUT = {
    "type": "object",
    "properties": {"date": {"type": "string", "description": "YYYY-MM-DD, one of the dates from get_weekend_dates"}},
    "required": ["date"],
    "additionalProperties": False,
}
NO_INPUT = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "weekend": {"type": "string",
                    "enum": ["good weekend", "marginal weekend", "not a good weekend", "can't tell"]},
        "headline": {"type": "string"},
        "ranked": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "rank": {"type": "integer"},
                    "day": {"type": "string", "enum": ["Friday", "Saturday", "Sunday"]},
                    "date": {"type": "string", "format": "date"},
                    "verdict": {"type": "string", "enum": ["go", "marginal", "no go", "unknown"]},
                    "best_window": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                    "summary": {"type": "string"},
                },
                "required": ["rank", "day", "date", "verdict", "best_window", "summary"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["weekend", "headline", "ranked"],
    "additionalProperties": False,
}


def build_tools(as_of: str, scores: dict | None = None) -> list[Tool]:
    """as_of is fixed here by code. The LLM only ever passes a date.

    If scores is given, every successful score_day result is saved in it (date -> result),
    so the verdict check can compare the final answer with what code decided.
    """
    def scored(date):
        result = score_day(date)
        if scores is not None:
            scores[date] = result
        return result

    return [
        Tool("get_weekend_dates",
             "The weekend days to rank, starting from today. Call this first.",
             NO_INPUT, lambda: get_weekend_dates(as_of)),
        Tool("get_forecast",
             "Hourly sailing weather for one day, sunrise to sunset: wind, gusts, direction, temperature, "
             "rain chance and amount, cloud cover, plus lead_days. Use it to tell the hourly story.",
             DATE_INPUT, lambda date: get_forecast(date, as_of)),
        Tool("score_day",
             "The verdict (go, marginal, no go), score, best 2-hour window and reasons for one day. "
             "Computed by code from fixed limits. Copy the verdict and best_window exactly.",
             DATE_INPUT, scored),
    ]


def today_in_seattle() -> str:
    """Seattle's date, not the server's: Lambda runs on UTC."""
    return datetime.now(ZoneInfo(TIMEZONE)).date().isoformat()


def run(as_of: str | None = None, client=None):
    """The entry point. The only place that reads the clock.

    Returns (answer, result, problems). problems lists every way the answer
    disagrees with score_day; an empty list means the answer passed the check.
    """
    as_of = as_of or today_in_seattle()
    weekday = WEEKDAYS[Date.fromisoformat(as_of).weekday()]
    scores = {}  # filled in by the score_day tool as the LLM calls it
    result = run_agent(
        client or anthropic.Anthropic(),  # reads ANTHROPIC_API_KEY from the environment
        model=MODEL,
        system=SYSTEM,
        prompt=f"Today is {weekday}, {as_of}. Which day this weekend is best for sailing?",
        tools=build_tools(as_of, scores),
        max_tool_calls=10,  # 1 for dates + 3 forecasts + 3 scores = 7 at most
        output_schema=OUTPUT_SCHEMA,
        # Show a readable summary of the model's reasoning (not the raw chain of thought).
        thinking={"type": "adaptive", "display": "summarized"},
    )
    answer = json.loads(result.text)
    # After the loop: code checks the LLM's answer against what score_day decided.
    problems = check_answer(answer, get_weekend_dates(as_of)["days"], scores)
    return answer, result, problems


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Which day this weekend is best for sailing?")
    parser.add_argument("--as-of", help="YYYY-MM-DD (default: today in Seattle)")
    args = parser.parse_args()

    answer, result, problems = run(args.as_of)
    print("=== trace ===")
    for i, step in enumerate(result.trace, 1):
        status = "ok" if step["ok"] else f"ERROR {step['error']}"
        print(f"{i}. {step['tool']}({json.dumps(step['input'])}) -> {status}")
    print(f"\nmodel calls: {result.model_calls}, tokens in/out: {result.input_tokens}/{result.output_tokens}")
    print("\n=== thinking (summaries) ===")
    if not result.thinking:
        print("(the model didn't think on any call, or returned no summary)")
    for t in result.thinking:
        print(f"--- model call {t['call']} ---\n{t['text']}")
    print("\n=== answer ===")
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    print("\n=== check ===")
    if problems:
        print("FAILED: the answer disagrees with score_day:")
        for p in problems:
            print(f"- {p}")
        raise SystemExit(1)  # fail loudly: a non-zero exit code
    print("passed: every verdict, window and the weekend label match score_day")
