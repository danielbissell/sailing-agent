# Sailing Agent

A small AI agent for learning agentic patterns. It answers one question: "Which day this weekend is best for sailing?" It ranks the weekend days left (Fri–Sun, or fewer if asked during the weekend) for sailing a keelboat on Elliott Bay, Seattle (47.60, -122.36), and gives a short hourly story for each day. It only answers. It takes no actions.

The design is in `DESIGN.md`. Check it before changing the architecture.

## Principle

Code decides pass/fail and the score. The LLM ranks, explains trade-offs and tells the hourly story. The LLM never overrides a verdict.

## Layout (planned)

- `sailing/`: Python logic.
  - `dates.py`: `get_weekend_dates(as_of)`.
  - `forecast.py`: `get_forecast(date, as_of)` against Open-Meteo.
  - `scoring.py`: `score_day(date)`, plain Python, reads `config/sailing.json`.
  - `agent_loop.py`: copied from `~/Projects/running-coach-infra/coach/agent_loop.py` (Tool, run_agent, tool-call cap, trace, output_schema).
  - `agent.py`: wires the three tools into the loop, then runs the verdict check.
  - `check.py`: confirms the final answer's verdicts, windows and weekend label match `score_day`.
- `config/sailing.json`: hard limits, soft-score weights and verdict margins.
- `tests/`: pytest, with saved forecast JSON in `tests/fixtures/`.
- `infra/`: AWS CDK app in TypeScript (step 4).

## Data

- **Location:** Elliott Bay, lat 47.60, lon -122.36. Timezone `America/Los_Angeles`.
- **Forecast:** Open-Meteo, free, no API key, one call with `models=best_match`. It uses HRRR within ~48 hours and GFS beyond, on its own. Don't call HRRR directly.
- **Which days:** what's left of the weekend. Mon–Thu and Fri: Fri–Sun. Sat: Sat–Sun. Sun: Sunday only.
- **Confidence:** each forecast carries `lead_days = date − as_of`. 4+ days is an outlook, 0–3 days is a plan.
- **Hours:** each hour starting at or after sunrise and before sunset.
- **Units:** US units everywhere. Wind in knots, temperature in °F, rain in inches. Ask Open-Meteo for these units directly; don't convert in our code. Put the unit in field names: `wind_kt`, `gust_kt`, `temp_f`, `rain_in`, `rain_prob_pct`, `cloud_pct`.
- **Two views:** the LLM gets rounded values and compass directions (`wind_dir: "SSE"`, or `"calm"` below 3 kt). `score_day` uses the unrounded values, so rounding never crosses a limit.
- **Times:** local time. Dates are ISO (`2026-12-05`), hours are `HH:MM`.

## as_of

Every step works from one `as_of` date passed through the agent, never its own clock. The live run defaults it to today; tests and replays pass a fixed date.
- Only the entry point picks `as_of`, using today in `America/Los_Angeles` (Lambda runs on UTC). No other function reads the clock.
- The LLM never passes `as_of`. Code binds it into the tools, so the LLM calls `get_weekend_dates()`, `get_forecast(date)` and `score_day(date)`.

## Agent

- Hand-written loop on the Claude Messages API (no framework), model `claude-haiku-5-5`.
- Anthropic API key from the `ANTHROPIC_API_KEY` env var locally, from Secrets Manager in Lambda. No Bedrock (the AWS account has no model access yet).
- Three tools: `get_weekend_dates`, `get_forecast`, `score_day`. Final answer uses `output_schema`, so it is always valid JSON.
- Read the trace after each run to see what the agent did.

## AWS (step 4)

- One Python Lambda, invoked on demand, returning the JSON. Small CDK stack in TypeScript.
- Profile `coach`, region `us-west-2`, account already bootstrapped for CDK.
- Before any `cdk deploy` or any write to AWS, show the diff and ask for confirmation.

## Testing

- Run: `.venv/bin/pytest -q` from the repo root (setup: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`).
- Tests use saved forecast JSON fixtures and a fixed `as_of` date. Never hit the live API in tests: `tests/conftest.py` blocks the network for every test.
- Hand-made days come from `make_day()` in `tests/test_scoring.py`: a warm, dry 12 kt summer day you override hour by hour.
- `score_day` must be testable without the network: it takes forecast data, not a URL.
- Run the Python tests (and `npm run build` in `infra/`) before any deploy.

## Secrets

- Never print, copy or commit the Anthropic API key. Never put it in the repo, fixtures or chat.
- `.gitignore` covers `.venv/`, `cdk.out/`, `node_modules/`, `.env` and key files.

## Working style

- Build in small pieces. Explain each one, show the result, then pause at a checkpoint before the next.
- Ask before commits, pushes and deploys.
- Keep it simple enough to explain in an interview.

## Current state

- Built: step 1. `sailing/forecast.py` (`get_forecast`, `fetch_day`, `parse_day`, `to_compass`) works live. Raw fixtures in `tests/fixtures/`: `openmeteo_2026-12-05.json` (dry, cold, light wind, lead 7) and `openmeteo_2026-11-29.json` (rain 10:00–13:00 splits the day, near-calm, lead 1).
- Built: step 2. `config/sailing.json` (6 kt floor, comfort 1 at 8–14 kt), `sailing/scoring.py` (`score_hours`, `score_day`), "calm" below 3 kt in `forecast.py`. 48 tests pass.
- In progress: step 3. `sailing/dates.py`, `sailing/agent_loop.py` (copied unchanged from the running coach) and `sailing/agent.py` written; 62 tests pass. First live run 2026-12-02 (as_of 2026-12-02): 7 tool calls in 3 model calls, ~$0.002, every verdict matched `score_day`.
- Done 2026-12-02: plain-language prompt (no scores or internal words), `"unknown"` verdict and `"can't tell"` weekend, `sailing/check.py` checks the answer against `score_day` after the loop. Live runs passed for as_of 2026-12-02 (no go), 2026-09-02 (marginal) and 2026-07-11 (can't tell). 79 tests pass.
- Done 2026-12-02: clear errors when Open-Meteo can't serve a date or can't be reached; "every claim from a tool result" in the prompt; thinking summaries in the trace.
- Done 2026-12-03: step 4. `sailing/handler.py` (Lambda entry point; key from Secrets Manager), `scripts/build_lambda.sh` (arm64 wheels, no Docker), `infra/` CDK app (`SailingAgentStack` in us-west-2: secret `sailing-agent/anthropic-api-key`, Lambda Python 3.14 arm64, one-month logs). `cdk.json` runs the build script before every synth. Deployed and invoked live with as_of 2026-12-03: the check passed. 93 tests pass.
- Next: prompt nits (lead-time warning only at 4+ days; no invented reasons in near-tie headlines), decide `best_window` on no-go days, live progress output, a clear missing-key message. Later: Bedrock as a setting, API Gateway.
