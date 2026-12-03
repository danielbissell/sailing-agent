# Sailing Agent: Design

## Goal

Answer "Which day this weekend is best for sailing?" for a keelboat on Elliott Bay, Seattle (47.60, -122.36). Rank the weekend days left: the coming Friday, Saturday and Sunday, or fewer if asked during the weekend. For each day, give a short description of the sailing weather, for example:

> Wind picks up around 11 at 12–15 kt from the south, dies off by 2. Rain arrives about 1, so go early. Around 50°F.

The agent only answers. It takes no actions.

## Principle

**Code decides pass/fail and the score. The LLM ranks, explains trade-offs and tells the hourly story.**

Why: limits like "no rain" must be applied the same way every time and must be testable. The LLM is good at the part code is bad at: turning 12 rows of numbers into one readable sentence and weighing "warmer but windier" against "colder but calmer".

## Flow

```
as_of ──► get_weekend_dates ──► [Fri, Sat, Sun]
                                     │  for each day
                                     ├─► get_forecast(date, as_of) ──► hourly rows (sunrise→sunset), lead_days
                                     └─► score_day(date)     ──► verdict, score, best window, reasons
                                     ▼
                       LLM: rank, explain, write hourly story
                                     ▼
                         structured JSON (output_schema)
```

The agent loop is the hand-written one from the running coach (`Tool`, `run_agent`, tool-call cap, trace, `output_schema`), on the Claude Messages API with `claude-haiku-5-5` and an Anthropic API key.

Tool budget: 1 call for dates + 3 forecasts + 3 scores = 7. Set the cap at about 10.

## Tools

### 1. `get_weekend_dates(as_of)`

Returns the weekend days left from `as_of` (decision 3), each with its day name and ISO date. Every step works from this one `as_of`, never its own clock, so tests can replay a fixed week.

### 2. `get_forecast(date, as_of)`

Calls Open-Meteo (free, no key) once, with `models=best_match`. Returns hourly rows from sunrise to sunset.

**Source model.** `best_match` picks the best model for the place and time, and the fields are the same at any range. Checked live on 2026-11-28:
- Within ~48 hours it returns HRRR (NOAA, 3 km grid, new run every hour). It is good at local timing: when the wind fills in, when rain arrives.
- Past ~48 hours it returns GFS (NOAA global, ~13–25 km, every 6 hours). It is good for broad patterns, rough on hourly timing.
- Rain probability always comes from Open-Meteo's own blend.

We don't call HRRR directly. Past its range it returns nulls, and `best_match` already handles the switch.

**Confidence via `lead_days`.** `lead_days = date − as_of`. The agent uses it to frame each day:
- 4+ days: an **outlook** ("Saturday looks dry; timing will change").
- 0–3 days: a **plan** ("go out at 11, back by 2"). 0 means today.

So asking on Monday gives a rough look at the weekend, and asking Thursday or Friday gives a better one. The agent runs on demand only, with no schedule.

**Hours.** Include each hour that starts at or after sunrise and before sunset (in December, about 08:00–16:00).

**Fields:**

| field | unit | Open-Meteo variable |
|---|---|---|
| `time` | local `HH:MM` | `time` |
| `wind_kt` | knots | `wind_speed_10m` |
| `gust_kt` | knots | `wind_gusts_10m` |
| `wind_dir` | compass point (from), e.g. `SSE` | `wind_direction_10m` |
| `temp_f` | °F | `temperature_2m` |
| `rain_prob_pct` | % | `precipitation_probability` |
| `rain_in` | inches | `precipitation` |
| `cloud_pct` | % | `cloud_cover` |

Request params: `wind_speed_unit=kn`, `temperature_unit=fahrenheit`, `precipitation_unit=inch`, `timezone=America/Los_Angeles`, plus daily `sunrise` and `sunset`. No unit conversion in our code.

**Two views of the same data:**
- **For the LLM** (`get_forecast`): trimmed. Wind, gusts and temperature are rounded to whole numbers, rain to 2 decimals, and direction is a compass point. No API metadata. Example result:
  ```json
  { "date": "2026-12-05", "lead_days": 7, "sunrise": "07:41", "sunset": "16:18",
    "hours": [ { "time": "11:00", "wind_kt": 6, "gust_kt": 11, "wind_dir": "SSE", "temp_f": 43,
                 "rain_prob_pct": 20, "rain_in": 0.0, "cloud_pct": 100 } ] }
  ```
- **For scoring** (`score_day`): the unrounded values, so rounding never moves a value across a limit (19.6 kt must not become 20).

Both views come from one fetch per date, cached for the run.

