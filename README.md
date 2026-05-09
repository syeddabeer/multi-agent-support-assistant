# pagila-support — Multi-Agent AI Support Assistant

A small FastAPI service that routes customer support messages to specialist agents,
calls typed tools (most backed by the Pagila sample database), applies input and
output guardrails, and returns structured JSON. The same tools are also exposed
through a local MCP server (`pagila-support-mcp`).

## Quick start

```bash
# 1. Set up the database (runs once — downloads Pagila SQL files into ./scripts)
./scripts/load_pagila.sh
docker compose up -d

# 2. Set up Python
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 3. Configure
cp .env.example .env
# Edit .env to set OPENAI_API_KEY (any mini/nano OpenAI model works).

# 4. Apply our two migrations on top of Pagila
alembic upgrade head

# 5. Run
uvicorn app.main:app --reload
```

Then:

```bash
curl -s localhost:8000/agent/respond \
  -H 'content-type: application/json' \
  -d '{"customer_id": 1, "conversation_id": "conv_001", "message": "Is Alien available for streaming?"}'
```

(Pipe to `| jq` if you have it installed for pretty output.)

## Tests and evals

```bash
pytest -q                    # unit + behavior tests (no DB / no API key needed)
python -m evals.runner       # 12-case eval suite, offline by default
python -m evals.runner --live  # against the real DB + OpenAI
```

## MCP server

The `pagila-support-mcp` server exposes four database- and KB-backed tools over
stdio. Run it with:

```bash
python -m mcp_server.server
```

It reads the same tool registry the agents use, so an MCP client gets the
identical Pydantic-validated input/output schemas.

## Layout

```
app/
  agents/          TriageAgent + 5 specialists, plus a small SpecialistAgent base
  tools/           Typed tool implementations + MCP-ready registry
  guardrails/      Input screening (prompt injection, sensitive mutations) +
                   output review (PII, prompt-leak, certainty hedges)
  kb/              Markdown KB (search_kb scans these)
  orchestrator.py  Wires guardrails -> triage -> specialist -> output review
  llm.py           OpenAI client with retry and one-shot structured-output repair
  main.py          FastAPI app exposing POST /agent/respond
alembic/           Two migrations applied on top of Pagila
mcp_server/        pagila-support-mcp (stdio MCP server)
tests/             pytest, all offline (LLM and DB are stubbed)
evals/             12 cases + runner.py
docs/              design.md, implementation_plan.md, ai_usage.md
```

See [docs/design.md](docs/design.md) for architecture details, the routing flow,
the MCP-readiness story, and the tradeoffs that fell out of the four-hour budget.
