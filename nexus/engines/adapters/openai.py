"""OpenAI official Responses API adapter."""
import os

from nexus.engines.base import EngineUnavailableError, EngineResponseError
from nexus.engines.http import post_json


class OpenAIEngine:
    name = "openai"

    def __init__(self, model=None, api_key=None, timeout=60):
        self.model = model or os.getenv("OPENAI_MODEL")
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.timeout = timeout
        if not self.api_key or not self.model:
            raise EngineUnavailableError("OpenAI is not configured.")

    def generate(self, prompt, instructions=None):
        payload = {"model": self.model, "input": prompt}
        if instructions:
            payload["instructions"] = instructions

        data = post_json(
            "https://api.openai.com/v1/responses",
            payload,
            {"Authorization": f"Bearer {self.api_key}"},
            self.timeout,
        )
        parts = []
        for item in data.get("output", []):
            if isinstance(item, dict):
                for content in item.get("content", []):
                    if isinstance(content, dict) and content.get("type") == "output_text":
                        if isinstance(content.get("text"), str):
                            parts.append(content["text"])

        text = "\n".join(parts).strip()
        if not text:
            raise EngineResponseError("OpenAI returned no usable text.")

        usage = data.get("usage", {})
        return {
            "provider": self.name,
            "model": self.model,
            "text": text,
            "input_tokens": usage.get("input_tokens", 0),
            "output_tokens": usage.get("output_tokens", 0),
        }
