"""Groq (free tier) classifier via its OpenAI-compatible API with strict JSON schema."""

from __future__ import annotations

import json

import httpx
from pydantic import ValidationError

from scamchecker.core.llm.base import RESULT_SCHEMA, ClassifierError, LLMResult, RateLimited

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class GroqClassifier:
    name = "groq"

    def __init__(self, api_key: str, model: str, client: httpx.AsyncClient) -> None:
        self.api_key = api_key
        self.model = model
        self.client = client

    async def classify(self, system: str, user: str) -> LLMResult:
        body = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "scam_verdict", "strict": True, "schema": RESULT_SCHEMA},
            },
        }
        try:
            resp = await self.client.post(
                GROQ_URL, headers={"Authorization": f"Bearer {self.api_key}"}, json=body
            )
        except httpx.HTTPError as e:
            raise ClassifierError(f"groq request failed: {e}") from e
        if resp.status_code == 429:
            raise RateLimited("groq rate limited")
        if resp.status_code >= 400:
            raise ClassifierError(f"groq HTTP {resp.status_code}")
        try:
            text = resp.json()["choices"][0]["message"]["content"]
            result = LLMResult.model_validate(json.loads(text))
        except (KeyError, IndexError, ValueError, ValidationError) as e:
            raise ClassifierError(f"groq returned invalid output: {e}") from e
        return result.model_copy(update={"provider": self.name, "model": self.model})
