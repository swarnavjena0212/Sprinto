"""Model provider layer.

The qualification workflow talks to `LLMProvider`, not to Gemini directly, so another model
can be added by writing one class. Every provider returns raw JSON text plus metadata; parsing
and validation happen in the workflow, never here.

Errors are typed so the workflow can record *why* a run failed. Nothing in this module ever
returns a substitute answer when the model call fails.
"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.errors import AppError

logger = logging.getLogger("app.qualification.llm")


# ----------------------------------------------------------------------------- errors


class LLMError(Exception):
    """Base class. `public_message` is safe to store and show; it never contains secrets."""

    public_message = "The AI model call failed."

    def __init__(self, detail: str = "", public_message: str | None = None):
        super().__init__(detail or self.public_message)
        if public_message:
            self.public_message = public_message


class LLMRateLimitError(LLMError):
    public_message = "The AI provider rate-limited the request. Try again in a minute."


class LLMUnavailableError(LLMError):
    public_message = "The AI provider is unavailable or timed out. Try again later."


class LLMRequestError(LLMError):
    public_message = "The AI provider rejected the request (check the model name and API key permissions)."


class LLMResponseError(LLMError):
    public_message = "The AI model returned a response that could not be used."


class AINotConfiguredError(AppError):
    status_code = 503
    code = "ai_not_configured"


# ----------------------------------------------------------------------------- provider contract


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    latency_ms: int
    attempts: int
    usage: dict[str, int] = field(default_factory=dict)
    finish_reason: str | None = None


class LLMProvider(Protocol):
    name: str
    model: str

    def generate_json(self, *, system: str, prompt: str, schema: type[BaseModel]) -> LLMResult: ...


# ----------------------------------------------------------------------------- Gemini


RATE_LIMIT_EXTRA, RATE_LIMIT_WAIT_S = 2, 8.0


class GeminiProvider:
    """Google Gemini via the google-genai SDK, with structured JSON output."""

    name = "gemini"

    def __init__(self, api_key: str, model: str, *, timeout_s: float, max_attempts: int, sleep=time.sleep,
                 fallback_model: str | None = None):
        from google import genai
        from google.genai import types

        self._types = types
        self.model = model
        self._fallback = fallback_model if fallback_model != model else None
        self._max_attempts = max_attempts
        self._sleep = sleep
        # SDK-level retries are disabled: retries are counted and logged here.
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=int(timeout_s * 1000), retry_options=types.HttpRetryOptions(attempts=1)
            ),
        )

    def generate_json(self, *, system: str, prompt: str, schema: type[BaseModel]) -> LLMResult:
        from google.genai import errors

        config = self._types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.0,
        )
        started = time.perf_counter()
        last: LLMError | None = None
        model, other = self.model, self._fallback
        failures = waits = 0
        # A rate limit passes within a minute, so it gets more tries than a real failure does.
        for attempt in range(1, self._max_attempts + RATE_LIMIT_EXTRA + 1):
            try:
                response = self._client.models.generate_content(model=model, contents=prompt, config=config)
            except errors.APIError as exc:
                last = _classify_api_error(exc)
                logger.warning("Gemini call failed (attempt %d/%d): %s %s", attempt, self._max_attempts,
                               exc.code, type(last).__name__)
                if isinstance(last, LLMRequestError):
                    raise last from exc
            except Exception as exc:  # noqa: BLE001 — network/timeouts surface as various types
                last = LLMUnavailableError(f"{type(exc).__name__}")
                logger.warning("Gemini call failed (attempt %d/%d): %s", attempt, self._max_attempts,
                               type(exc).__name__)
            else:
                text = response.text or ""
                finish = None
                if response.candidates:
                    finish = str(response.candidates[0].finish_reason or "") or None
                usage = {}
                meta = response.usage_metadata
                if meta is not None:
                    usage = {
                        "prompt_tokens": meta.prompt_token_count or 0,
                        "output_tokens": meta.candidates_token_count or 0,
                        "total_tokens": meta.total_token_count or 0,
                    }
                if not text.strip():
                    raise LLMResponseError(f"Empty response (finish_reason={finish}).")
                return LLMResult(
                    text=text, provider=self.name, model=model, attempts=attempt, usage=usage,
                    latency_ms=int((time.perf_counter() - started) * 1000), finish_reason=finish,
                )
            limited = isinstance(last, LLMRateLimitError)
            failures += not limited
            if failures >= self._max_attempts or attempt == self._max_attempts + RATE_LIMIT_EXTRA:
                break
            if other:  # each model has its own limit and its own bad moments: use the other one next
                logger.warning("%s did not answer, using %s", model, other)
                model, other = other, model
                if model != self.model:
                    continue  # the other one has not been tried yet, so there is nothing to wait for
            waits += 1
            self._sleep((RATE_LIMIT_WAIT_S * waits if limited else 1.5 * 2 ** (waits - 1)) + random.uniform(0, 0.5))
        assert last is not None
        raise last


def _classify_api_error(exc) -> LLMError:
    code = getattr(exc, "code", None) or 0
    if code == 429:
        return LLMRateLimitError(f"HTTP 429")
    if code >= 500 or code in (408,):
        return LLMUnavailableError(f"HTTP {code}")
    if code in (401, 403):
        return LLMRequestError(f"HTTP {code}", "The Gemini API key was rejected. Check GEMINI_API_KEY in backend/.env.")
    if code == 404:
        return LLMRequestError(f"HTTP {code}", "The configured Gemini model was not found. Check GEMINI_MODEL.")
    return LLMRequestError(f"HTTP {code}")


# ----------------------------------------------------------------------------- factory / dependency


def build_provider(settings: Settings | None = None) -> LLMProvider:
    settings = settings or get_settings()
    key = (settings.gemini_api_key or "").strip()
    if not key:
        raise AINotConfiguredError(
            "ICP qualification needs a Gemini API key. Set GEMINI_API_KEY in backend/.env and restart the backend.",
            details={"setting": "GEMINI_API_KEY"},
        )
    return GeminiProvider(key, settings.gemini_model, timeout_s=settings.llm_timeout_seconds,
                          max_attempts=settings.llm_max_attempts, fallback_model=settings.gemini_fallback_model or None)


def get_llm_provider() -> LLMProvider:
    """FastAPI dependency (overridden in tests with a fake provider)."""
    return build_provider()


def get_llm_provider_factory():
    """FastAPI dependency returning a provider *factory*, so configuration errors surface only after
    the request's own checks (404, 409) pass. Tests override this with a fake provider."""
    return build_provider
