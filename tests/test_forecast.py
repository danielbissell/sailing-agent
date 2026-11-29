import copy

import pytest

from sailing.forecast import fetch_day, get_forecast, parse_day, to_compass
from tests.conftest import load_fixture


# --- parse_day: reshaping and the daylight filter ---------------------------

def test_parse_day_keeps_only_daylight_hours():
    day = parse_day(load_fixture("2026-12-05"), "2026-12-05")
    times = [h["time"] for h in day["hours"]]
    # Sunrise 07:41, sunset 16:18: 07:00 starts before sunrise, 17:00 after sunset.
    assert times == ["08:00", "09:00", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00", "16:00"]
    assert (day["sunrise"], day["sunset"]) == ("07:41", "16:18")


def test_parse_day_renames_fields_with_units():
    hour = parse_day(load_fixture("2026-12-05"), "2026-12-05")["hours"][0]
    assert set(hour) == {"time", "wind_kt", "gust_kt", "wind_dir_deg", "temp_f",
                         "rain_prob_pct", "rain_in", "cloud_pct"}


def test_parse_day_raises_on_missing_value():
    payload = copy.deepcopy(load_fixture("2026-12-05"))
    noon = payload["hourly"]["time"].index("2026-12-05T12:00")
    payload["hourly"]["wind_speed_10m"][noon] = None
    with pytest.raises(ValueError, match="wind_speed_10m"):
        parse_day(payload, "2026-12-05")


def test_parse_day_raises_on_date_not_in_payload():
    with pytest.raises(ValueError):
        parse_day(load_fixture("2026-12-05"), "2026-12-06")


# --- to_compass -------------------------------------------------------------

@pytest.mark.parametrize("deg, point", [
    (0, "N"), (11, "N"), (12, "NNE"), (90, "E"), (160, "SSE"),
    (180, "S"), (270, "W"), (349, "N"), (355, "N"), (360, "N"),
])
def test_to_compass(deg, point):
    assert to_compass(deg) == point


# --- get_forecast: the LLM's view -------------------------------------------

def test_get_forecast_lead_days_and_rounding(use_fixtures):
    f = get_forecast("2026-12-05", "2026-11-28")
    assert f["lead_days"] == 7
    hour = f["hours"][0]
    assert isinstance(hour["wind_kt"], int) and isinstance(hour["temp_f"], int)
    assert "wind_dir_deg" not in hour  # the LLM sees a compass point, not degrees


def test_get_forecast_calm_follows_the_rounded_speed(use_fixtures):
    hours = get_forecast("2026-11-29", "2026-11-28")["hours"]
    for h in hours:
        # Same rounded speed, same kind of label: under 3 kt is calm, 3 kt and up has a direction.
        assert (h["wind_dir"] == "calm") == (h["wind_kt"] < 3)


def test_scoring_view_is_unrounded(use_fixtures):
    hour = fetch_day("2026-11-29")["hours"][0]
    assert hour["wind_kt"] == 3.2 and hour["wind_dir_deg"] == 359


def test_live_api_is_blocked_in_tests():
    with pytest.raises(RuntimeError, match="live API"):
        fetch_day("2026-12-05")
