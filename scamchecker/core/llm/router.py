"""Tries the primary classifier, then the fallback, then gives up (rules-only verdict)."""

from __future__ import annotations

import asyncio
import logging

from scamchecker.core.llm.base import Classifier, ClassifierError, LLMResult, RateLimited

log = logging.getLogger(__name__)


class ClassifierRouter:
    def __init__(
        self,
        classifiers: list[Classifier],
        timeout_seconds: float = 6.0,
        retries: int = 1,
    ) -> None:
        self.classifiers = classifiers
        self.timeout = timeout_seconds
        self.retries = retries

    async def classify(self, system: str, user: str) -> LLMResult | None:
        for clf in self.classifiers:
            for attempt in range(self.retries + 1):
                try:
                    return await asyncio.wait_for(clf.classify(system, user), self.timeout)
                except RateLimited:
                    log.warning("%s rate limited, trying next provider", clf.name)
                    break  # retrying a 429 immediately won't help
                except (ClassifierError, TimeoutError) as e:
                    log.warning("%s failed (attempt %d): %s", clf.name, attempt + 1, e)
                except Exception:  # noqa: BLE001 - an LLM problem must never break check()
                    log.exception("%s crashed", clf.name)
                    break
        return None


def build_router_from_settings(client: object | None = None) -> ClassifierRouter:
    """Build the provider chain from env config. Missing keys simply drop a provider."""
    import httpx

    from scamchecker.core.llm.gemini import GeminiClassifier
    from scamchecker.core.llm.groq import GroqClassifier
    from scamchecker.settings import get_settings

    s = get_settings()
    http = client if isinstance(client, httpx.AsyncClient) else httpx.AsyncClient(timeout=10)
    available: dict[str, Classifier] = {}
    if s.gemini_api_key:
        available["gemini"] = GeminiClassifier(
            s.gemini_api_key,
            s.gemini_model,
            http,
            escalate_model=s.gemini_escalate_model,
            schema_style=s.gemini_schema_style,
        )
    if s.groq_api_key:
        available["groq"] = GroqClassifier(s.groq_api_key, s.groq_model, http)
    chain = [available[n] for n in (s.llm_primary, s.llm_fallback) if n in available]
    return ClassifierRouter(chain, timeout_seconds=s.llm_timeout_seconds)
