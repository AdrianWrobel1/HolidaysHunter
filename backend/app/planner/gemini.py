"""Minimal async client for the Gemini generateContent REST API (JSON output only)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class GeminiError(RuntimeError):
    pass


def gemini_enabled() -> bool:
    return bool(settings.gemini_api_key.strip())


def _generation_configs(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """Ways to ask for schema-constrained JSON, newest first.

    The REST field names changed over time; if the API rejects one form with
    400 we try the next. The response is validated by us either way.
    """
    return [
        {"responseMimeType": "application/json", "responseJsonSchema": schema},
        {"responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}},
        {"responseMimeType": "application/json"},
    ]


def _extract_json(text: str) -> Any:
    text = text.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S)
    if fenced:
        text = fenced.group(1)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start : end + 1])
        raise


async def generate_json(
    *,
    system: str,
    prompt: str,
    schema: dict[str, Any],
    temperature: float = 0.2,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Call Gemini and return the parsed JSON object. Raises GeminiError on any failure."""
    if not gemini_enabled():
        raise GeminiError("GEMINI_API_KEY is not set")

    url = f"{settings.gemini_base_url.rstrip('/')}/models/{settings.gemini_model}:generateContent"
    headers = {"x-goog-api-key": settings.gemini_api_key.strip()}
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=settings.gemini_timeout_seconds)
    try:
        last_error = "no attempt"
        for gen_config in _generation_configs(schema):
            body = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": temperature, **gen_config},
            }
            try:
                resp = await client.post(url, json=body, headers=headers)
            except httpx.HTTPError as exc:
                raise GeminiError(f"network error: {type(exc).__name__}") from exc
            if resp.status_code == 400:
                # Possibly an unsupported generationConfig field: try the next form.
                last_error = f"400: {resp.text[:300]}"
                logger.info("Gemini rejected request form, trying next: %s", last_error)
                continue
            if resp.status_code != 200:
                raise GeminiError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            data = resp.json()
            try:
                parts = data["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                parsed = _extract_json(text)
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                raise GeminiError(f"unexpected response: {str(data)[:300]}") from exc
            if not isinstance(parsed, dict):
                raise GeminiError("response is not a JSON object")
            return parsed
        raise GeminiError(last_error)
    finally:
        if own_client:
            await client.aclose()
