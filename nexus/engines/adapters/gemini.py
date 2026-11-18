"""Google Gemini official generateContent API adapter."""
import os
import urllib.parse

from nexus.engines.base import EngineUnavailableError, EngineResponseError
from nexus.engines.http import post_json


class GeminiEngine:
    name = "gemini"

    def __init__(self, model=None, api_key=None, timeout=60):
        self.model = model or os.getenv("GEMINI_MODEL")
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.timeout = timeout
        if not self.api_key or not self.model:
            raise EngineUnavailableError("Gemini is not configured.")

    def generate(self, prompt, instructions=None):
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            + urllib.parse.quote(self.model, safe="")
            + ":generateContent"
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
        }
        if instructions:
            payload["systemInstruction"] = {
                "parts": [{"text": instructions}]
            }

        data = post_json(
            url,
            payload,
            {"x-goog-api-key": self.api_key},
            self.timeout,
        )
        candidates = data.get("candidates", [])
        parts = []
        if candidates and isinstance(candidates[0], dict):
            for part in candidates[0].get("content", {}).get("parts", []):
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    parts.append(part["text"])

        text = "\n".join(parts).strip()
        if not text:
            raise EngineResponseError("Gemini returned no usable text.")

        usage = data.get("usageMetadata", {})
        return {
            "provider": self.name,
            "model": self.model,
            "text": text,
            "input_tokens": usage.get("promptTokenCount", 0),
            "output_tokens": usage.get("candidatesTokenCount", 0),
        }
