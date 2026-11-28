# Sailing Agent

A small AI agent for learning agentic patterns. It answers one question: "Which day this weekend is best for sailing?" It ranks the coming Friday, Saturday and Sunday for sailing a keelboat on Elliott Bay, Seattle (47.60, -122.36), and gives a short hourly story for each day. It only answers. It takes no actions.

The design is in `DESIGN.md`. Check it before changing the architecture.

## Principle

Code decides pass/fail and the score. The LLM ranks, explains trade-offs and tells the hourly story. The LLM never overrides a verdict.

## Layout (planned)

- `sailing/`: Python logic.
  - `dates.py`: `get_weekend_dates(as_of)`.
  - `forecast.py`: `get_forecast(date, as_of)` against Open-Meteo.
  - `scoring.py`: `score_day(date)`, plain Python, reads `config/sailing.json`.
  - `agent_loop.py`: copied from `~/Projects/running-coach-infra/coach/agent_loop.py` (Tool, run_agent, tool-call cap, trace, output_schema).
  - `agent.py`: wires the three tools into the loop.
- `config/sailing.json`: hard limits, soft-score weights and verdict margins.
- `tests/`: pytest, with saved forecast JSON in `tests/fixtures/`.
- `infra/`: AWS CDK app in TypeScript (step 4).

## Data

- **Location:** Elliott Bay, lat 47.60, lon -122.36. Timezone `America/Los_Angeles`.
- **Forecast:** Open-Meteo, free, no API key, one call with `models=best_match`. It uses HRRR within ~48 hours and GFS beyond, on its own. Don't call HRRR directly.
- **Confidence:** each forecast carries `lead_days = date − as_of`. 4+ days is an outlook, 1–3 days is a plan.
- **Hours:** each hour starting at or after sunrise and before sunset.
- **Units:** US units everywhere. Wind in knots, temperature in °F, rain in inches. Ask Open-Meteo for these units directly; don't convert in our code. Put the unit in field names: `wind_kt`, `gust_kt`, `temp_f`, `rain_in`, `rain_prob_pct`, `cloud_pct`.
- **Two views:** the LLM gets rounded values and compass directions (`wind_dir: "SSE"`). `score_day` uses the unrounded values, so rounding never crosses a limit.
- **Times:** local time. Dates are ISO (`2026-12-05`), hours are `HH:MM`.

## as_of

Every step works from one `as_of` date passed through the agent, never its own clock. The live run defaults it to today; tests and replays pass a fixed date. No function calls `date.today()` except the entry point.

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

- Tests use saved forecast JSON fixtures and a fixed `as_of` date. Never hit the live API in tests.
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
- Next: step 2, `score_day` plus `config/sailing.json`, with tests. Decide first: the light-wind floor, how light wind scores, and "calm" below ~3 kt.
