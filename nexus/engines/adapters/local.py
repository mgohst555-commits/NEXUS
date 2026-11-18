"""Local Ollama chat API adapter."""
import json
import os
import urllib.error
import urllib.request

from nexus.engines.base import EngineUnavailableError, EngineError, EngineResponseError


class LocalEngine:
    name = "local"

    def __init__(self, model=None, base_url=None, timeout=120):
        self.model = model or os.getenv("NEXUS_LOCAL_MODEL")
        self.base_url = (
            base_url or os.getenv("NEXUS_LOCAL_URL", "http://127.0.0.1:11434")
        ).rstrip("/")
        self.timeout = timeout
        if not self.model:
            raise EngineUnavailableError("Local model is not configured.")
        if not self.base_url.startswith(("http://127.0.0.1", "http://localhost", "https://")):
            raise ValueError("Local engine URL must be loopback or HTTPS.")

    def generate(self, prompt, instructions=None):
        messages = []
        if instructions:
            messages.append({"role": "system", "content": instructions})
        messages.append({"role": "user", "content": prompt})

        request = urllib.request.Request(
            self.base_url + "/api/chat",
            data=json.dumps({
                "model": self.model,
                "messages": messages,
                "stream": False,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read(5 * 1024 * 1024 + 1)
        except (urllib.error.URLError, TimeoutError, OSError):
            raise EngineError("Local model service is unavailable or timed out.") from None

        if len(raw) > 5 * 1024 * 1024:
            raise EngineResponseError("Local response exceeded size limit.")
        try:
            data = json.loads(raw.decode("utf-8"))
            text = data["message"]["content"].strip()
        except (ValueError, UnicodeDecodeError, KeyError, TypeError, AttributeError):
            raise EngineResponseError("Local model returned an invalid response.") from None

        if not text:
            raise EngineResponseError("Local model returned empty output.")

        return {
            "provider": self.name,
            "model": self.model,
            "text": text,
            "input_tokens": data.get("prompt_eval_count", 0),
            "output_tokens": data.get("eval_count", 0),
        }
