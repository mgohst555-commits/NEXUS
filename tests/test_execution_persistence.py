import json
import tempfile
import unittest
from pathlib import Path

from nexus.execution.engine import Action, ExecutionEngine


class ExecutionPersistenceTests(unittest.TestCase):
    def test_history_survives_engine_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            audit_path = Path(temp) / "audit.jsonl"

            engine = ExecutionEngine(audit_path=audit_path)
            engine.register(Action(
                name="test.save",
                handler=lambda: "private-result",
                approval_required=False,
            ))
            result = engine.execute("test.save", actor="tester")
            self.assertEqual(result["status"], "succeeded_unverified")

            restarted = ExecutionEngine(audit_path=audit_path)
            history = restarted.history()

            self.assertEqual(len(history), 1)
            self.assertEqual(history[0]["action"], "test.save")
            self.assertEqual(history[0]["status"], "succeeded_unverified")

    def test_audit_log_does_not_store_result_contents(self):
        with tempfile.TemporaryDirectory() as temp:
            audit_path = Path(temp) / "audit.jsonl"
            engine = ExecutionEngine(audit_path=audit_path)
            engine.register(Action(
                name="test.private",
                handler=lambda: "SENSITIVE-RESULT-CONTENT",
                approval_required=False,
            ))
            engine.execute("test.private")

            content = audit_path.read_text()
            self.assertNotIn("SENSITIVE-RESULT-CONTENT", content)

    def test_each_execution_adds_one_audit_record(self):
        with tempfile.TemporaryDirectory() as temp:
            audit_path = Path(temp) / "audit.jsonl"
            engine = ExecutionEngine(audit_path=audit_path)
            engine.register(Action(
                name="test.repeat",
                handler=lambda: "ok",
                approval_required=False,
            ))

            engine.execute("test.repeat")
            engine.execute("test.repeat")

            records = [
                line for line in audit_path.read_text().splitlines()
                if line.strip()
            ]
            self.assertEqual(len(records), 2)
            for line in records:
                self.assertIsInstance(json.loads(line), dict)


    def test_rejects_corrupted_audit_log(self):
        with tempfile.TemporaryDirectory() as temp:
            audit_path = Path(temp) / "audit.jsonl"
            audit_path.write_text("{invalid json\\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                ExecutionEngine(audit_path=audit_path)

    def test_rejects_symlink_audit_path(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "target.jsonl"
            target.write_text("", encoding="utf-8")
            audit_path = Path(temp) / "audit.jsonl"
            audit_path.symlink_to(target)
            with self.assertRaises(ValueError):
                ExecutionEngine(audit_path=audit_path)

    def test_audit_failure_is_reported_after_action_runs(self):
        with tempfile.TemporaryDirectory() as temp:
            audit_path = Path(temp) / "audit.jsonl"
            calls = []
            engine = ExecutionEngine(audit_path=audit_path)
            engine.register(Action(
                name="test.audit_failure",
                handler=lambda: calls.append("executed"),
                approval_required=False,
            ))

            def fail_audit(record):
                raise OSError("simulated audit failure")

            engine._persist_record = fail_audit
            result = engine.execute("test.audit_failure")

            self.assertEqual(calls, ["executed"])
            self.assertEqual(result["status"], "audit_failed")
            self.assertFalse(result["verified"])
            self.assertEqual(result["error"], "AuditPersistenceError")


if __name__ == "__main__":
    unittest.main()
