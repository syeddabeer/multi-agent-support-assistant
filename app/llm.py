from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import TypeVar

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


_RETRY = retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.5, min=0.5, max=4),
    retry=retry_if_exception_type((APITimeoutError, RateLimitError, APIError)),
    reraise=True,
)


@_RETRY
def complete_text(system: str, user: str, *, temperature: float = 0.2, max_tokens: int = 600) -> str:
    settings = get_settings()
    resp = _client().chat.completions.create(
        model=settings.openai_model,
        temperature=temperature,
        max_completion_tokens=max_tokens,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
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
