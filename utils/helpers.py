"""
utils/helpers.py — Shared utility functions used across pipeline nodes.
"""

import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def safe_json_loads(text: str) -> dict:
    """
    Parse a JSON string, stripping markdown fences if the LLM wrapped its
    output in ```json ... ```.
    """
    if text is None:
        return {}
    cleaned = text.strip()
    if cleaned.startswith("```"):
        # Remove opening fence (```json or ```)
        first_newline = cleaned.index("\n")
        cleaned = cleaned[first_newline + 1 :]
    if cleaned.endswith("```"):
        cleaned = cleaned[: -3]
    cleaned = cleaned.strip()
    return json.loads(cleaned)


def safe_float(value, default: float = 0.0) -> float:
    """Attempt to convert a value to float, returning default on failure."""
    if value is None:
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_int(value, default: int = 0) -> int:
    """Attempt to convert a value to int, returning default on failure."""
    if value is None:
        return default
    try:
        return int(value)
    except (ValueError, TypeError):
        return default
