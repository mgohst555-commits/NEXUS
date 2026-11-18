import tempfile
import unittest
from pathlib import Path

from nexus.security.identity import IdentityStore, Principal


class IdentityStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "identity.sqlite3"
        self.store = IdentityStore(self.database, session_ttl=120)
        self.owner = self.store.enroll_owner(
            "Owner@example.com",
            "a-long-test-password-123",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_enrolls_single_owner(self):
        self.assertEqual(self.owner.email, "owner@example.com")
        self.assertEqual(self.owner.role, "owner")
        self.assertIsInstance(self.owner, Principal)

    def test_rejects_second_owner_enrollment(self):
        with self.assertRaises(ValueError):
            self.store.enroll_owner(
                "other@example.com",
                "another-long-password-123",
            )

    def test_rejects_weak_password(self):
        with self.assertRaises(ValueError):
            self.store.enroll_owner("other@example.com", "short")

    def test_login_returns_session(self):
        session = self.store.authenticate(
            "OWNER@example.com",
            "a-long-test-password-123",
        )
        self.assertIsNotNone(session)
        self.assertEqual(session.principal.role, "owner")
        self.assertTrue(session.token)

    def test_rejects_wrong_password(self):
        self.assertIsNone(
            self.store.authenticate("owner@example.com", "incorrect-password")
        )

    def test_rejects_unknown_account(self):
        self.assertIsNone(
            self.store.authenticate("unknown@example.com", "some-password")
        )

    def test_session_authentication(self):
        session = self.store.authenticate(
            "owner@example.com",
            "a-long-test-password-123",
        )
        principal = self.store.authenticate_session(session.token)
        self.assertEqual(principal, self.owner)

    def test_revokes_session(self):
        session = self.store.authenticate(
            "owner@example.com",
            "a-long-test-password-123",
        )
        self.assertTrue(self.store.revoke_session(session.token))
        self.assertIsNone(self.store.authenticate_session(session.token))
        self.assertFalse(self.store.revoke_session(session.token))

    def test_unknown_session_is_rejected(self):
        self.assertIsNone(self.store.authenticate_session("not-a-session"))

    def test_session_survives_store_restart(self):
        session = self.store.authenticate(
            "owner@example.com",
            "a-long-test-password-123",
        )
        restarted = IdentityStore(self.database, session_ttl=120)
        self.assertEqual(
            restarted.authenticate_session(session.token),
            self.owner,
        )

    def test_password_is_not_stored_as_plaintext(self):
        import sqlite3

        with sqlite3.connect(self.database) as connection:
            row = connection.execute(
                "SELECT password_salt, password_hash FROM users"
            ).fetchone()

        self.assertNotIn(b"a-long-test-password-123", row)
        self.assertNotEqual(row[0], row[1])
        self.assertEqual(len(row[1]), 64)

    def test_expired_session_is_rejected(self):
        from unittest.mock import patch

        session = self.store.authenticate(
            "owner@example.com",
            "a-long-test-password-123",
        )
        with patch("nexus.security.identity.time.time",
                   return_value=session.expires_at + 1):
            self.assertIsNone(
                self.store.authenticate_session(session.token)
            )

    def test_database_permissions_are_private(self):
        self.assertEqual(self.database.stat().st_mode & 0o777, 0o600)

    def test_rejects_symlink_database(self):
        link = Path(self.temp.name) / "identity-link.sqlite3"
        link.symlink_to(self.database)
        with self.assertRaises(ValueError):
            IdentityStore(link)


    def test_approval_is_bound_to_owner_and_action(self):
        session = self.store.authenticate(
            "owner@example.com", "a-long-test-password-123"
        )
        token = self.store.issue_approval(session.token, "reports.export")

        self.assertFalse(
            self.store.consume_approval(
                token, self.owner.user_id + 1, "reports.export"
            )
        )
        self.assertFalse(
            self.store.consume_approval(
                token, self.owner.user_id, "billing.refund"
            )
        )
        self.assertTrue(
            self.store.consume_approval(
                token, self.owner.user_id, "reports.export"
            )
        )

    def test_approval_can_only_be_consumed_once(self):
        session = self.store.authenticate(
            "owner@example.com", "a-long-test-password-123"
        )
        token = self.store.issue_approval(session.token, "reports.export")

        self.assertTrue(
            self.store.consume_approval(
                token, self.owner.user_id, "reports.export"
            )
        )
        self.assertFalse(
            self.store.consume_approval(
                token, self.owner.user_id, "reports.export"
            )
        )

    def test_expired_approval_is_rejected(self):
        from unittest.mock import patch
        import time

        session = self.store.authenticate(
            "owner@example.com", "a-long-test-password-123"
        )
        now = time.time()
        token = self.store.issue_approval(
            session.token, "reports.export", approval_ttl=1
        )

        with patch(
            "nexus.security.identity.time.time",
            return_value=now + 2,
        ):
            self.assertFalse(
                self.store.consume_approval(
                    token, self.owner.user_id, "reports.export"
                )
            )

    def test_approval_requires_valid_owner_session(self):
        with self.assertRaises(ValueError):
            self.store.issue_approval(
                "invalid-session-token", "reports.export"
            )


if __name__ == "__main__":
    unittest.main()
