"""Hourly sailing weather for one day on Elliott Bay, from Open-Meteo.

Two views of the same data:
  fetch_day(date)            -> unrounded hourly rows, for score_day.
  get_forecast(date, as_of)  -> trimmed, rounded rows plus lead_days, for the LLM.

parse_day() does the reshaping and never touches the network, so tests
can run it on a saved JSON fixture.

Run live:  python -m sailing.forecast 2026-12-05 --as-of 2026-11-28
"""
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import date as Date
from functools import lru_cache

LAT, LON = 47.60, -122.36
TIMEZONE = "America/Los_Angeles"
URL = "https://api.open-meteo.com/v1/forecast"

# Open-Meteo variable -> our field name (the unit is in the name).
FIELDS = {
    "wind_speed_10m": "wind_kt",
    "wind_gusts_10m": "gust_kt",
    "wind_direction_10m": "wind_dir_deg",
    "temperature_2m": "temp_f",
    "precipitation_probability": "rain_prob_pct",
    "precipitation": "rain_in",
    "cloud_cover": "cloud_pct",
}

CALM_KT = 3  # below this, direction is noise: the LLM sees "calm"

COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def get_forecast(date: str, as_of: str) -> dict:
    """The LLM's view: daylight hours, rounded, direction as a compass point."""
    day = fetch_day(date)
    lead_days = (Date.fromisoformat(date) - Date.fromisoformat(as_of)).days
    hours = [{
        "time": h["time"],
        "wind_kt": round(h["wind_kt"]),
        "gust_kt": round(h["gust_kt"]),
        # Decide on the rounded speed the LLM sees, so "3 kt" never shows up as both calm and N.
        "wind_dir": "calm" if round(h["wind_kt"]) < CALM_KT else to_compass(h["wind_dir_deg"]),
        "temp_f": round(h["temp_f"]),
        "rain_prob_pct": h["rain_prob_pct"],
        "rain_in": round(h["rain_in"], 2),
        "cloud_pct": h["cloud_pct"],
    } for h in day["hours"]]
    return {"date": date, "lead_days": lead_days,
            "sunrise": day["sunrise"], "sunset": day["sunset"], "hours": hours}


def fetch_day(date: str) -> dict:
    """The scoring view: daylight hours with unrounded values."""
    return parse_day(_download(date), date)


@lru_cache(maxsize=None)
def _download(date: str) -> dict:
    """One API call per date per run. get_forecast and score_day share it."""
    Date.fromisoformat(date)  # fail fast on a bad date string
    params = {
        "latitude": LAT, "longitude": LON, "timezone": TIMEZONE,
        "models": "best_match",
        "hourly": ",".join(FIELDS),
        "daily": "sunrise,sunset",
        "wind_speed_unit": "kn",
        "temperature_unit": "fahrenheit",
        "precipitation_unit": "inch",
        "start_date": date, "end_date": date,
    }
    try:
        with urllib.request.urlopen(f"{URL}?{urllib.parse.urlencode(params)}", timeout=15) as resp:
            return json.load(resp)
    # Turn raw HTTP errors into messages the LLM can pass on to the sailor.
    except urllib.error.HTTPError as e:
        if e.code == 400:
            raise ValueError(f"Open-Meteo has no forecast for {date} ({_reason(e)}). "
                             f"It covers roughly the last 3 months to 16 days ahead.") from e
        raise ValueError(f"Open-Meteo returned an error for {date}: HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise ValueError(f"Couldn't reach Open-Meteo for {date}; the forecast service may be down. "
                         f"Try again later.") from e


def _reason(error) -> str:
    """Open-Meteo explains a rejected request as {"error": true, "reason": "..."}."""
    try:
        return json.load(error).get("reason") or "no reason given"
    except Exception:
        return "no reason given"


def parse_day(payload: dict, date: str) -> dict:
    """Turn Open-Meteo's parallel arrays into one row per daylight hour."""
    daily = payload["daily"]
    i = daily["time"].index(date)
    sunrise, sunset = daily["sunrise"][i], daily["sunset"][i]  # e.g. "2026-12-05T07:41"

    hourly = payload["hourly"]
    hours = []
    for n, stamp in enumerate(hourly["time"]):
        # Keep hours that start at or after sunrise and before sunset.
        # ISO strings in the same timezone compare correctly as text.
        if not (stamp.startswith(date) and sunrise <= stamp < sunset):
            continue
        row = {"time": stamp[11:16]}
        for api_name, our_name in FIELDS.items():
            value = hourly[api_name][n]
            if value is None:
                raise ValueError(f"forecast has no {api_name} for {stamp}")
            row[our_name] = value
        hours.append(row)

    if not hours:
        raise ValueError(f"no daylight hours in the forecast for {date}")
    return {"date": date, "sunrise": sunrise[11:16], "sunset": sunset[11:16], "hours": hours}


def to_compass(deg: float) -> str:
    """Wind direction in degrees (where it blows from) -> one of 16 compass points."""
    return COMPASS[int((deg % 360) / 22.5 + 0.5) % 16]


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Print the LLM view of one day's forecast.")
    parser.add_argument("date", help="YYYY-MM-DD")
    parser.add_argument("--as-of", required=True, help="YYYY-MM-DD")
    args = parser.parse_args()
    print(json.dumps(get_forecast(args.date, args.as_of), indent=2))
