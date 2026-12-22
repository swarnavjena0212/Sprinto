"""A scripted stand-in for Gemini. Its name makes clear it is not a real model; tests never call a paid API."""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from app.qualification.llm import LLMError, LLMResult

FAKE_MODEL = "test-fake-model"


class FakeProvider:
    name = "fake"
    model = FAKE_MODEL

    def __init__(self, *responders: Callable[[str], object]):
        """Each call uses the next responder (the last one repeats). A responder gets the prompt and
        returns a dict (sent as JSON), a raw string, or raises an LLMError."""
        self._responders = list(responders)
        self.calls: list[str] = []

    def generate_json(self, *, system: str, prompt: str, schema) -> LLMResult:
        self.calls.append(prompt)
        responder = self._responders[min(len(self.calls), len(self._responders)) - 1]
        out = responder(prompt)
        text = out if isinstance(out, str) else json.dumps(out)
        return LLMResult(text=text, provider=self.name, model=self.model, latency_ms=1, attempts=1,
                         usage={"prompt_tokens": 10, "output_tokens": 5, "total_tokens": 15})


def failing(error: LLMError):
    def responder(_prompt: str):
        raise error

    return responder


def evidence_in(prompt: str) -> list[dict]:
    """The evidence list the workflow put in the prompt (between the untrusted-data markers)."""
    m = re.search(r"<<<EVIDENCE>>>\n(.*?)\n<<<EVIDENCE>>>", prompt, re.S)
    return json.loads(m.group(1)) if m else []


def ids_for(prompt: str, *categories: str, text: str | None = None) -> list[str]:
    return [e["id"] for e in evidence_in(prompt)
            if e["category"] in categories and (text is None or text.lower() in e["excerpt"].lower())][:3]
