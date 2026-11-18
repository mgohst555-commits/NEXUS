import sqlite3

import pytest

from nexus.core.task import Task
from nexus.core.task_store import (
    ConcurrentUpdateError,
    TaskStore,
)


@pytest.fixture
def store(tmp_path):
    return TaskStore(tmp_path / "nexus.db")


@pytest.fixture
def task():
    return Task(
        request="Prepare a customer report",
        domain="document",
        steps=["Collect information", "Prepare report"],
    )


def test_create_and_retrieve_task(store, task):
    created = store.create(task)
    retrieved = store.get(task.id)

    assert retrieved == created
    assert retrieved["request"] == "Prepare a customer report"
    assert retrieved["domain"] == "document"
    assert retrieved["status"] == "planned"
    assert retrieved["steps"] == [
        "Collect information",
        "Prepare report",
    ]
    assert retrieved["version"] == 1


def test_tasks_survive_store_restart(tmp_path, task):
    database = tmp_path / "persistent.db"

    TaskStore(database).create(task)
    restarted = TaskStore(database)

    assert restarted.get(task.id)["request"] == task.request


def test_duplicate_task_is_rejected(store, task):
    store.create(task)

    with pytest.raises(ValueError, match="already exists"):
        store.create(task)


def test_status_transitions_and_versioning(store, task):
    store.create(task)

    queued = store.update_status(
        task.id,
        "queued",
        expected_version=1,
    )
    assert queued["status"] == "queued"
    assert queued["version"] == 2

    running = store.update_status(
        task.id,
        "running",
        expected_version=2,
    )
    assert running["status"] == "running"
    assert running["version"] == 3

    completed = store.update_status(
        task.id,
        "completed",
        expected_version=3,
    )
    assert completed["status"] == "completed"
    assert completed["version"] == 4


def test_invalid_transition_is_rejected(store, task):
    store.create(task)

    with pytest.raises(ValueError, match="Invalid task transition"):
        store.update_status(task.id, "completed")

    assert store.get(task.id)["status"] == "planned"


def test_terminal_tasks_cannot_be_reopened(store, task):
    store.create(task)
    store.update_status(task.id, "queued")
    store.update_status(task.id, "running")
    store.update_status(task.id, "completed")

    with pytest.raises(ValueError, match="Invalid task transition"):
        store.update_status(task.id, "running")


def test_stale_version_is_rejected(store, task):
    store.create(task)
    store.update_status(task.id, "queued", expected_version=1)

    with pytest.raises(ConcurrentUpdateError):
        store.update_status(task.id, "running", expected_version=1)


def test_unknown_task_raises_key_error(store):
    with pytest.raises(KeyError):
        store.update_status("missing-task", "queued")


def test_filters_and_pagination(store):
    first = Task(request="Write report", domain="document")
    second = Task(request="Build website", domain="website")
    third = Task(request="Write proposal", domain="document")

    store.create(first)
    store.create(second)
    store.create(third)

    documents = store.list_tasks(domain="document")
    assert len(documents) == 2

    page = store.list_tasks(limit=1, offset=1)
    assert len(page) == 1

    store.update_status(first.id, "queued")
    queued = store.list_tasks(status="queued")
    assert [item["id"] for item in queued] == [first.id]


def test_invalid_task_input_is_rejected(store):
    with pytest.raises(TypeError):
        store.create({"request": "not a Task"})


def test_invalid_limit_is_rejected(store):
    with pytest.raises(ValueError):
        store.list_tasks(limit=0)


def test_database_permissions_are_restricted(tmp_path):
    database = tmp_path / "secure.db"
    TaskStore(database)

    assert database.stat().st_mode & 0o777 == 0o600


def test_database_schema_has_version_and_indexes(tmp_path):
    database = tmp_path / "schema.db"
    TaskStore(database)

    with sqlite3.connect(database) as connection:
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(tasks)")
        }
        indexes = {
            row[1]
            for row in connection.execute("PRAGMA index_list(tasks)")
        }

    assert "version" in columns
    assert "tasks_status_created" in indexes
    assert "tasks_domain" in indexes
