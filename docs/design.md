# Design

## Goals and shape

The brief asks for a routed multi-agent FastAPI service that uses typed tools
over a Pagila database, applies guardrails, and returns structured JSON. The
implementation favors a **clean custom workflow** over a heavyweight framework:
each agent is a small Python class, the orchestrator is ~150 lines of
straight-line code, and there is no single mega-prompt.

## Request flow

```
POST /agent/respond
        │
        ▼
┌────────────────────────────────────────────────────────────────┐
│ Orchestrator                                                  │
│                                                               │
│  1. screen_input          (regex guardrails)                  │
│      ├─ prompt_injection  → refuse + BLOCK verdict            │
│      └─ sensitive_mutation→ HumanHandoffAgent                 │
│                                                               │
│  2. TriageAgent.classify  (LLM, structured output)            │
│      ├─ confidence ≥ 0.5 → SpecialistAgent.handle             │
│      └─ confidence < 0.5 → fall back to KnowledgeAgent        │
│                                                               │
│  3. SpecialistAgent.handle calls one or more typed tools      │
│                                                               │
│  4. review_output         (regex guardrails)                  │
│      ├─ PROMPT_LEAK       → BLOCK + safe replacement          │
│      ├─ PII / certainty   → REWRITE + sanitize                │
│      └─ otherwise         → PASS                              │
│                                                               │
│  5. Return AgentResponse (Pydantic-validated)                 │
└────────────────────────────────────────────────────────────────┘
```

## Agents

| Agent | Responsibility | Tools |
| --- | --- | --- |
| TriageAgent | LLM-driven intent classifier with regex fallback for offline / failure | none |
| CatalogAgent | Films and streaming availability | `search_film_catalog` |
| SubscriptionAgent | Plan, status, renewal, auto-renew | `get_customer_streaming_subscription` |
| RentalHistoryAgent | Recent rentals with categories | `get_customer_rental_history` |
| KnowledgeAgent | General support questions over local KB; emits citations | `search_kb` |
| HumanHandoffAgent | Escalates risky requests; never mutates billing/account | `create_handoff_ticket` |

Specialists share a small `SpecialistAgent` base. The orchestrator never inlines
business logic that belongs in an agent — agents own how they phrase answers,
what confidence they assert, and which tools they call.

### TriageAgent

`TriageAgent.classify` calls the LLM with a small `TriageDecision` JSON schema
(intent + agent + confidence + one-sentence reason). Two safety nets:

1. **Schema repair.** The LLM client `complete_structured` validates with
   Pydantic; on failure it re-prompts the model once with the validation error
   and retries.
2. **Heuristic fallback.** If the LLM call still fails (timeout, API error,
   schema-invalid twice), `_heuristic_decision` returns a regex-matched intent
   with confidence 0.55 so the request still completes deterministically.

A confidence below 0.5 is treated as low and routed to KnowledgeAgent (the
"general support" specialist). The orchestrator also forces consistency between
intent and agent — if the model returns a valid intent paired with the wrong
agent, we trust the intent.

## Tools

Every tool is a `Tool` value in `app/tools/registry.py` with:

- `input_model` / `output_model` — Pydantic models, used for both validation
  and JSON-schema generation
- `description`, `auth`, `ownership`, `error_codes`, `side_effects`, `pii_class`,
  `tags`
- `mcp_metadata()` returns the full envelope an MCP client would see

Tools always go through `Tool.invoke(args, conversation_id)`, which:

1. validates input with the Pydantic model (returns a `ToolError` on failure
   instead of raising — agents prefer error envelopes over exceptions)
2. calls the handler
3. logs a structured `tool_call` record (conversation_id, tool name, status,
   latency, error)
4. returns the validated output model

The `pagila-support-mcp` server (in `mcp_server/server.py`) advertises four
read tools (catalog, subscription, rental history, KB) plus the handoff tool
remains in-process because it is mock-only. Both call paths hit the same
registry, so the agents could be re-pointed at an MCP client in the future
without changing call sites.

