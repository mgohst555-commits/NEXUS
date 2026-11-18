"""Disabled Manus adapter slot; no API is assumed or fabricated."""
from nexus.engines.base import EngineUnavailableError


class ManusEngine:
    name = "manus"
    enabled = False

    def __init__(self, *args, **kwargs):
        raise EngineUnavailableError(
            "Manus integration is disabled until an official supported API is verified."
        )
