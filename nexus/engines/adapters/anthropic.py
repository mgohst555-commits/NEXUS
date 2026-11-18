"""Anthropic official Messages API adapter."""
import os

from nexus.engines.base import EngineUnavailableError, EngineResponseError
from nexus.engines.http import post_json


class AnthropicEngine:
    name = "anthropic"

    def __init__(self, model=None, api_key=None, timeout=60):
        self.model = model or os.getenv("ANTHROPIC_MODEL")
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        self.timeout = timeout
        if not self.api_key or not self.model:
            raise EngineUnavailableError("Anthropic is not configured.")

    def generate(self, prompt, instructions=None):
        payload = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": [{"role": "user", "content": prompt}],
        }
        if instructions:
            payload["system"] = instructions

        data = post_json(
            "https://api.anthropic.com/v1/messages",
            payload,
            {
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
            },
            self.timeout,
        )
        text = "\n".join(
            item.get("text", "")
            for item in data.get("content", [])
            if isinstance(item, dict) and item.get("type") == "text"
        ).strip()
        if not text:
            raise EngineResponseError("Anthropic returned no usable text.")

        usage = data.get("usage", {})
        return {
            "provider": self.name,
            "model": self.model,
            "text": text,
            "input_tokens": usage.get("input_tokens", 0),
            "output_tokens": usage.get("output_tokens", 0),
        }
