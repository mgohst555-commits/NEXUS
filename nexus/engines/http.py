"""Bounded HTTP transport shared by official engine adapters."""
import json
import urllib.error
import urllib.request

from nexus.engines.base import EngineError, EngineResponseError


def post_json(url, payload, headers=None, timeout=60):
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("Remote engine endpoint must use HTTPS.")

    request_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if headers:
        request_headers.update(headers)

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=request_headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(5 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            message = "Authentication or permission rejected."
        elif exc.code == 429:
            message = "Provider rate limit or quota exceeded."
        else:
            message = f"Provider HTTP error {exc.code}."
        raise EngineError(message) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise EngineError("Provider connection failed or timed out.") from None

    if len(raw) > 5 * 1024 * 1024:
        raise EngineResponseError("Provider response exceeded size limit.")

    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise EngineResponseError("Provider returned invalid JSON.") from None

    if not isinstance(data, dict):
        raise EngineResponseError("Provider returned an invalid response.")

    return data
