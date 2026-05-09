# AI tool usage

I used Claude Code as a pair-programmer throughout this assignment. The
breakdown of where it helped vs. where I steered or rewrote:

## What Claude Code did well

- **Scaffolding.** Initial `pyproject.toml`, `docker-compose.yml`, Alembic
  config, and the `Tool` dataclass shape were generated quickly from a written
  outline I gave it.
- **SQL drafts.** The first cuts of the catalog and rental-history queries
  came from Claude. I read both, fixed the rental-history join (it had
  forgotten the inventory hop), and added the `to_char` conversions so the
  Pydantic models could parse rentals as ISO strings without a custom
  serializer.
- **Test fixtures.** The `conftest.py` fakes pattern (swap `handler` on each
  registered `Tool`) was its idea after I rejected an earlier draft that
  monkey-patched the modules. The frozen-dataclass change to make that work
  was a follow-up I caught when the tests failed.
- **Boilerplate Pydantic models.** `schemas.py` enums and request/response
  models — fast to generate, easy to review.

## What I rewrote or pushed back on

- **First triage prompt** was a 40-line "system prompt" with chain-of-thought
  instructions. Replaced it with a tighter spec that just lists intents and
  asks for a JSON object — the structured-output schema does the heavy lifting.
- **Initial guardrails** were going to be an LLM judge. I switched to regex so
  guardrail outcomes are deterministic and testable. Left an `LLMJudge` slot
  in the design doc as a follow-up.
- **First MCP server draft** reimplemented the tool envelopes. Refactored to
  read straight off the in-process registry so the schemas can never drift.
- **Logging.** First version used `extra={"args": …}` which collides with
  `LogRecord.args`. I caught this when tests failed with a `KeyError` in
  `logging.makeRecord` and renamed to `tool_args`.
- **Triage import path.** I noticed the orchestrator's monkey-patched LLM
  wasn't taking effect because `triage.py` did `from app.llm import
  complete_structured` — Python binds that name in the module at import time,
  so the test fakes never reached it. Switched to `from app import llm as
  llm_mod` and call through the module reference. (This is the kind of bug
  you only catch when you actually run the tests, which is why I ran them.)

## What I reviewed line-by-line

- All SQL.
- The two Alembic migrations (especially the seed inserts and the enum
  creation).
- Both guardrail regex sets.
- The full orchestrator flow (about 150 lines).
- The MCP server.
- The eval runner — particularly the offline mode setup so it stays in sync
  with `tests/conftest.py`.

## Verification

- `pytest -q` — 20/20 passing.
- `python -m evals.runner` — 12/12 passing (offline mode).
- Manually walked through every required prompt in the brief and confirmed the
  expected agent/tool/term combinations.

## What I would have asked Claude to do differently next time

- Push for a token-cost log line on every LLM call up front instead of
  treating it as a bonus. Two extra lines in `complete_text` /
  `complete_structured`.
- Generate the `evals/cases.json` schema from a Pydantic model instead of
  hand-keying the JSON, so the runner could validate the file at load time.
