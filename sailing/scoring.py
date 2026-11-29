"""score_day: code decides pass/fail, the verdict and the score. No LLM here.

Checks run in this order:
  1. Rain: a window passes only if every hour in it is dry.
  2. Wind and gusts: checked only inside the dry windows.
  3. Soft score: ranks the windows (and days) that pass.

score_hours() does all the work on a list of hourly rows, so tests can run it
on fixtures. score_day() only fetches the forecast and calls it.
"""
import json
from pathlib import Path

from sailing.forecast import fetch_day

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "sailing.json"


def load_config(path: Path = CONFIG_PATH) -> dict:
    return json.loads(path.read_text())


def score_day(date: str) -> dict:
    """The tool the LLM calls: verdict, score, best window and reasons for one day."""
    day = fetch_day(date)
    return {"date": date, **score_hours(day["hours"], load_config())}


def score_hours(hours: list[dict], config: dict) -> dict:
    n = config["window_hours"]
    # Every run of n consecutive daylight hours, e.g. 08–10, 09–11, ...
    windows = [hours[i:i + n] for i in range(len(hours) - n + 1)]

    # 1. Rain matters most.
    dry = [w for w in windows if all(is_dry(h, config) for h in w)]
    if not dry:
        dry_hours = [h["time"] for h in hours if is_dry(h, config)]
        why = f"dry hours only at {', '.join(dry_hours)}" if dry_hours else "rain all day"
        return _result("no go", 0.0, None, [f"no {n}-hour dry stretch ({why})"])

    # 2. Wind and gusts, only inside dry windows.
    passing = [w for w in dry if all(wind_ok(h, config) for h in w)]
    if not passing:
        # Still score the best dry window, so a dry calm day ranks above a wet day.
        least_bad = max(dry, key=lambda w: window_score(w, config))
        return _result("no go", window_score(least_bad, config), least_bad,
                       ["dry, but wind fails in every dry window:"] + wind_problems(least_bad, config))

    # 3. Best window: prefer one that isn't near a limit, then the highest score.
    best = max(passing, key=lambda w: (not near_limits(w, config), window_score(w, config)))
    near = near_limits(best, config)
    verdict = "marginal" if near else "go"
    return _result(verdict, window_score(best, config), best, near or ["all limits clear"])


# --- hard limits -----------------------------------------------------------

def is_dry(h: dict, c: dict) -> bool:
    return h["rain_prob_pct"] <= c["rain"]["prob_max"] and h["rain_in"] <= c["rain"]["amount_in_max"]


def wind_ok(h: dict, c: dict) -> bool:
    return c["wind_kt"]["min"] <= h["wind_kt"] <= c["wind_kt"]["max"] and h["gust_kt"] <= c["gust_kt_max"]


def wind_problems(w: list[dict], c: dict) -> list[str]:
    """Why a window fails on wind, in words."""
    winds, gust = [h["wind_kt"] for h in w], max(h["gust_kt"] for h in w)
    problems = []
    if min(winds) < c["wind_kt"]["min"]:
        problems.append(f"wind down to {min(winds):.1f} kt (floor {c['wind_kt']['min']})")
    if max(winds) > c["wind_kt"]["max"]:
        problems.append(f"wind up to {max(winds):.1f} kt (max {c['wind_kt']['max']})")
    if gust > c["gust_kt_max"]:
        problems.append(f"gusts to {gust:.1f} kt (max {c['gust_kt_max']})")
    return problems


def near_limits(w: list[dict], c: dict) -> list[str]:
    """Reasons a passing window is close to a limit. Empty list means 'go'."""
    m = c["marginal_within"]
    winds = [h["wind_kt"] for h in w]
    gust = max(h["gust_kt"] for h in w)
    prob = max(h["rain_prob_pct"] for h in w)
    near = []
    if min(winds) < c["wind_kt"]["min"] + m["wind_kt"]:
        near.append(f"wind down to {min(winds):.1f} kt, near the {c['wind_kt']['min']} kt floor")
    if max(winds) > c["wind_kt"]["max"] - m["wind_kt"]:
        near.append(f"wind up to {max(winds):.1f} kt, near the {c['wind_kt']['max']} kt max")
    if gust > c["gust_kt_max"] - m["gust_kt"]:
        near.append(f"gusts to {gust:.1f} kt, near the {c['gust_kt_max']} kt max")
    if prob > c["rain"]["prob_max"] - m["rain_prob_pct"]:
        near.append(f"rain chance up to {prob}%, near the {c['rain']['prob_max']}% max")
    return near


# --- soft score ------------------------------------------------------------

def window_score(w: list[dict], c: dict) -> float:
    return sum(hour_score(h, c) for h in w) / len(w)


def hour_score(h: dict, c: dict) -> float:
    s = c["score"]
    t, k = s["warmth_f"], s["wind_comfort_kt"]
    warmth = ramp(h["temp_f"], t["zero"], t["full"])
    # Trapezoid: rises 6→8 kt, flat at 1 from 8 to 14 kt, falls 14→20 kt.
    comfort = min(ramp(h["wind_kt"], k["zero_low"], k["full_low"]),
                  1 - ramp(h["wind_kt"], k["full_high"], k["zero_high"]))
    return s["weights"]["warmth"] * warmth + s["weights"]["wind_comfort"] * comfort


def ramp(x: float, lo: float, hi: float) -> float:
    """0 at or below lo, 1 at or above hi, a straight line in between."""
    return min(1.0, max(0.0, (x - lo) / (hi - lo)))


# --- output ----------------------------------------------------------------

def _result(verdict: str, score: float, w: list[dict] | None, reasons: list[str]) -> dict:
    out = {"verdict": verdict, "score": round(score, 2),
           "best_window": _label(w) if w else None, "reasons": reasons}
    if w:
        # What was scored, so the LLM (and later, feedback) can see the inputs.
        out["window"] = {
            "wind_kt": [round(min(h["wind_kt"] for h in w)), round(max(h["wind_kt"] for h in w))],
            "gust_kt_max": round(max(h["gust_kt"] for h in w)),
            "temp_f": [round(min(h["temp_f"] for h in w)), round(max(h["temp_f"] for h in w))],
            "rain_prob_pct_max": max(h["rain_prob_pct"] for h in w),
        }
    return out


def _label(w: list[dict]) -> str:
    """['11:00', '12:00'] -> '11:00–13:00' (the window ends when the last hour ends)."""
    end_hour = int(w[-1]["time"][:2]) + 1
    return f"{w[0]['time']}–{end_hour:02d}:00"
