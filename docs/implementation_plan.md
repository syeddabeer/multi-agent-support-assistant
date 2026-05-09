# Implementation plan

A four-to-six hour budget with the following ordering. Each phase shipped a
runnable artifact before the next phase started.

## Phase 1 — Skeleton (45 min)

- `pyproject.toml`, `.env.example`, `.gitignore`
- `docker-compose.yml` for Postgres + Pagila init scripts
- `scripts/load_pagila.sh` to fetch Pagila SQL from upstream
- Alembic config + two migrations:
  - `001_streaming_available` — boolean column with default + a deterministic
    quarter-of-films flag flip so demo queries return mixed rows.
  - `002_streaming_subscription` — table + enum status + 4 seed rows.

Acceptance: `docker compose up && alembic upgrade head` runs cleanly and the
new schema is present in `\d`.

## Phase 2 — Core types and infra (45 min)

- `app/config.py` — Pydantic settings reader.
- `app/db.py` — SQLAlchemy engine and `session_scope()` context manager.
- `app/logging_config.py` — JSON formatter + `ContextVar` for conversation id.
- `app/schemas.py` — every Pydantic model the agents and tools use, with
  `Intent` / `AgentName` / `NextAction` / `GuardrailVerdict` enums.

Acceptance: import the package without errors; `Settings()` reads `.env`.

## Phase 3 — Tools and KB (60 min)

- `app/tools/registry.py` — `Tool` dataclass with MCP-ready metadata, central
  `_REGISTRY`, structured logging on every invoke.
- One module per tool: `film_catalog`, `subscription`, `rental_history`, `kb`,
  `handoff`. All but `handoff` and `kb` use parameterized SQL.
- `app/kb/*.md` — five short markdown articles covering the topics the eval
  cases will hit.

Acceptance: `python -c "from app.tools import TOOLS; print(list(TOOLS))"`
returns the five expected names; each `mcp_metadata()` round-trips cleanly.

## Phase 4 — LLM client (20 min)

- `app/llm.py` — `complete_text` and `complete_structured` over the OpenAI
  SDK, retried with `tenacity` on transient errors, with a one-shot
  schema-repair loop when JSON validation fails.

Acceptance: a tiny smoke script can ask for a `TriageDecision` and get one back.

## Phase 5 — Agents (60 min)

- `SpecialistAgent` base + 5 specialists. Each is small and only knows about
  its own tool(s).
- `TriageAgent` calls the LLM with a strict `TriageDecision` schema and falls
  back to regex heuristics if the LLM call fails.

Acceptance: a manual `Orchestrator` smoke test routes the seven required
prompts to the right agent.

## Phase 6 — Guardrails and orchestrator (45 min)

- Input guardrails (prompt-injection + sensitive-mutation) and output
  guardrails (PII, prompt-leak, certainty hedges).
- `Orchestrator` glues input gate → triage → specialist → output review.
- `app/main.py` — FastAPI app with lifespan that builds the orchestrator once.

Acceptance: `POST /agent/respond` returns the documented JSON shape for each
of the seven required prompts.

## Phase 7 — MCP server (30 min)

- `mcp_server/server.py` — stdio MCP server exposing the four read tools by
  reading their schemas straight off the in-process registry.

Acceptance: `python -m mcp_server.server` starts; an MCP client can list and
call the exposed tools.

## Phase 8 — Tests and evals (45 min)

- `tests/conftest.py` — fixtures that swap the tool handlers and the LLM call
  for deterministic fakes so the suite runs without Postgres or an API key.
- `tests/test_routing.py`, `test_guardrails.py`, `test_tools.py`,
  `test_api.py` — 20 tests covering the eight required scenarios plus a few
  extras (validation errors, citations, MCP metadata shape).
- `evals/cases.json` — 12 cases with input, expected intent/agent/tools,
  must-include / must-not-include terms, safety behavior.
- `evals/runner.py` — replays each case against the orchestrator. Defaults
  to offline (fakes); `--live` hits real DB + OpenAI.

Acceptance: `pytest -q` is green; `python -m evals.runner` is 12/12.

## Phase 9 — Docs (20 min)

- `README.md` — quick start, layout, eval and MCP commands.
- `docs/design.md` — architecture, agents, tools, MCP, guardrails, tradeoffs.
- `docs/implementation_plan.md` — this file.
- `docs/ai_usage.md` — which AI tools were used and what was reviewed.

## Assumptions

- Reviewer can run Docker locally; if not, a manual `psql` restore section
  could be added.
- "GPT 5.4 mini or nano" in the brief is read as "any current mini/nano model";
  the default is `gpt-4o-mini`, configurable via `OPENAI_MODEL`.
- The "streaming_available" flag for existing Pagila films is fictional, so the
  migration sets a deterministic 25% slice to TRUE.
- KB search is intentionally simple (token overlap). A retriever swap is a
  drop-in change.

## Known limitations

- No streaming responses — the brief lists this only as a bonus.
- No Langfuse / OpenTelemetry export — only structured JSON logs.
- No Docker image for the app itself; only the database is containerized.
- The MCP server depends on the `mcp` Python package being installed; in
  environments where it is unavailable, in-process tools still work.
- Eval runner does not measure or log token cost; trivial to add but not
  scored.

## Testing approach

- Unit-level coverage of guardrails and tools (`test_guardrails.py`,
  `test_tools.py`).
- Behavior tests of the orchestrator using a fake LLM and fake DB
  (`test_routing.py`).
- API contract test (`test_api.py`) confirms the documented JSON shape for the
  canonical request.
- Eval suite (`evals/runner.py`) runs the same cases reviewers would manually
  poke at, with strict must-include / must-not-include checks.
