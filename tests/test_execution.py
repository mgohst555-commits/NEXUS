import tempfile
import unittest
from pathlib import Path

from nexus.execution.engine import (
    Action,
    ExecutionEngine,
    register_workspace_actions,
)
from nexus.execution.workspace import Workspace
from nexus.security.identity import IdentityStore


class ExecutionEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.identity = IdentityStore(Path(self.temp.name) / "identity.sqlite3")
        self.identity.enroll_owner("owner@example.com", "test-owner-password-123")
        self.session = self.identity.authenticate(
            "owner@example.com", "test-owner-password-123"
        )
        self.engine = ExecutionEngine(identity_store=self.identity)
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
            "test.action", session_token=self.session.token, approval_token=self.identity.issue_approval(self.session.token, "test.action")
        )
        self.assertEqual(result["status"], "succeeded_unverified")
        self.assertEqual(result["result"], "completed")

    def test_valid_session_without_approval_is_rejected(self):
        self.engine.register(Action(
            name="test.no_approval",
            handler=lambda: self.calls.append("ran"),
        ))
        result = self.engine.execute(
            "test.no_approval",
            session_token=self.session.token,
        )
        self.assertEqual(result["status"], "approval_required")
        self.assertEqual(self.calls, [])

    def test_approval_for_different_action_is_rejected(self):
        self.engine.register(Action(
            name="test.wrong_action",
            handler=lambda: self.calls.append("ran"),
        ))
        token = self.identity.issue_approval(
            self.session.token, "test.some_other_action"
        )
        result = self.engine.execute(
            "test.wrong_action",
            session_token=self.session.token,
            approval_token=token,
        )
        self.assertEqual(result["status"], "approval_required")
        self.assertEqual(self.calls, [])

    def test_approval_token_cannot_be_replayed(self):
        self.engine.register(Action(
            name="test.replay",
            handler=lambda: self.calls.append("ran"),
        ))
        token = self.identity.issue_approval(
            self.session.token, "test.replay"
        )
        first = self.engine.execute(
            "test.replay",
            session_token=self.session.token,
            approval_token=token,
        )
        second = self.engine.execute(
            "test.replay",
            session_token=self.session.token,
            approval_token=token,
        )
        self.assertEqual(first["status"], "succeeded_unverified")
        self.assertEqual(second["status"], "approval_required")
        self.assertEqual(self.calls, ["ran"])

    def test_authenticated_session_overrides_spoofed_actor(self):
        self.engine.register(Action(name="test.identity", handler=lambda: "ok"))
        result = self.engine.execute(
            "test.identity",
            actor="attacker",
            session_token=self.session.token,
            approval_token=self.identity.issue_approval(self.session.token, "test.identity"),
        )
        self.assertEqual(result["status"], "succeeded_unverified")
        self.assertEqual(result["actor"], "owner@example.com")

    def test_revoked_session_cannot_execute_protected_action(self):
        self.engine.register(Action(name="test.revoked", handler=lambda: "ran"))
        self.identity.revoke_session(self.session.token)
        result = self.engine.execute(
            "test.revoked", session_token=self.session.token
        )
        self.assertEqual(result["status"], "approval_required")
        self.assertEqual(result["actor"], "unauthenticated")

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
        result = self.engine.execute("test.failure", session_token=self.session.token)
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
        result = self.engine.execute("test.verify", session_token=self.session.token)
        self.assertEqual(result["status"], "succeeded_verified")
        self.assertTrue(result["verified"])

    def test_rejects_failed_verification(self):
        self.engine.register(Action(
            name="test.verify",
            handler=lambda: 42,
            approval_required=False,
            verifier=lambda result, inputs: False,
        ))
        result = self.engine.execute("test.verify", session_token=self.session.token)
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
            identity = IdentityStore(Path(temp) / "identity.sqlite3")
            identity.enroll_owner("owner@example.com", "test-owner-password-123")
            session = identity.authenticate(
                "owner@example.com", "test-owner-password-123"
            )
            engine = ExecutionEngine(identity_store=identity)
            register_workspace_actions(engine, workspace)

            result = engine.execute(
                "workspace.write_text",
                {
                    "relative_path": "hello.txt",
                    "content": "NEXUS works",
                },
                session_token=session.token,
                approval_token=identity.issue_approval(
                    session.token, "workspace.write_text"
                ),
            )
            self.assertEqual(result["status"], "succeeded_verified")

            read_result = engine.execute(
                "workspace.read_text",
                {"relative_path": "hello.txt"},
                session_token=session.token,
                approval_token=identity.issue_approval(
                    session.token, "workspace.read_text"
                ),
            )
            self.assertEqual(read_result["result"], "NEXUS works")

            list_result = engine.execute(
                "workspace.list_files",
                session_token=session.token,
                approval_token=identity.issue_approval(
                    session.token, "workspace.list_files"
                ),
            )
            self.assertIn("hello.txt", list_result["result"])


    def test_rejects_empty_actor(self):
        self.engine.register(Action(
            name="test.empty_actor",
            handler=lambda: self.calls.append("ran"),
            approval_required=False,
        ))
        with self.assertRaises(ValueError):
            self.engine.execute("test.empty_actor", actor="")

        self.assertEqual(self.calls, [])

    def test_rejects_whitespace_actor(self):
        self.engine.register(Action(
            name="test.whitespace_actor",
            handler=lambda: self.calls.append("ran"),
            approval_required=False,
        ))
        with self.assertRaises(ValueError):
            self.engine.execute("test.whitespace_actor", actor="   ")

        self.assertEqual(self.calls, [])

    def test_rejects_non_string_actor(self):
        self.engine.register(Action(
            name="test.invalid_actor",
            handler=lambda: self.calls.append("ran"),
            approval_required=False,
        ))
        with self.assertRaises(ValueError):
            self.engine.execute("test.invalid_actor", actor=None)

        self.assertEqual(self.calls, [])


    def test_authentication_exception_is_audited(self):
        def fail_authentication(token):
            raise RuntimeError("simulated identity failure")

        self.identity.authenticate_session = fail_authentication
        self.engine.register(Action(
            name="test.auth_exception",
            handler=lambda: self.calls.append("ran"),
            approval_required=False,
        ))

        result = self.engine.execute(
            "test.auth_exception",
            session_token=self.session.token,
        )

        self.assertEqual(result["status"], "failed")
        self.assertEqual(
            result["error"], "IdentityAuthenticationError:RuntimeError"
        )
        self.assertEqual(self.calls, [])

    def test_approval_exception_is_audited(self):
        def fail_approval(token, user_id, action):
            raise RuntimeError("simulated approval failure")

        self.identity.consume_approval = fail_approval
        self.engine.register(Action(
            name="test.approval_exception",
            handler=lambda: self.calls.append("ran"),
        ))

        result = self.engine.execute(
            "test.approval_exception",
            session_token=self.session.token,
            approval_token="test-token",
        )

        self.assertEqual(result["status"], "failed")
        self.assertEqual(
            result["error"], "ApprovalVerificationError:RuntimeError"
        )
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
