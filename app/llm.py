from __future__ import annotations

import json
import logging
import time
from functools import lru_cache
from typing import Any, TypeVar

from openai import APIError, APITimeoutError, OpenAI, RateLimitError
from pydantic import BaseModel, ValidationError
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import get_settings

log = logging.getLogger("llm")

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


@lru_cache
def _client() -> OpenAI:
    settings = get_settings()
    return OpenAI(api_key=settings.openai_api_key, timeout=settings.llm_timeout_seconds)


# USD per 1K tokens, indexed by model name. Values are best-effort and only
# used to surface a rough cost estimate in logs; never billed against.
# Add new models here as needed; an unknown model logs cost_usd=None.
_PRICE_PER_1K: dict[str, tuple[float, float]] = {
    # model:           (prompt_usd_per_1k, completion_usd_per_1k)
    "gpt-5.4-mini":    (0.00015, 0.0006),
    "gpt-5.4-nano":    (0.00005, 0.0002),
    "gpt-4o-mini":     (0.00015, 0.0006),
}


def _estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    rate = _PRICE_PER_1K.get(model)
    if rate is None:
        return None
    prompt_rate, completion_rate = rate
    return round(
        (prompt_tokens / 1000) * prompt_rate + (completion_tokens / 1000) * completion_rate,
        6,
    )


def _log_llm_call(
    *,
    op: str,
    model: str,
    resp: Any,
    latency_ms: int,
    extra: dict[str, Any] | None = None,
) -> None:
    """Emit a structured ``llm_call`` log line with usage and cost.

    ``resp`` is the OpenAI ChatCompletion response. ``usage`` may be missing
    on streaming or older responses, in which case the token fields are
    logged as None.
    """
    usage = getattr(resp, "usage", None)
    prompt_tokens = getattr(usage, "prompt_tokens", None)
    completion_tokens = getattr(usage, "completion_tokens", None)
    total_tokens = getattr(usage, "total_tokens", None)

    cost: float | None = None
    if prompt_tokens is not None and completion_tokens is not None:
        cost = _estimate_cost(model, prompt_tokens, completion_tokens)

    payload = {
        "op": op,
        "model": model,
        "latency_ms": latency_ms,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "cost_usd": cost,
    }
    if extra:
        payload.update(extra)
    log.info("llm_call", extra=payload)


_RETRY = retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
    retry=retry_if_exception_type((APITimeoutError, RateLimitError, APIError)),
    reraise=True,
)


@_RETRY
def complete_text(system: str, user: str, *, temperature: float = 0.2, max_tokens: int = 600) -> str:
    settings = get_settings()
    started = time.perf_counter()
    resp = _client().chat.completions.create(
        model=settings.openai_model,
        temperature=temperature,
        max_completion_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    _log_llm_call(
        op="complete_text",
        model=settings.openai_model,
        resp=resp,
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
    content = resp.choices[0].message.content or ""
    return content.strip()


@_RETRY
def complete_structured(
    system: str,
    user: str,
    schema: type[T],
    *,
    temperature: float = 0.0,
    max_tokens: int = 400,
) -> T:
    """Calls the model with response_format=json_object and validates the result.

    One in-process repair attempt: if the first response fails Pydantic
    validation, we re-prompt the model with the validation error so it can
    correct itself before we give up.
    """
    settings = get_settings()
    schema_json = json.dumps(schema.model_json_schema(), indent=2)
    sys_prompt = (
        f"{system}\n\n"
        "Respond with a single JSON object that conforms to this schema. "
        "Do not include explanations or surrounding text.\n\n"
        f"Schema:\n{schema_json}"
    )

    messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": user},
    ]

    for attempt in range(2):
        started = time.perf_counter()
        resp = _client().chat.completions.create(
            model=settings.openai_model,
            temperature=temperature,
            max_completion_tokens=max_tokens,
            messages=messages,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "schema": schema.model_json_schema(),
                    # "strict": True
                },
            },
        )
        _log_llm_call(
            op="complete_structured",
            model=settings.openai_model,
            resp=resp,
            latency_ms=int((time.perf_counter() - started) * 1000),
            extra={"schema": schema.__name__, "attempt": attempt},
        )
        raw = resp.choices[0].message.content or "{}"
        try:
            return schema.model_validate_json(raw)
        except ValidationError as e:
            log.warning("structured_output_invalid", extra={"attempt": attempt, "errors": e.errors()})
            messages.append({"role": "assistant", "content": raw})
            messages.append(
                {
                    "role": "user",
                    "content": f"That JSON failed validation: {e.errors()}. Return a corrected JSON object.",
                }
            )
    raise LLMError("model failed to produce schema-valid JSON after one repair attempt")
