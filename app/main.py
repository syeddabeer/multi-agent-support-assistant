from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.logging_config import configure_logging
from app.orchestrator import Orchestrator
from app.schemas import AgentRequest, AgentResponse

log = logging.getLogger("api")

orchestrator: Orchestrator | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(get_settings().log_level)
    global orchestrator
    orchestrator = Orchestrator()
    log.info("api_started")
    yield
    log.info("api_stopped")


app = FastAPI(title="pagila-support", version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/agent/respond", response_model=AgentResponse)
def agent_respond(req: AgentRequest) -> AgentResponse:
    assert orchestrator is not None
    return orchestrator.respond(req)
