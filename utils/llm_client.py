"""
utils/llm_client.py — LLM client factory and unified call interface.

ENV controls which LLM backend is used:
    dev  → Groq (OpenAI-compatible endpoint)
    prod → Azure OpenAI (gpt-4.1)

All pipeline nodes call llm_call() — same interface, different backend.
"""

import logging
import time
from openai import AzureOpenAI, OpenAI

from config import get_settings
from utils.exceptions import LLMCallError

logger = logging.getLogger(__name__)


def get_llm_client():
    """
    Return (client, model_name) based on the current ENV setting.

    dev  → Groq via OpenAI-compatible SDK
    prod → Azure OpenAI
    """
    settings = get_settings()
    if settings.env == "prod":
        return AzureOpenAI(
            api_key=settings.azure_openai_api_key,
            api_version=settings.azure_openai_api_version,
            azure_endpoint=settings.azure_openai_endpoint,
        ), settings.azure_openai_deployment
    else:
        return OpenAI(
            api_key=settings.groq_api_key,
            base_url="https://api.groq.com/openai/v1",
        ), settings.groq_model


def llm_call(messages: list[dict], max_tokens: int, temperature: float) -> str:
    """
    Make an LLM chat completion call with automatic retry and exponential
    backoff.  Handles 429 rate-limit errors from both Groq and Azure OpenAI.

    Returns the assistant message content string.
    Raises LLMCallError after all retries are exhausted.
    """
    settings = get_settings()
    client, model = get_llm_client()

    last_error = None
    for attempt in range(1, settings.llm_max_retries + 1):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return response.choices[0].message.content
        except Exception as exc:
            last_error = exc
            wait = settings.llm_retry_delay_seconds * (2 ** (attempt - 1))
            logger.warning(
                "LLM call attempt %d/%d failed: %s — retrying in %.1fs",
                attempt,
                settings.llm_max_retries,
                exc,
                wait,
            )
            time.sleep(wait)

    raise LLMCallError(
        f"LLM call failed after {settings.llm_max_retries} retries: {last_error}"
    )
