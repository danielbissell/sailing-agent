"""Offline checks on the agent wiring. No LLM and no network here."""
from sailing.agent import OUTPUT_SCHEMA, build_tools
from sailing.check import VERDICT_ORDER, weekend_label


def tools_by_name(as_of="2026-11-29"):
    return {t.name: t for t in build_tools(as_of)}


def test_three_tools():
    assert set(tools_by_name()) == {"get_weekend_dates", "get_forecast", "score_day"}


def test_the_llm_never_passes_as_of():
    tools = tools_by_name()
    assert tools["get_weekend_dates"].input_schema["properties"] == {}
    for name in ("get_forecast", "score_day"):
        assert list(tools[name].input_schema["properties"]) == ["date"]


def test_as_of_is_bound_by_code(use_fixtures):
    tools = tools_by_name("2026-11-29")
    assert tools["get_weekend_dates"].fn()["as_of"] == "2026-11-29"
    assert tools["get_forecast"].fn(date="2026-12-05")["lead_days"] == 6


def test_score_day_tool_returns_a_verdict(use_fixtures):
    assert tools_by_name()["score_day"].fn(date="2026-12-05")["verdict"] == "marginal"


def test_score_day_results_are_recorded_for_the_check(use_fixtures):
    scores = {}
    tools = {t.name: t for t in build_tools("2026-11-29", scores)}
    tools["score_day"].fn(date="2026-12-05")
    assert scores["2026-12-05"]["verdict"] == "marginal"


def test_a_failed_score_day_is_not_recorded():
    scores = {}  # no fixtures: the network block makes score_day fail
    tools = {t.name: t for t in build_tools("2026-11-29", scores)}
    try:
        tools["score_day"].fn(date="2026-12-05")
    except RuntimeError:
        pass
    assert scores == {}  # so the check expects "unknown" for that day


def test_tool_definitions_are_strict():
    for tool in build_tools("2026-11-29"):
        d = tool.definition()
        assert d["strict"] is True and d["input_schema"]["additionalProperties"] is False


def test_output_schema_matches_the_check():
    # The schema's allowed values and the check's rules must stay in sync.
    item = OUTPUT_SCHEMA["properties"]["ranked"]["items"]["properties"]
    assert item["verdict"]["enum"] == VERDICT_ORDER
    labels = {weekend_label(v) for v in (["go"], ["marginal"], ["no go"], ["unknown"])}
    assert set(OUTPUT_SCHEMA["properties"]["weekend"]["enum"]) == labels
