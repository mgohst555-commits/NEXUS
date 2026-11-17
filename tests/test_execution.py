import tempfile
import unittest
from pathlib import Path

from nexus.execution.engine import (
    Action,
    ExecutionEngine,
    register_workspace_actions,
)
from nexus.execution.workspace import Workspace


class ExecutionEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = ExecutionEngine(approval_verifier=lambda approved_by, action, actor: approved_by == "owner")
        self.calls = []

    def test_register_action(self):
        action = Action(
            name="test.action",
            handler=lambda: "ok",
            approval_required=False,
        )
        self.engine.register(action)
        self.assertEqual(
            self.engine.registered_actions(), ["test.action"]
        )

    def test_rejects_invalid_action(self):
        with self.assertRaises(TypeError):
            self.engine.register("not an action")

    def test_rejects_duplicate_action(self):
        action = Action(
            name="test.action",
            handler=lambda: "ok",
        )
        self.engine.register(action)
        with self.assertRaises(ValueError):
            self.engine.register(action)

    def test_requires_approval(self):
        action = Action(
            name="test.action",
            handler=lambda: self.calls.append("ran"),
        )
        self.engine.register(action)
        result = self.engine.execute("test.action")
        self.assertEqual(result["status"], "approval_required")
        self.assertEqual(self.calls, [])

    def test_executes_approved_action(self):
        action = Action(
            name="test.action",
            handler=lambda: "completed",
        )
        self.engine.register(action)
        result = self.engine.execute(
            "test.action", approved_by="owner"
        )
        self.assertEqual(result["status"], "succeeded_unverified")
        self.assertEqual(result["result"], "completed")

    def test_rejects_missing_inputs(self):
        action = Action(
            name="test.action",
            handler=lambda value: value,
            required_fields=frozenset({"value"}),
            approval_required=False,
        )
        self.engine.register(action)
        with self.assertRaises(ValueError):
            self.engine.execute("test.action")

    def test_rejects_unexpected_inputs(self):
        action = Action(
            name="test.action",
            handler=lambda value: value,
            required_fields=frozenset({"value"}),
            approval_required=False,
        )
        self.engine.register(action)
        with self.assertRaises(ValueError):
            self.engine.execute(
                "test.action", {"value": 1, "extra": 2}
            )

    def test_rejects_unknown_action(self):
        with self.assertRaises(ValueError):
            self.engine.execute("missing.action")

    def test_records_handler_failure(self):
        def fail():
            raise RuntimeError("private error")

        self.engine.register(Action(
            name="test.failure",
            handler=fail,
            approval_required=False,
        ))
        result = self.engine.execute("test.failure")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"], "RuntimeError")
        self.assertNotIn("private error", str(result))

    def test_verifies_successful_result(self):
        self.engine.register(Action(
            name="test.verify",
            handler=lambda: 42,
            approval_required=False,
            verifier=lambda result, inputs: result == 42,
        ))
        result = self.engine.execute("test.verify")
        self.assertEqual(result["status"], "succeeded_verified")
        self.assertTrue(result["verified"])

    def test_rejects_failed_verification(self):
        self.engine.register(Action(
            name="test.verify",
            handler=lambda: 42,
            approval_required=False,
            verifier=lambda result, inputs: False,
        ))
        result = self.engine.execute("test.verify")
        self.assertEqual(result["status"], "verification_failed")
        self.assertFalse(result["verified"])

    def test_records_execution_history(self):
        self.engine.register(Action(
            name="test.history",
            handler=lambda: "done",
            approval_required=False,
        ))
        self.engine.execute("test.history")
        history = self.engine.history()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["action"], "test.history")
        self.assertIsNotNone(history[0]["finished_at"])

    def test_workspace_actions(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Workspace(Path(temp) / "project")
            engine = ExecutionEngine(approval_verifier=lambda approved_by, action, actor: approved_by == "owner")
            register_workspace_actions(engine, workspace)

            result = engine.execute(
                "workspace.write_text",
                {
                    "relative_path": "hello.txt",
                    "content": "NEXUS works",
                },
                approved_by="owner",
            )
            self.assertEqual(
                result["status"], "succeeded_verified"
            )

            read_result = engine.execute(
                "workspace.read_text",
                {"relative_path": "hello.txt"},
                approved_by="owner",
            )
            self.assertEqual(
                read_result["result"], "NEXUS works"
            )

            list_result = engine.execute(
                "workspace.list_files",
                approved_by="owner",
            )
            self.assertIn("hello.txt", list_result["result"])


if __name__ == "__main__":
    unittest.main()
