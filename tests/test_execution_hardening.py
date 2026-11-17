import unittest

from nexus.execution.engine import Action, ExecutionEngine


class ExecutionHardeningTests(unittest.TestCase):
    def setUp(self):
        self.engine = ExecutionEngine()

    def test_rejects_whitespace_only_action_name(self):
        action = Action(
            name="   ",
            handler=lambda: "ok",
        )
        with self.assertRaises(ValueError):
            self.engine.register(action)

    def test_rejects_malformed_action_name(self):
        action = Action(
            name="workspace..write",
            handler=lambda: "ok",
        )
        with self.assertRaises(ValueError):
            self.engine.register(action)

    def test_rejects_non_string_input_field(self):
        action = Action(
            name="test.action",
            handler=lambda: "ok",
            required_fields=frozenset({123}),
        )
        with self.assertRaises(ValueError):
            self.engine.register(action)

    def test_rejects_invalid_input_field_name(self):
        action = Action(
            name="test.action",
            handler=lambda: "ok",
            required_fields=frozenset({"file path"}),
        )
        with self.assertRaises(ValueError):
            self.engine.register(action)



    def test_string_alone_cannot_approve_protected_action(self):
        calls = []
        self.engine.register(Action(
            name="test.protected",
            handler=lambda: calls.append("executed"),
        ))
        result = self.engine.execute(
            "test.protected",
            approved_by="owner",
        )
        self.assertEqual(result["status"], "approval_required")
        self.assertEqual(calls, [])

    def test_rejects_approval_when_verifier_denies(self):
        engine = ExecutionEngine(
            approval_verifier=lambda approved_by, action, actor: False
        )
        engine.register(Action(
            name="test.protected",
            handler=lambda: "executed",
        ))
        result = engine.execute(
            "test.protected",
            approved_by="owner",
        )
        self.assertEqual(result["status"], "approval_required")

    def test_accepts_approval_when_verifier_confirms(self):
        engine = ExecutionEngine(
            approval_verifier=lambda approved_by, action, actor: (
                approved_by == "verified-owner"
                and action == "test.protected"
            )
        )
        engine.register(Action(
            name="test.protected",
            handler=lambda: "executed",
        ))
        result = engine.execute(
            "test.protected",
            approved_by="verified-owner",
        )
        self.assertEqual(result["status"], "succeeded_unverified")

    def test_rejects_non_callable_approval_verifier(self):
        with self.assertRaises(TypeError):
            ExecutionEngine(approval_verifier="owner")

if __name__ == "__main__":
    unittest.main()
