import json
import os
import urllib.error
import urllib.request


class ProviderError(Exception):
    """Safe, user-facing provider communication error."""


class OpenAIResponsesClient:
    ENDPOINT = "https://api.openai.com/v1/responses"
    MAX_RESPONSE_BYTES = 5 * 1024 * 1024

    def __init__(self, api_key=None, model=None, timeout=60):
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.model = model or os.getenv("OPENAI_MODEL")
        self.timeout = timeout

        if not self.api_key:
            raise ProviderError("OpenAI API key is not configured.")

        if not self.model:
            raise ProviderError("OpenAI model is not configured.")

        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("Timeout must be a positive number.")

    def generate(self, prompt, instructions=None):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be a non-empty string.")

        payload = {
            "model": self.model,
            "input": prompt,
        }

        if instructions:
            if not isinstance(instructions, str):
                raise ValueError("Instructions must be text.")
            payload["instructions"] = instructions

        request = urllib.request.Request(
            self.ENDPOINT,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout
            ) as response:
                raw = response.read(self.MAX_RESPONSE_BYTES + 1)
                request_id = response.headers.get("x-request-id")

        except urllib.error.HTTPError as error:
            try:
                error_data = json.loads(
                    error.read(16384).decode("utf-8")
                )
                message = (
                    error_data.get("error", {}).get("message")
                    if isinstance(error_data, dict)
                    else None
                )
            except (ValueError, UnicodeDecodeError):
                message = None

            # Do not expose credentials or raw request details.
            if error.code in (401, 403):
                detail = "Authentication or permission rejected."
            elif error.code == 429:
                detail = "Rate limit or API quota exceeded."
            else:
                detail = message or "Provider returned an HTTP error."

            raise ProviderError(
                f"OpenAI request failed (HTTP {error.code}): {detail}"
            ) from None

        except urllib.error.URLError:
            raise ProviderError(
                "Could not connect to OpenAI. Check network connectivity."
            ) from None

        except TimeoutError:
            raise ProviderError("OpenAI request timed out.") from None

        if len(raw) > self.MAX_RESPONSE_BYTES:
            raise ProviderError("Provider response exceeded the size limit.")

        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ProviderError("Provider returned invalid JSON.") from None

        output_parts = []

        for item in data.get("output", []):
            if not isinstance(item, dict):
                continue

            for content in item.get("content", []):
                if (
                    isinstance(content, dict)
                    and content.get("type") == "output_text"
                    and isinstance(content.get("text"), str)
                ):
                    output_parts.append(content["text"])

        text = "\n".join(output_parts).strip()

        if not text:
            raise ProviderError(
                "OpenAI returned no usable text output."
            )

        return {
            "provider": "openai",
            "model": self.model,
            "text": text,
            "request_id": request_id,
            "verified_response": True,
        }
