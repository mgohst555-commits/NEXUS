import pytest

from nexus.agents import (
    AgentNotFoundError,
    AgentRegistry,
    AgentUnavailableError,
    create_default_registry,
)


def test_default_registry_contains_specialized_agents():
    registry = create_default_registry()

    agents = registry.list_agents()

    assert [agent["name"] for agent in agents] == [
        "coder",
        "researcher",
        "writer",
    ]


def test_default_agents_declare_explicit_capabilities():
    registry = create_default_registry()

    assert "coding" in registry.get("coder")["capabilities"]
    assert "research" in registry.get("researcher")["capabilities"]
    assert "writing" in registry.get("writer")["capabilities"]


def test_default_agents_are_not_claimed_as_executable():
    registry = create_default_registry()

    assert registry.list_agents(available_only=True) == []
    assert all(
        not agent["available"]
        for agent in registry.list_agents()
    )


def test_capability_search_returns_matching_agents():
    registry = create_default_registry()

    matches = registry.find_capable({"writing", "summarization"})

    assert [agent["name"] for agent in matches] == ["writer"]


def test_capability_search_can_return_multiple_agents():
    registry = create_default_registry()

    matches = registry.find_capable({"summarization"})

    assert {agent["name"] for agent in matches} == {
        "researcher",
        "writer",
    }


def test_register_real_handler_and_dispatch():
    registry = AgentRegistry()

    def writer_handler(task, context):
        return {
            "text": f"Draft: {task['request']}",
            "language": context.get("language", "English"),
        }

    registry.register(
        "writer",
        "Test writing agent",
        {"writing", "editing"},
        handler=writer_handler,
    )

    result = registry.dispatch(
        "writer",
        {"request": "Prepare a project summary"},
        {"language": "English"},
    )

    assert result == {
        "agent": "writer",
        "status": "completed",
        "output": {
            "text": "Draft: Prepare a project summary",
            "language": "English",
        },
    }


def test_dispatch_rejects_agent_without_handler():
    registry = create_default_registry()

    with pytest.raises(AgentUnavailableError):
        registry.dispatch(
            "coder",
            {"request": "Build an application"},
        )


def test_dispatch_rejects_unknown_agent():
    registry = AgentRegistry()

    with pytest.raises(AgentNotFoundError):
        registry.dispatch("unknown", {"request": "Do work"})


def test_duplicate_registration_is_rejected():
    registry = AgentRegistry()
    registry.register("writer", "Writer", {"writing"})

    with pytest.raises(ValueError, match="already registered"):
        registry.register("writer", "Another writer", {"editing"})


def test_registration_can_explicitly_replace_agent():
    registry = AgentRegistry()
    registry.register("writer", "Writer", {"writing"})

    registry.register(
        "writer",
        "Updated writer",
        {"writing", "editing"},
        replace=True,
    )

    assert registry.get("writer")["description"] == "Updated writer"
    assert "editing" in registry.get("writer")["capabilities"]


@pytest.mark.parametrize(
    "name,description,capabilities",
    [
        ("", "Writer", {"writing"}),
        ("writer", "", {"writing"}),
        ("writer", "Writer", set()),
        ("writer", "Writer", {"writing", ""}),
        ("writer", "Writer", "writing"),
    ],
)
def test_invalid_agent_contract_is_rejected(
    name,
    description,
    capabilities,
):
    registry = AgentRegistry()

    with pytest.raises((TypeError, ValueError)):
        registry.register(name, description, capabilities)


def test_invalid_handler_is_rejected():
    registry = AgentRegistry()

    with pytest.raises(TypeError, match="callable"):
        registry.register(
            "writer",
            "Writer",
            {"writing"},
            handler="not-a-function",
        )


def test_dispatch_requires_dictionary_task():
    registry = AgentRegistry()
    registry.register(
        "writer",
        "Writer",
        {"writing"},
        handler=lambda task, context: "done",
    )

    with pytest.raises(TypeError, match="Task must be a dictionary"):
        registry.dispatch("writer", "not-a-dictionary")


def test_dispatch_requires_dictionary_context():
    registry = AgentRegistry()
    registry.register(
        "writer",
        "Writer",
        {"writing"},
        handler=lambda task, context: "done",
    )

    with pytest.raises(TypeError, match="context"):
        registry.dispatch(
            "writer",
            {"request": "Write"},
            context="invalid",
        )


def test_agent_handler_exception_is_not_hidden():
    registry = AgentRegistry()

    def failing_handler(task, context):
        raise RuntimeError("Execution failed")

    registry.register(
        "coder",
        "Coder",
        {"coding"},
        handler=failing_handler,
    )

    with pytest.raises(RuntimeError, match="Execution failed"):
        registry.dispatch("coder", {"request": "Build"})


def test_agent_names_are_normalized():
    registry = AgentRegistry()
    registry.register(" Writer ", "Writer", {"writing"})

    assert registry.get("WRITER")["name"] == "writer"