**Notes from the live data:**
- Open-Meteo snaps 47.60, -122.36 to its nearest grid square (47.5628, -122.352, elevation 0, over water).
- Gusts can be slightly below wind speed (a model quirk), so code must not assume `gust_kt >= wind_kt`.
- Rain probability moves in steps (13, 20, 26), so it is updated less often than hourly.

**Alternatives considered:** NWS (api.weather.gov) has hourly data only to ~156 hours, so a Saturday `as_of` cannot see the next weekend. Its simple feed also lacks gusts and rain amount, and gives wind as text in mph. MET Norway is metric. Keyed APIs (OpenWeatherMap, etc.) add a secret to manage.

### 3. `score_day(date)`

Plain Python, no LLM. Reads `config/sailing.json`, applies the hard limits, finds the best window and returns:

```json
{ "date": "2026-12-05", "verdict": "go", "score": 0.62,
  "best_window": "11:00–13:00", "reasons": ["dry 10:00–15:00", "wind 12–14 kt", "52°F"] }
```

Internally it is split so the logic is testable on fixtures: a pure function `score_hours(hours, config)` does the work, and `score_day(date)` only fetches the forecast and calls it.

## Hard limits (`config/sailing.json`)

```json
{
  "rain": { "prob_max": 30, "amount_in_max": 0.01 },
  "wind_kt": { "min": 6, "max": 20 },
  "gust_kt_max": 25,
  "window_hours": 2,
  "marginal_within": { "wind_kt": 2, "gust_kt": 3, "rain_prob_pct": 10 },
  "score": {
    "weights": { "warmth": 0.65, "wind_comfort": 0.35 },
    "warmth_f": { "zero": 45, "full": 65 },
    "wind_comfort_kt": { "zero_low": 6, "full_low": 8, "full_high": 14, "zero_high": 20 }
  }
}
```

The wind minimum was 10 kt in the first draft. It is 6 kt because a warm, dry 8 kt day is a good day (decision 1).

Checks run in this order:

1. **Rain matters most.** If it's raining, I'm not going. A window passes only if every hour in it is dry (`rain_prob_pct <= 30` and `rain_in <= 0.01`). If there is no 2-hour dry stretch, the day is "no go".
2. **Wind and gusts**, checked only inside the dry windows: `wind_kt` between 6 and 20, `gust_kt <= 25`, for every hour in the window.
3. **Soft score** ranks the days that pass. The best window is the passing 2-hour window with the highest score.

## Soft score (weights in config)

```
score = 0.65 × warmth + 0.35 × wind_comfort
```

- **warmth:** 45°F scores 0, 65°F or warmer scores 1, linear in between.
- **wind_comfort:** 8–14 kt scores 1. It rises linearly from 0 at 6 kt to 1 at 8 kt, and falls linearly to 0 at 20 kt.

A window's score is the average over its hours. Preference: warm with light wind beats windy and cold.

## Verdicts (set by code)

**Day:**
- `go`: a window passes all hard limits.
- `marginal`: a window passes, but near a limit.
- `no go`: no window passes. A wet day is never better than `no go`.

**Weekend:**
- `good weekend`: at least one `go`.
- `marginal weekend`: no `go`, at least one `marginal`.
- `not a good weekend`: all `no go`.

Even on a bad weekend, still rank the days and say which is least bad.

**When code has no verdict (added 2026-12-02).** If `score_day` fails for a day (for example, Open-Meteo has no forecast for that date), the verdict is `unknown` and `best_window` is null. The weekend is `can't tell` only if every day is `unknown`. `unknown` ranks last. Why: the first run on a past date (2026-07-11) had every tool fail, and the schema forced a verdict, so the LLM invented "marginal".

**The verdict check (`sailing/check.py`).** After the loop, code compares the final answer with what `score_day` returned during the run: every day appears once with the right name, each verdict and `best_window` match exactly, the weekend label follows the rule, and the order follows verdict then score (near-ties within 0.05 may swap). Any mismatch is listed and the run fails (non-zero exit). The check doesn't judge the wording. This is the same idea as the running coach's constraint checker: the prompt asks, the code enforces.

## Output (structured JSON)

```json
{
  "weekend": "good weekend | marginal weekend | not a good weekend | can't tell",
  "headline": "...",
  "ranked": [
    { "rank": 1, "day": "Saturday", "date": "YYYY-MM-DD", "verdict": "go",
      "best_window": "11:00–13:00", "summary": "..." }
  ]
}
```

`weekend` and each `verdict` come from code. The LLM writes `headline`, `summary` and the order.

## Decisions (2026-11-28)

