"""Persistent, transactional task storage for NEXUS."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from nexus.core.task import Task


class ConcurrentUpdateError(RuntimeError):
    """Raised when a task was modified by another operation."""


class TaskStore:
    """SQLite-backed task repository with versioned status transitions."""

    STATUSES = {
        "planned",
        "queued",
        "running",
        "completed",
        "failed",
        "cancelled",
    }

    TRANSITIONS = {
        "planned": {"queued", "cancelled", "failed"},
        "queued": {"running", "cancelled", "failed"},
        "running": {"completed", "failed", "cancelled"},
        "completed": set(),
        "failed": set(),
        "cancelled": set(),
    }

    def __init__(self, database_path):
        self.database_path = Path(database_path).expanduser()

        if self.database_path.exists() and self.database_path.is_symlink():
            raise ValueError("Database path cannot be a symbolic link.")

        self.database_path.parent.mkdir(parents=True, exist_ok=True)

        with closing(self._connect()) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    request TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    status TEXT NOT NULL
                        CHECK (status IN (
                            'planned', 'queued', 'running',
                            'completed', 'failed', 'cancelled'
                        )),
                    steps_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1
                        CHECK (version >= 1)
                );

                CREATE INDEX IF NOT EXISTS tasks_status_created
                    ON tasks(status, created_at);

                CREATE INDEX IF NOT EXISTS tasks_domain
                    ON tasks(domain);
                """
            )

        if self.database_path.exists():
            os.chmod(self.database_path, 0o600)

    def _connect(self):
        connection = sqlite3.connect(
            str(self.database_path),
            timeout=10,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _serialize(row):
        if row is None:
            return None

        return {
            "id": row["task_id"],
            "request": row["request"],
            "domain": row["domain"],
            "status": row["status"],
            "steps": json.loads(row["steps_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "version": row["version"],
        }

    def create(self, task):
        if not isinstance(task, Task):
            raise TypeError("Expected a Task instance.")

        if not isinstance(task.id, str) or not task.id.strip():
            raise ValueError("Task ID must be a non-empty string.")

        if not isinstance(task.request, str) or not task.request.strip():
            raise ValueError("Task request must be non-empty.")

        if not isinstance(task.domain, str) or not task.domain.strip():
            raise ValueError("Task domain must be non-empty.")

        if task.status != "planned":
            raise ValueError("New tasks must start in planned status.")

        if (
            not isinstance(task.steps, list)
            or any(not isinstance(step, str) for step in task.steps)
        ):
            raise ValueError("Task steps must be a list of strings.")

        if not isinstance(task.created_at, str) or not task.created_at:
            raise ValueError("Task creation timestamp is invalid.")

        now = task.created_at
        steps_json = json.dumps(
            task.steps,
            ensure_ascii=False,
            separators=(",", ":"),
        )

        with closing(self._connect()) as connection:
            with connection:
                try:
                    connection.execute(
                        """
                        INSERT INTO tasks (
                            task_id, request, domain, status,
                            steps_json, created_at, updated_at, version
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                        """,
                        (
                            task.id,
                            task.request,
                            task.domain,
                            task.status,
                            steps_json,
                            task.created_at,
                            now,
                        ),
                    )
                except sqlite3.IntegrityError as exc:
                    raise ValueError(
                        "Task already exists or violates storage constraints."
                    ) from exc

        return self.get(task.id)

    def get(self, task_id):
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError("Task ID must be non-empty.")

        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()

        return self._serialize(row)

    def list_tasks(self, status=None, domain=None, limit=100, offset=0):
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("Limit must be between 1 and 500.")

        if type(offset) is not int or offset < 0:
            raise ValueError("Offset cannot be negative.")

        if status is not None and status not in self.STATUSES:
            raise ValueError("Unknown task status.")

        if domain is not None and (
            not isinstance(domain, str) or not domain.strip()
        ):
            raise ValueError("Domain filter must be non-empty.")

        clauses = []
        parameters = []

        if status is not None:
            clauses.append("status = ?")
            parameters.append(status)

        if domain is not None:
            clauses.append("domain = ?")
            parameters.append(domain)

        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        parameters.extend([limit, offset])

        with closing(self._connect()) as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM tasks
                {where}
                ORDER BY created_at DESC, task_id ASC
                LIMIT ? OFFSET ?
                """,
                parameters,
            ).fetchall()

        return [self._serialize(row) for row in rows]

    def update_status(self, task_id, new_status, expected_version=None):
        if not isinstance(task_id, str) or not task_id.strip():
            raise ValueError("Task ID must be non-empty.")

        if new_status not in self.STATUSES:
            raise ValueError("Unknown task status.")

        if expected_version is not None and (
            type(expected_version) is not int or expected_version < 1
        ):
            raise ValueError("Expected version must be a positive integer.")

        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")

            row = connection.execute(
                "SELECT status, version FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()

            if row is None:
                raise KeyError(f"Task not found: {task_id}")

            if (
                expected_version is not None
                and row["version"] != expected_version
            ):
                raise ConcurrentUpdateError(
                    "Task version changed; reload before updating."
                )

            current_status = row["status"]

            if new_status == current_status:
                connection.commit()
                return self.get(task_id)

            if new_status not in self.TRANSITIONS[current_status]:
                raise ValueError(
                    f"Invalid task transition: "
                    f"{current_status} -> {new_status}"
                )

            cursor = connection.execute(
                """
                UPDATE tasks
                SET status = ?, updated_at = ?, version = version + 1
                WHERE task_id = ? AND version = ?
                """,
                (
                    new_status,
                    __import__("datetime").datetime.now(
                        __import__("datetime").timezone.utc
                    ).isoformat(),
                    task_id,
                    row["version"],
                ),
            )

            if cursor.rowcount != 1:
                raise ConcurrentUpdateError(
                    "Task changed during status update."
                )

            connection.commit()

        return self.get(task_id)
