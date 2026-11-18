"""Explicit agent capability contracts and controlled execution dispatch."""
from dataclasses import dataclass
from typing import Callable, Optional


class AgentRegistryError(RuntimeError):
    """Base exception for agent registry failures."""


class AgentNotFoundError(AgentRegistryError):
    """Raised when an agent does not exist."""


class AgentUnavailableError(AgentRegistryError):
    """Raised when an agent has no connected execution handler."""


class AgentCapabilityError(AgentRegistryError):
    """Raised when an agent lacks required capabilities."""


@dataclass(frozen=True)
class AgentSpec:
    """Describes an agent and the capabilities it explicitly supports."""

    name: str
    description: str
    capabilities: frozenset[str]
    handler: Optional[Callable] = None

    @property
    def available(self) -> bool:
        return callable(self.handler)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "capabilities": sorted(self.capabilities),
            "available": self.available,
        }


@dataclass(frozen=True)
class AgentResult:
    """Records the outcome returned by an actual agent handler."""

    agent: str
    status: str
    output: object

    def to_dict(self) -> dict:
        return {
            "agent": self.agent,
            "status": self.status,
            "output": self.output,
        }


class AgentRegistry:
    """Register agents, inspect capabilities, and dispatch real handlers."""

    def __init__(self):
        self._agents = {}

    @staticmethod
    def _validate_name(name):
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Agent name must be a non-empty string.")
        return name.strip().lower()

    @staticmethod
    def _validate_capabilities(capabilities):
        if isinstance(capabilities, str):
            raise TypeError("Capabilities must be an iterable of strings.")

        try:
            values = list(capabilities)
        except TypeError as exc:
            raise TypeError("Capabilities must be iterable.") from exc

        if not values:
            raise ValueError("At least one capability is required.")

        if any(
            not isinstance(item, str) or not item.strip()
            for item in values
        ):
            raise ValueError("Capabilities must be non-empty strings.")

        return frozenset(item.strip().lower() for item in values)

    def register(
        self,
        name,
        description,
        capabilities,
        handler=None,
        replace=False,
    ):
        normalized_name = self._validate_name(name)

        if not isinstance(description, str) or not description.strip():
            raise ValueError("Agent description must be non-empty.")

        normalized_capabilities = self._validate_capabilities(
            capabilities
        )

        if handler is not None and not callable(handler):
            raise TypeError("Agent handler must be callable.")

        if type(replace) is not bool:
            raise TypeError("replace must be a boolean.")

        if normalized_name in self._agents and not replace:
            raise ValueError(f"Agent already registered: {normalized_name}")

        spec = AgentSpec(
            name=normalized_name,
            description=description.strip(),
            capabilities=normalized_capabilities,
            handler=handler,
        )
        self._agents[normalized_name] = spec
        return spec.to_dict()

    def get(self, name):
        normalized_name = self._validate_name(name)
        spec = self._agents.get(normalized_name)

        if spec is None:
            raise AgentNotFoundError(
                f"Agent not found: {normalized_name}"
            )

        return spec.to_dict()

    def list_agents(self, available_only=False):
        if type(available_only) is not bool:
            raise TypeError("available_only must be a boolean.")

        agents = [
            spec.to_dict()
            for spec in self._agents.values()
            if not available_only or spec.available
        ]
        return sorted(agents, key=lambda item: item["name"])

    def find_capable(self, required_capabilities):
        required = self._validate_capabilities(required_capabilities)

        matches = [
            spec.to_dict()
            for spec in self._agents.values()
            if required.issubset(spec.capabilities)
        ]
        return sorted(matches, key=lambda item: item["name"])

    def dispatch(self, name, task, context=None):
        normalized_name = self._validate_name(name)
        spec = self._agents.get(normalized_name)

        if spec is None:
            raise AgentNotFoundError(
                f"Agent not found: {normalized_name}"
            )

        if not spec.available:
            raise AgentUnavailableError(
                f"Agent has no execution handler: {normalized_name}"
            )

        if not isinstance(task, dict):
            raise TypeError("Task must be a dictionary.")

        if context is None:
            context = {}
        if not isinstance(context, dict):
            raise TypeError("Execution context must be a dictionary.")

        output = spec.handler(task, context)

        return AgentResult(
            agent=normalized_name,
            status="completed",
            output=output,
        ).to_dict()


def create_default_registry():
    """Create the initial agent catalogue without pretending it can execute."""
    registry = AgentRegistry()

    registry.register(
        name="researcher",
        description="Research and evidence-gathering agent.",
        capabilities={"research", "analysis", "summarization"},
    )
    registry.register(
        name="writer",
        description="Writing, editing, and document-production agent.",
        capabilities={"writing", "editing", "summarization"},
    )
    registry.register(
        name="coder",
        description="Software development and code-review agent.",
        capabilities={"coding", "debugging", "testing"},
    )

    return registry
