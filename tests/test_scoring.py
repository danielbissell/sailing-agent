"""score_hours on real fixtures and hand-made edge cases.

make_day() builds a nice summer day (66°F, dry, 12 kt) from 08:00 to 16:00.
Each test changes only the hours it cares about.
"""
import pytest

from sailing.forecast import parse_day
from sailing.scoring import _label, load_config, ramp, score_day, score_hours
from tests.conftest import load_fixture

CONFIG = load_config()


def make_day(overrides=None, **defaults):
    """Nine consecutive hours, 08:00–16:00. overrides = {"13:00": {"rain_in": 0.1}, ...}"""
    base = {"wind_kt": 12, "gust_kt": 15, "wind_dir_deg": 180, "temp_f": 66,
            "rain_prob_pct": 5, "rain_in": 0.0, "cloud_pct": 20, **defaults}
    hours = [{"time": f"{h:02d}:00", **base} for h in range(8, 17)]
    for h in hours:
        h.update((overrides or {}).get(h["time"], {}))
    return hours


def score(hours):
    return score_hours(hours, CONFIG)


# --- real fixtures ----------------------------------------------------------

def test_nov_29_dry_but_calm_is_no_go():
    hours = parse_day(load_fixture("2026-11-29"), "2026-11-29")["hours"]
    r = score(hours)
    assert r["verdict"] == "no go"
    assert r["best_window"] == "08:00–10:00"  # the only 2-hour dry stretch
    assert "floor 6" in r["reasons"][1]
    assert r["score"] > 0  # dry, so it still ranks above a wet day


def test_dec_5_light_wind_is_marginal():
    hours = parse_day(load_fixture("2026-12-05"), "2026-12-05")["hours"]
    r = score(hours)
    assert r["verdict"] == "marginal"
    assert r["best_window"] == "12:00–14:00"  # the only stretch at 6 kt or more
    assert "near the 6 kt floor" in r["reasons"][0]


def test_score_day_uses_the_fixture(use_fixtures):
    r = score_day("2026-12-05")
    assert r["date"] == "2026-12-05" and r["verdict"] == "marginal"


# --- the edge cases from DESIGN.md ------------------------------------------

def test_warm_dry_12_kt_is_go():
    r = score(make_day())
    assert r["verdict"] == "go" and r["score"] == 1.0
    assert r["reasons"] == ["all limits clear"]


def test_warm_dry_8_kt_is_go():
    # Decision 1: a warm, dry 8 kt day is a good day.
    r = score(make_day(wind_kt=8, gust_kt=11))
    assert r["verdict"] == "go" and r["score"] == 1.0


def test_rain_from_1pm_picks_a_morning_window():
    wet = {"rain_prob_pct": 80, "rain_in": 0.1}
    r = score(make_day({t: wet for t in ["13:00", "14:00", "15:00", "16:00"]}))
    assert r["verdict"] == "go"
    assert r["best_window"] < "12:00"  # starts in the morning and ends by 13:00


def test_no_two_dry_hours_in_a_row_is_no_go():
    wet = {"rain_prob_pct": 60, "rain_in": 0.05}
    r = score(make_day({t: wet for t in ["09:00", "11:00", "13:00", "15:00"]}))
    assert r["verdict"] == "no go" and r["score"] == 0.0
    assert r["best_window"] is None
    assert "dry hours only at 08:00, 10:00, 12:00, 14:00, 16:00" in r["reasons"][0]


def test_rain_all_day_is_no_go():
    r = score(make_day(rain_prob_pct=90, rain_in=0.2))
    assert r["verdict"] == "no go" and "rain all day" in r["reasons"][0]


def test_19_kt_with_gusts_23_is_marginal():
    r = score(make_day(wind_kt=19, gust_kt=23))
    assert r["verdict"] == "marginal"
    assert any("near the 20 kt max" in x for x in r["reasons"])
    assert any("near the 25 kt max" in x for x in r["reasons"])


def test_gust_26_all_day_fails():
    r = score(make_day(gust_kt=26))
    assert r["verdict"] == "no go"
    assert any("gusts to 26.0 kt" in x for x in r["reasons"])


def test_one_gusty_hour_is_avoided():
    r = score(make_day({"12:00": {"gust_kt": 26}}))
    assert r["verdict"] == "go"
    assert r["best_window"] not in ("11:00–13:00", "12:00–14:00")  # the two windows that include noon


# --- limits at their exact edges -------------------------------------------

@pytest.mark.parametrize("prob, rain_in, dry", [
    (30, 0.01, True),   # exactly at both limits: still dry
    (31, 0.0, False),
    (0, 0.011, False),
])
def test_rain_limits_at_the_edge(prob, rain_in, dry):
    r = score(make_day(rain_prob_pct=prob, rain_in=rain_in))
    assert (r["verdict"] != "no go") == dry


@pytest.mark.parametrize("wind, verdict", [
    (5.9, "no go"), (6.0, "marginal"), (7.9, "marginal"), (8.0, "go"),
    (18.0, "go"), (18.1, "marginal"), (20.0, "marginal"), (20.1, "no go"),
])
def test_wind_zones(wind, verdict):
    assert score(make_day(wind_kt=wind, gust_kt=wind + 2))["verdict"] == verdict


def test_rain_chance_over_20_is_marginal():
    assert score(make_day(rain_prob_pct=21))["verdict"] == "marginal"
    assert score(make_day(rain_prob_pct=20))["verdict"] == "go"


# --- choosing the best window -----------------------------------------------

def test_a_clean_window_beats_a_higher_scoring_marginal_one():
    # Morning: warmer but 7 kt (marginal, higher score). Afternoon: cooler, 10 kt (go).
    hours = make_day({t: {"temp_f": 70, "wind_kt": 7, "gust_kt": 9} for t in ["08:00", "09:00", "10:00", "11:00"]})
    for h in hours[4:]:
        h.update(temp_f=55, wind_kt=10, gust_kt=12)
    r = score(hours)
    assert r["verdict"] == "go"
    assert r["best_window"] >= "12:00"


def test_dry_calm_day_outranks_wet_day():
    calm = score(make_day(wind_kt=3, gust_kt=4, temp_f=55))
    wet = score(make_day(rain_prob_pct=90, rain_in=0.2))
    assert calm["verdict"] == wet["verdict"] == "no go"
    assert calm["score"] > wet["score"]


# --- small pieces -----------------------------------------------------------

def test_ramp():
    assert ramp(45, 45, 65) == 0 and ramp(55, 45, 65) == 0.5 and ramp(80, 45, 65) == 1


def test_label():
    assert _label([{"time": "15:00"}, {"time": "16:00"}]) == "15:00–17:00"


def test_output_includes_the_scored_inputs():
    w = score(make_day())["window"]
    assert w == {"wind_kt": [12, 12], "gust_kt_max": 15, "temp_f": [66, 66], "rain_prob_pct_max": 5}


# --- config stays consistent ------------------------------------------------

def test_comfort_curve_matches_wind_limits():
    k = CONFIG["score"]["wind_comfort_kt"]
    assert k["zero_low"] == CONFIG["wind_kt"]["min"]
    assert k["zero_high"] == CONFIG["wind_kt"]["max"]


def test_weights_sum_to_one():
    assert sum(CONFIG["score"]["weights"].values()) == pytest.approx(1.0)
