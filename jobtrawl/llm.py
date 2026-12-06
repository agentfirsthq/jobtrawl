"""Tiny OpenAI-compatible LLM client.

Provider-agnostic: any OpenAI-compatible chat endpoint works by setting
LLM_API_KEY / LLM_BASE_URL / LLM_MODEL in .env. Verified to work with
OpenCode Zen (MiMo-V2.5 / DeepSeek), Z.ai/BigModel GLM, OpenRouter,
local Ollama / llama.cpp.

LLM_API=responses switches to the OpenAI Responses API for models served
only there (OpenCode Zen muse-spark-1.2-contributor-free). Those are
reasoning models: hidden thinking eats max_output_tokens, so the budget is
4x the chat one and LLM_REASONING_EFFORT (default "minimal") is pinned low.
"""

import json
import logging
import os
import re
import time

import httpx

log = logging.getLogger("llm")

DEFAULT_BASE = "https://opencode.ai/zen/v1"
DEFAULT_MODEL = "mimo-v2.5-free"
MAX_STREAK = 5


class LLMError(Exception):
    pass


def _extract_text(data: dict) -> str:
    """Assistant text from either a chat.completions or a Responses payload."""
    if "choices" in data:
        return ((data["choices"] or [{}])[0].get("message") or {}).get("content") or ""
    # Responses: output[] mixes reasoning + message items; text sits in message.content[].
    return "".join(
        c.get("text") or ""
        for item in data.get("output") or []
        if item.get("type") == "message"
        for c in item.get("content") or []
        if c.get("type") == "output_text"
    )


class LLM:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        min_interval: float | None = None,
    ):
        self.api_key = api_key or os.environ["LLM_API_KEY"]
        self.base_url = (base_url or os.getenv("LLM_BASE_URL") or DEFAULT_BASE).rstrip("/")
        self.model = model or os.getenv("LLM_MODEL") or DEFAULT_MODEL
        # Base throttle to stay under provider QPS limits (Z.ai/BigModel free
        # tier is aggressive — ~10s between calls keeps 429s rare).
        self.min_interval = min_interval if min_interval is not None else float(os.getenv("LLM_MIN_INTERVAL", "10"))
        self.api = os.getenv("LLM_API", "chat")  # "chat" | "responses"
        self.reasoning_effort = os.getenv("LLM_REASONING_EFFORT", "minimal")
        # LLM_PROXY routes only LLM traffic through an HTTP proxy: some free
        # tiers rate-limit per exit IP, not per key.
        self._client = httpx.Client(timeout=60 if self.api == "responses" else 30, proxy=os.getenv("LLM_PROXY") or None)
        # After MAX_STREAK consecutive rate-limited-out calls the provider is
        # exhausted for this run; callers check `exhausted` and stop instead
        # of sleeping through the whole backlog (136 × 47s seen in the wild).
        self.rate_limited_streak = 0
        self.exhausted = False
        self._last_call = 0.0
        self.tokens_in = 0
        self.tokens_out = 0

    def close(self) -> None:
        self._client.close()

    def chat_json(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = 500,
        temperature: float = 0.1,
        retries: int = 4,
        assistant_prefill: str | None = None,
    ) -> dict:
        """Call the chat endpoint expecting a JSON object back. Retries on 429 with backoff.

        assistant_prefill: if given, prepended to the assistant turn so the model
        continues from there. Eliminates leading-prose drift on small OSS models
        (MiMo, Qwen, Llama-3.x). The prefill is also re-attached to the response
        before JSON-parsing so downstream sees a complete object.
        """
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if assistant_prefill:
            messages.append({"role": "assistant", "content": assistant_prefill})
        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
        }
        # GLM reasoning models spend max_tokens on hidden thinking unless told
        # not to. Other providers ignore this field, but only send when needed
        # to keep the request canonical.
        if "glm" in self.model.lower():
            body["thinking"] = {"type": "disabled"}
        url = f"{self.base_url}/chat/completions"
        if self.api == "responses":
            # No assistant prefill here — JSON shape is enforced via text.format.
            body = {
                "model": self.model,
                "instructions": system,
                "input": [{"role": "user", "content": user}],
                "max_output_tokens": max_tokens * 4,
                "temperature": temperature,
                "text": {"format": {"type": "json_object"}},
                "reasoning": {"effort": self.reasoning_effort},
            }
            url = f"{self.base_url}/responses"
        # base throttle
        if self.min_interval > 0:
            elapsed = time.monotonic() - self._last_call
            if elapsed < self.min_interval:
                time.sleep(self.min_interval - elapsed)
        for attempt in range(retries):
            try:
                self._last_call = time.monotonic()
                r = self._client.post(
                    url,
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json=body,
                )
            except httpx.HTTPError as exc:
                if attempt == retries - 1:
                    raise LLMError(str(exc)) from exc
                time.sleep(2**attempt)
                continue

            if r.status_code == 429:
                wait = min(2**attempt * 3, 30)
                log.warning("llm 429 rate-limit, sleep %ds (attempt %d)", wait, attempt + 1)
                time.sleep(wait)
                continue
            if r.status_code != 200:
                sanitized = re.sub(
                    r"(Authorization|Bearer|api[_-]?key)[^&\s]+", r"\1:REDACTED", r.text[:200], flags=re.IGNORECASE
                )
                raise LLMError(f"HTTP {r.status_code}: {sanitized}")

            data = r.json()
            self.rate_limited_streak = 0
            usage = data.get("usage") or {}
            self.tokens_in += int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
            self.tokens_out += int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
            content = _extract_text(data).strip()
            if not content:
                raise LLMError("empty response from LLM")
            # Re-attach the prefill so the visible string is a complete object.
            # Some providers echo it back, others don't — be tolerant of both.
            if assistant_prefill and not content.startswith(assistant_prefill.strip()[:1]):
                content = assistant_prefill + content
            try:
                return json.loads(content)
            except json.JSONDecodeError as exc:
                # Small models occasionally wrap in ```json fences or trail prose.
                stripped = content.strip("`").lstrip("json").strip()
                # Try to locate the outermost {...} substring as a last resort
                if "{" in stripped and "}" in stripped:
                    stripped = stripped[stripped.index("{") : stripped.rindex("}") + 1]
                try:
                    return json.loads(stripped)
                except json.JSONDecodeError:
                    raise LLMError("failed to parse LLM response as JSON") from exc
        self.rate_limited_streak += 1
        self.exhausted = self.rate_limited_streak >= MAX_STREAK
        raise LLMError("rate-limited out")
