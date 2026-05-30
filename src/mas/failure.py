"""Error classification used by retry, escalation, and the Mediator/HR agent."""
from __future__ import annotations

from pydantic import ValidationError

from .jsonparse import JSONExtractError
from .providers.base import ProviderError

# Categories surfaced to the Mediator/HR agent and stored in `failures.category`.
PROMPT_ERROR = "prompt_error"
MISSING_TOOL = "missing_tool"
MODEL_ERROR = "model_error"
API_ERROR = "api_error"
UNCLEAR_SCOPE = "unclear_scope"
OUTPUT_PARSE_ERROR = "output_parse_error"


def classify(exc: Exception) -> str:
    """Map an exception to a failure category."""
    if isinstance(exc, JSONExtractError):
        return OUTPUT_PARSE_ERROR
    if isinstance(exc, ValidationError):
        return OUTPUT_PARSE_ERROR
    if isinstance(exc, KeyError):
        return MISSING_TOOL
    if isinstance(exc, ProviderError):
        msg = str(exc).lower()
        if "not found" in msg or "404" in msg or "no such model" in msg:
            return MODEL_ERROR
        if "not configured" in msg:
            return API_ERROR
        return API_ERROR
    return MODEL_ERROR


def summarize(category: str, exc: Exception, agent_id: str) -> str:
    return f"{agent_id} failed [{category}]: {str(exc)[:300]}"
