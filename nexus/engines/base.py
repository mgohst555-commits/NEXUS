"""Shared contract for model-agnostic NEXUS engines."""
from abc import ABC, abstractmethod


class EngineError(RuntimeError):
    """Safe engine execution error."""


class EngineUnavailableError(EngineError):
    """Engine is not configured or cannot be used."""


class EngineResponseError(EngineError):
    """Engine returned an invalid or unusable response."""


class EngineAdapter(ABC):
    name = "base"

    def __init__(self, model, api_key=None, timeout=60):
        if not isinstance(model, str) or not model.strip():
            raise ValueError("Engine model must be configured.")
        if type(timeout) not in (int, float) or timeout <= 0:
            raise ValueError("Timeout must be positive.")
        self.model = model.strip()
        self.api_key = api_key
        self.timeout = timeout

    @abstractmethod
    def generate(self, prompt, instructions=None):
        """Return text, token usage, provider, and model metadata."""
