import pytest

KEYS = ["OPENAI_API_KEY", "OPENAI_MODEL", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL",
        "GEMINI_API_KEY", "GEMINI_MODEL", "MANUS_API_KEY", "MANUS_MODEL"]


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
