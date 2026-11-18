"""Persistent engine performance, cost, and outcome measurements."""
import sqlite3
from pathlib import Path


class EngineMetrics:
    def __init__(self, database_path):
        self.path = Path(database_path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS engine_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    cost_usd REAL NOT NULL,
                    success INTEGER NOT NULL CHECK(success IN (0, 1)),
                    verified INTEGER NOT NULL CHECK(verified IN (0, 1)),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS engine_runs_lookup
                ON engine_runs(provider, model, task_type)
            """)

    def record(self, provider, model, task_type, latency_ms,
               cost_usd, success, verified):
        if not provider or not model or not task_type:
            raise ValueError("Provider, model, and task type are required.")
        if type(latency_ms) not in (int, float) or latency_ms < 0:
            raise ValueError("Latency must be non-negative.")
        if type(cost_usd) not in (int, float) or cost_usd < 0:
            raise ValueError("Cost must be non-negative.")
        if type(success) is not bool or type(verified) is not bool:
            raise ValueError("Outcome flags must be booleans.")

        with sqlite3.connect(self.path) as connection:
            connection.execute("""
                INSERT INTO engine_runs
                (provider, model, task_type, latency_ms, cost_usd, success, verified)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                provider, model, task_type, latency_ms, cost_usd,
                int(success), int(verified),
            ))

    def summary(self, provider, model, task_type):
        with sqlite3.connect(self.path) as connection:
            row = connection.execute("""
                SELECT COUNT(*), AVG(latency_ms), AVG(cost_usd),
                       AVG(success), AVG(verified)
                FROM engine_runs
                WHERE provider=? AND model=? AND task_type=?
            """, (provider, model, task_type)).fetchone()

        count, latency, cost, success, verified = row
        return {
            "runs": count,
            "average_latency_ms": latency,
            "average_cost_usd": cost,
            "success_rate": success,
            "verified_rate": verified,
        }