1. **Light wind is fine.** A warm, dry 8 kt day is a good sailing day. Settled 2026-11-29:
   - The hard floor is 6 kt (below that a keelboat barely moves). With the 2 kt margin, 6–8 kt is `marginal` and 8 kt or more is `go`.
   - `wind_comfort` is 1 from 8 to 14 kt.
   - Below 3 kt the LLM view shows `wind_dir: "calm"` instead of a compass point, because direction is noise in near-calm.
2. **"Near a limit" means `marginal`:** wind within 2 kt of a limit, gusts within 3 kt of 25, or rain probability within 10 points of 30. The margins live in config.
3. **Which days (changed 2026-11-29):** what's left of the weekend. Mon–Thu: the coming Fri, Sat, Sun. Friday: Fri, Sat, Sun. Saturday: Sat, Sun. Sunday: Sunday only. So the ranking can have 1 to 3 days. Today counts with all its daylight hours, including ones that have already passed (see Later: `as_of` with a time).
4. **The LLM drives; code is only reached through tools.** The pattern is a plain agent loop: the LLM calls a tool, observes the result, decides what to call next, and then writes the final answer. There is no orchestration code outside the tools. Verdicts and scores come from `score_day`. The LLM orders the days by verdict, then score, and may only break near-ties, saying why.
5. **Forecast source: Open-Meteo `best_match` only**, plus `lead_days` so the agent can say "outlook" or "plan". On demand only, no schedule. (See tool 2.)
6. **Who sets `as_of`.** Only the entry point (`agent.py`, later the Lambda handler). If no `as_of` is given, it uses today's date in `America/Los_Angeles`, never the server's date: Lambda runs on UTC, and a Friday evening in Seattle is already Saturday in UTC. Tests and replays pass a fixed date.
7. **The LLM never passes `as_of`.** Code binds it into the tools when it builds them for a run. The LLM sees `get_weekend_dates()` with no arguments and `get_forecast(date)` / `score_day(date)` with only a date. The prompt states the date so the LLM can say "this Saturday", but it cannot change the date the tools use.

## AWS (step 4)

- One Python Lambda, invoked on demand, returning the JSON.
- Anthropic API key in Secrets Manager; the Lambda reads it at cold start.
- Small CDK stack in TypeScript: the Lambda, the secret and its IAM read grant. Nothing else.
- Profile `coach`, region `us-west-2`. Show `cdk diff` and ask before any deploy.

## Test data

It's winter, so live data is almost always cold and "no go". Tests need data that also hits the "go" path:
- **Real summer days** from Open-Meteo's free historical forecast API, saved as fixtures. (Check whether it includes rain probability.)
- **Hand-made edge cases**, one rule each: warm/dry/12 kt (go), warm/dry/8 kt (light wind is fine), dry morning then rain at 1 pm (morning window), every other hour wet (no 2-hour dry stretch), 19 kt with gusts 23 (marginal), a single gust of 26 (fails).
- **Real December days**, to test "not a good weekend, here's the least bad day".

## Known limits

**Explaining near-ties.** On a calm weekend every day's wind comfort is 0, so warmth alone separates the days (a 0.01 difference for 1°F). `score_day` returns only the score, not what drove it, so the LLM can't see the real reason and tends to invent one ("more wind", "drier"). The thinking summaries showed this on 2026-12-02. A prompt rule ("every claim must come from the tool results") made the day summaries honest, but not the headline's reason. Real fixes, if it matters: have `score_day` return the parts of the score (warmth, wind comfort), or let the LLM reorder near-ties by its own reading of the data. Not done: it only affects the order of near-equal days, and the verdicts are right.

## Later (v2+, not now)

**User feedback.** A thumbs up/down on each day. Two ways to use it:
- (a) **Few-shot memory:** put the last ~10 rated days in the prompt so the LLM's ranking and wording reflect them. It still can't change a verdict.
- (b) **Tuning:** review the feedback now and then, and adjust `config/sailing.json` by hand. This keeps the rules explicit and testable, and fits "code decides".

Either way it needs storage and a way to click a thumb, so it breaks "it only answers" and waits for v2.

**`as_of` with a time.** Asked on Saturday at 3 pm, today's morning windows have already passed but still count. A fix: let `as_of` carry a time (`2026-12-05T15:00`) and drop today's hours before it. Still one value from the entry point, still replayable.

## Build order

1. `get_forecast` against the live API, no LLM. Look at the data together and save fixtures.
2. `score_day` plus config, with tests on fixtures.
3. Wire the tools into the agent loop and read the trace.
4. Lambda + CDK + Secrets Manager (show the diff before deploying).
