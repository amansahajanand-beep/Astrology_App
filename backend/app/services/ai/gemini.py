"""Gemini generateContent streaming client (REST, SSE)."""
import json
import time
from dataclasses import dataclass, field
from typing import Iterator

import httpx

BASE = "https://generativelanguage.googleapis.com/v1beta"


class LLMError(RuntimeError):
    def __init__(self, msg: str, retryable: bool = False):
        super().__init__(msg)
        self.retryable = retryable


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0  # includes thinking tokens, which are billed as output


@dataclass
class Generation:
    text: str = ""
    usage: Usage = field(default_factory=Usage)
    finish_reason: str | None = None


class GeminiClient:
    def __init__(self, api_key: str, client: httpx.Client | None = None):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=httpx.Timeout(60, connect=10))

    def stream(self, model: str, system: str, messages: list[dict], *, temperature: float, max_tokens: int,
               gen: Generation) -> Iterator[str]:
        """Yields text deltas; fills `gen` (usage, finish_reason). messages: [{role: user|model, text}]."""
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": m["role"], "parts": [{"text": m["text"]}]} for m in messages],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        url = f"{BASE}/models/{model}:streamGenerateContent?alt=sse"
        for attempt in range(3):
            started = False
            try:
                with self.client.stream("POST", url, json=body, headers={"x-goog-api-key": self.api_key}) as r:
                    if r.status_code != 200:
                        r.read()
                        retry = r.status_code in (429, 500, 502, 503, 504)
                        if retry and attempt < 2:
                            time.sleep(2 ** attempt * 0.5)
                            continue
                        raise LLMError(f"Gemini API error {r.status_code}", retryable=retry)
                    for line in r.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if not payload or payload == "[DONE]":
                            continue
                        chunk = json.loads(payload)
                        for delta in self._consume(chunk, gen):
                            started = True
                            yield delta
                return
            except httpx.HTTPError as e:
                if started or attempt == 2:  # never retry after partial output reached the caller
                    raise LLMError(f"Gemini request failed: {e}", retryable=not started)
                time.sleep(2 ** attempt * 0.5)

    @staticmethod
    def _consume(chunk: dict, gen: Generation) -> Iterator[str]:
        block = (chunk.get("promptFeedback") or {}).get("blockReason")
        if block:
            raise LLMError(f"Prompt blocked: {block}")
        um = chunk.get("usageMetadata")
        if um:  # running totals: the last one wins
            gen.usage = Usage(um.get("promptTokenCount", 0),
                              um.get("candidatesTokenCount", 0) + um.get("thoughtsTokenCount", 0))
        for cand in chunk.get("candidates", []):
            if cand.get("finishReason"):
                gen.finish_reason = cand["finishReason"]
            for part in (cand.get("content") or {}).get("parts", []):
                if part.get("thought"):
                    continue
                if part.get("text"):
                    gen.text += part["text"]
                    yield part["text"]

    def generate(self, *a, gen: Generation | None = None, **kw) -> Generation:
        gen = gen if gen is not None else Generation()  # caller may pass its own so partial output survives errors
        for _ in self.stream(*a, gen=gen, **kw):
            pass
        return gen

    def list_models(self) -> list[str]:
        r = self.client.get(f"{BASE}/models", params={"pageSize": 1000}, headers={"x-goog-api-key": self.api_key})
        if r.status_code != 200:
            raise LLMError(f"ListModels failed: {r.status_code}")
        return [m["name"].removeprefix("models/") for m in r.json().get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