## Database access

- Two Alembic migrations sit on top of Pagila:
  - `001_streaming_available` — `film.streaming_available BOOLEAN NOT NULL DEFAULT FALSE`,
    plus a deterministic `film_id % 4 = 0` flag flip so the demo returns mixed
    streamable/non-streamable rows.
  - `002_streaming_subscription` — `streaming_subscription` table with an enum
    status, FK to `customer.customer_id`, four seed rows for customer ids 1–4.
- Tools use **parameterized SQL via SQLAlchemy `text()`**. There is no ORM model
  for read-side queries; the result rows go straight into Pydantic models. This
  keeps the tools small and the SQL auditable.
- Connections come from a global engine + scoped session factory in `app/db.py`.
  Sessions are short-lived (one per tool call) — no long-lived transactions.

## Guardrails

Input (`app/guardrails/input.py`):

- `_PROMPT_INJECTION` patterns — refuse + return a guardrail BLOCK verdict.
- `_SENSITIVE_MUTATION` patterns — anything that asks to cancel/refund/delete or
  change-payment-method-now is routed to `HumanHandoffAgent` instead of an
  agent that could mutate state. **No agent ever touches account/billing
  state**; mutation is intentionally out of scope.

Output (`app/guardrails/output.py`):

- `_SYSTEM_PROMPT_LEAKS` — narrow patterns that catch the system prompt or
  meta-text leaking into the answer. BLOCK verdict.
- `_PII_PATTERNS` — emails, SSN-shaped strings, card-shaped strings. REWRITE
  with a generic safe answer.
- `_UNSUPPORTED_CLAIMS` — "definitely", "100% certain", "guarantee". REWRITE
  with hedged language.

Both layers are deterministic regex (not LLM judges) so the guardrail outcome
is reproducible in tests and evals. An LLM judge could be slotted in later as
an additional pass — the `GuardrailResult` envelope already supports that.

## Structured output

Every response goes through `AgentResponse` (Pydantic). FastAPI serializes
enums as their string values, so the wire format stays stable: intent and
selected_agent are the documented strings (`"catalog_search"`, `"CatalogAgent"`,
…), not enum reprs. Confidence is rounded to two decimals.

## Observability

`app/logging_config.py` installs a JSON formatter on the root logger. Every log
record has `ts`, `level`, `logger`, `msg`, the conversation id (via a
`ContextVar` set in `Orchestrator.respond`), and any extra fields the call
site provides. The orchestrator logs:

- `input_guardrail` (action, reasons)
- `triage_decision` (intent, agent, confidence, reason)
- `tool_call` from the registry (status, latency_ms, error, tool_args)
- `output_guardrail` (verdict, reasons)
- `request_complete` (total latency_ms)

This is enough to reconstruct any conversation post-hoc with `jq`.

## Tradeoffs

- **Custom workflow over LangGraph / Agents SDK.** The brief explicitly lists
  "clean custom workflow" as an option. Routing is two LLM calls at most (one
  for triage, optional one in a specialist) and a function dispatch — a graph
  framework would obscure more than it would buy.
- **Regex guardrails, not LLM judges.** Faster, deterministic, testable. The
  Pydantic verdict envelope leaves room to add an LLM judge later.
- **No async DB.** SQLAlchemy sync + psycopg3 is fine at this scale; async
  would only matter under heavy concurrency, which is out of scope.
- **In-process tool registry shared with the MCP server.** Lets the same tool
  definitions back both transports without duplication, at the cost of a small
  amount of import-time coupling (the registry imports the tool modules).
- **Mocked KB search.** A trivial token-overlap scorer over five markdown files.
  Replacing it with BM25 or embeddings is a one-file change.
- **Heuristic triage fallback.** If the LLM is unavailable the request still
  completes with reduced confidence. The alternative (failing the request)
  felt worse for a support assistant.
