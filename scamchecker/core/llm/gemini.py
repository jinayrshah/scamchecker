"""Gemini API (free tier) classifier over plain REST."""

from __future__ import annotations

import json
from typing import Any

import httpx
from pydantic import ValidationError

from scamchecker.core.llm.base import (
    RESULT_SCHEMA,
    ClassifierError,
    LLMResult,
    RateLimited,
)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _generation_config(style: str) -> dict[str, Any]:
    if style == "legacy":
        return {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseJsonSchema": RESULT_SCHEMA,
        }
    # Current documented REST shape (checked 2026-12-10).
    return {
        "temperature": 0,
        "responseFormat": {"text": {"mimeType": "application/json", "schema": RESULT_SCHEMA}},
    }


class GeminiClassifier:
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        client: httpx.AsyncClient,
        escalate_model: str = "",
        escalate_below: float = 0.6,
        schema_style: str = "response_format",
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.escalate_model = escalate_model
        self.escalate_below = escalate_below
        self.client = client
        self.schema_style = schema_style

    async def _call(self, model: str, system: str, user: str) -> LLMResult:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": _generation_config(self.schema_style),
        }
        try:
            resp = await self.client.post(
                GEMINI_URL.format(model=model),
                headers={"x-goog-api-key": self.api_key},
                json=body,
            )
        except httpx.HTTPError as e:
            raise ClassifierError(f"gemini request failed: {e}") from e
        if resp.status_code == 429:
            raise RateLimited("gemini rate limited")
        if resp.status_code >= 400:
            raise ClassifierError(f"gemini HTTP {resp.status_code}")
        try:
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            result = LLMResult.model_validate(json.loads(text))
        except (KeyError, IndexError, ValueError, ValidationError) as e:
            raise ClassifierError(f"gemini returned invalid output: {e}") from e
        return result.model_copy(update={"provider": self.name, "model": model})

    async def classify(self, system: str, user: str) -> LLMResult:
        result = await self._call(self.model, system, user)
        if (
            self.escalate_model
            and self.escalate_model != self.model
            and result.confidence < self.escalate_below
        ):
            try:
                return await self._call(self.escalate_model, system, user)
            except ClassifierError:
                return result
        return result
