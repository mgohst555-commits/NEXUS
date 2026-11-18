import pytest

from nexus.core.task_store import TaskStore
from nexus.orchestration.orchestrator import Orchestrator


@pytest.fixture
def store(tmp_path):
    return TaskStore(tmp_path / "nexus_tasks.db")


@pytest.fixture
def orchestrator(store):
    return Orchestrator(task_store=store)


def test_existing_plan_api_still_returns_task():
    orchestrator = Orchestrator()

    task = orchestrator.plan("Build a Python application")

    assert task.request == "Build a Python application"
    assert task.domain == "software"
    assert task.status == "planned"
    assert len(task.steps) == 6


def test_persistent_task_creation(orchestrator, store):
    task = orchestrator.create_persistent_task(
        "Build a Python application"
    )

    assert task["request"] == "Build a Python application"
    assert task["domain"] == "software"
    assert task["status"] == "planned"
    assert len(task["steps"]) == 6
    assert store.get(task["id"]) == task


def test_persistent_task_can_be_retrieved(orchestrator):
    created = orchestrator.create_persistent_task(
        "Prepare a project report"
    )

    retrieved = orchestrator.get_persistent_task(created["id"])

    assert retrieved == created


def test_missing_persistent_task_returns_none(orchestrator):
    assert orchestrator.get_persistent_task("missing-task") is None


def test_list_persistent_tasks_with_filters(orchestrator):
    software = orchestrator.create_persistent_task(
        "Build a Python application"
    )
    orchestrator.create_persistent_task("Prepare a project report")

    results = orchestrator.list_persistent_tasks(
        domain="software"
    )

    assert len(results) == 1
    assert results[0]["id"] == software["id"]


def test_orchestrator_updates_task_lifecycle(orchestrator):
    task = orchestrator.create_persistent_task(
        "Build a Python application"
    )

    queued = orchestrator.update_task_status(
        task["id"],
        "queued",
        expected_version=1,
    )

    assert queued["status"] == "queued"
    assert queued["version"] == 2

    running = orchestrator.update_task_status(
        task["id"],
        "running",
        expected_version=2,
    )

    assert running["status"] == "running"
    assert running["version"] == 3


def test_orchestrator_rejects_invalid_transition(orchestrator):
    task = orchestrator.create_persistent_task(
        "Build a Python application"
    )

    with pytest.raises(ValueError, match="Invalid task transition"):
        orchestrator.update_task_status(task["id"], "completed")


def test_persistence_methods_require_configured_store():
    orchestrator = Orchestrator()

    with pytest.raises(RuntimeError, match="storage is not configured"):
        orchestrator.create_persistent_task("Build an application")

    with pytest.raises(RuntimeError, match="storage is not configured"):
        orchestrator.list_persistent_tasks()


def test_empty_request_is_not_persisted(orchestrator):
    with pytest.raises(ValueError, match="cannot be empty"):
        orchestrator.create_persistent_task("   ")

    assert orchestrator.list_persistent_tasks() == []


def test_persisted_task_survives_orchestrator_restart(tmp_path):
    database = tmp_path / "persistent.db"

    first = Orchestrator(TaskStore(database))
    created = first.create_persistent_task("Build a Python API")

    second = Orchestrator(TaskStore(database))
    retrieved = second.get_persistent_task(created["id"])

    assert retrieved == created
