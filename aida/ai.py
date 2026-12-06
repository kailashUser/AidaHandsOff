"""
AIDA HandsOff - Claude API module (same pattern as Revenue Guardian's rg/ai.py).

    from aida.ai import extract, ai_status, AIError
    stmt = extract("cosco_statement", StatementModel, system=PROMPT, content=[...], job_id=12)

Every call:
  * returns a validated Pydantic object (structured outputs - the answer always matches the schema),
  * is logged with tokens and USD cost in ai_usage,
  * uses the server-side fallback model if the main model declines a request (AIDA_AI_FALLBACKS=1).
The AI never approves anything and never writes to a live system - people do that.
"""
import base64
import logging
from typing import TypeVar

from pydantic import BaseModel

from aida import config, store

log = logging.getLogger("aida.ai")
T = TypeVar("T", bound=BaseModel)

# USD per million tokens: input, output, cache write (5 min), cache read
PRICES = {
    "claude-opus-5-5": (4.0, 20.0, 5.0, 0.20),
    "claude-sonnet-5-5": (2.0, 10.0, 2.50, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5"}


class AIError(Exception):
    """AI not configured or the call failed - shown to the person as is."""


def ai_status() -> dict:
    import os
    return {"configured": bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")),
            "model": config.MODEL, "effort": config.EFFORT, "crew_to_ai": config.ALLOW_CREW_TO_AI}


_client = None


def client():
    global _client
    if not ai_status()["configured"]:
        raise AIError("AI not configured: add ANTHROPIC_API_KEY to the .env file and restart.")
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


def _usage_dict(usage) -> dict:
    get = (lambda k: int(getattr(usage, k, 0) or 0))
    return {k: get(k) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}


def cost_usd(model: str, u: dict) -> float:
    p = PRICES.get(model, PRICES["claude-opus-5-5"])
    return round((u["input_tokens"] * p[0] + u["output_tokens"] * p[1] + u["cache_creation_input_tokens"] * p[2]
                  + u["cache_read_input_tokens"] * p[3]) / 1e6, 6)


def pdf_block(data: bytes) -> dict:
    return {"type": "document",
            "source": {"type": "base64", "media_type": "application/pdf", "data": base64.b64encode(data).decode()}}


def image_block(data: bytes, media_type: str) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode()}}


def extract(feature: str, schema: type[T], system: str, content: list[dict] | str, job_id: int | None = None,
            max_tokens: int = 16000) -> T:
    """one structured call: Claude reads `content` and answers in `schema`."""
    c = client()
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    kwargs = dict(
        model=config.MODEL, max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": content}],
        output_format=schema,
        output_config={"effort": config.EFFORT},
    )
    if config.AI_FALLBACKS and config.MODEL in FALLBACK_MODELS:
        kwargs.update(betas=[FALLBACK_BETA], fallbacks="default")
    import anthropic
    try:
        resp = c.beta.messages.parse(**kwargs)
    except anthropic.BadRequestError as e:
        raise AIError(f"Claude rejected the request: {e.message}") from e
    except anthropic.RateLimitError as e:
        raise AIError("Claude is busy (rate limit) - try again in a minute.") from e
    except anthropic.APIStatusError as e:
        raise AIError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise AIError(f"Could not reach the Claude API: {e}") from e

    u = _usage_dict(resp.usage)
    try:
        store.log_ai_usage(feature, resp.model or config.MODEL, job_id, u, cost_usd(resp.model or config.MODEL, u))
    except Exception as e:  # never lose the answer because the log failed
        log.warning("AI usage not logged: %s", e)

    if resp.stop_reason == "refusal":
        raise AIError("Claude declined to process this file.")
    if resp.stop_reason == "max_tokens":
        raise AIError("The file is too long for one pass - split it and upload the parts.")
    out = getattr(resp, "parsed_output", None)
    if out is None:
        raise AIError("Claude returned no usable answer.")
    return out
