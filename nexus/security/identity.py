"""Local-first owner identity and session management."""

from dataclasses import dataclass
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from pathlib import Path


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1


@dataclass(frozen=True)
class Principal:
    user_id: int
    email: str
    role: str


@dataclass(frozen=True)
class LoginSession:
    token: str
    principal: Principal
    expires_at: float


class IdentityStore:
    """SQLite-backed owner identity store.

    Enrollment is intended for trusted local bootstrap only.
    Raw session tokens are returned once and never stored.
    """

    def __init__(self, database_path, session_ttl=3600):
        if not isinstance(database_path, (str, Path)):
            raise TypeError("Database path must be path-like.")
        if type(session_ttl) is not int or session_ttl < 60:
            raise ValueError("Session lifetime must be at least 60 seconds.")

        self.database_path = Path(database_path)
        self.session_ttl = session_ttl
        self.database_path.parent.mkdir(parents=True, exist_ok=True)

        if self.database_path.is_symlink():
            raise ValueError("Database path cannot be a symbolic link.")
        if self.database_path.exists() and not self.database_path.is_file():
            raise ValueError("Database path must be a regular file.")

        with self._connect() as connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    email TEXT NOT NULL UNIQUE,
                    password_salt BLOB NOT NULL,
                    password_hash BLOB NOT NULL,
                    role TEXT NOT NULL CHECK(role = 'owner'),
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash BLOB PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id)
                        ON DELETE CASCADE,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS sessions_user_id
                    ON sessions(user_id);
                CREATE TABLE IF NOT EXISTS approvals (
                    token_hash BLOB PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id)
                        ON DELETE CASCADE,
                    action TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS approvals_user_id
                    ON approvals(user_id);
            """)
        self._secure_permissions()

    def _connect(self):
        connection = sqlite3.connect(
            self.database_path,
            timeout=10,
        )
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _secure_permissions(self):
        self.database_path.chmod(0o600)

    @staticmethod
    def _normalize_email(email):
        if not isinstance(email, str):
            raise ValueError("A valid email address is required.")
        normalized = email.strip().lower()
        if len(normalized) > 254 or not _EMAIL.fullmatch(normalized):
            raise ValueError("A valid email address is required.")
        return normalized

    @staticmethod
    def _validate_password(password):
        if not isinstance(password, str) or len(password) < 12:
            raise ValueError("Password must contain at least 12 characters.")
        if len(password) > 1024:
            raise ValueError("Password is too long.")

    @staticmethod
    def _hash_password(password, salt):
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=_SCRYPT_N,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
            dklen=64,
        )

    @staticmethod
    def _principal(row):
        return Principal(user_id=row[0], email=row[1], role=row[2])

    @staticmethod
    def _token_hash(token):
        return hashlib.sha256(token.encode("utf-8")).digest()

    def enroll_owner(self, email, password):
        """Create the sole owner account during local bootstrap."""
        normalized = self._normalize_email(email)
        self._validate_password(password)
        salt = secrets.token_bytes(16)
        password_hash = self._hash_password(password, salt)

        with self._connect() as connection:
            # Serialize first-time enrollment attempts across processes.
            connection.execute("BEGIN IMMEDIATE")
            count = connection.execute(
                "SELECT COUNT(*) FROM users"
            ).fetchone()[0]
            if count:
                raise ValueError("Owner enrollment is already complete.")

            cursor = connection.execute(
                """INSERT INTO users
                   (email, password_salt, password_hash, role, created_at)
                   VALUES (?, ?, ?, 'owner', ?)""",
                (normalized, salt, password_hash, time.time()),
            )
            user_id = cursor.lastrowid

        self._secure_permissions()
        return Principal(user_id, normalized, "owner")

    def authenticate(self, email, password):
        """Verify credentials and issue a random, expiring session."""
        try:
            normalized = self._normalize_email(email)
        except ValueError:
            return None

        if not isinstance(password, str) or len(password) > 1024:
            return None

        with self._connect() as connection:
            row = connection.execute(
                """SELECT id, email, password_salt, password_hash, role
                   FROM users WHERE email = ?""",
                (normalized,),
            ).fetchone()

        if row is None:
            return None

        candidate = self._hash_password(password, row[2])
        if not hmac.compare_digest(candidate, row[3]):
            return None

        now = time.time()
        token = secrets.token_urlsafe(32)
        expires_at = now + self.session_ttl

        with self._connect() as connection:
            connection.execute(
                """INSERT INTO sessions
                   (token_hash, user_id, created_at, expires_at)
                   VALUES (?, ?, ?, ?)""",
                (self._token_hash(token), row[0], now, expires_at),
            )

        self._secure_permissions()
        return LoginSession(
            token=token,
            principal=Principal(row[0], row[1], row[4]),
            expires_at=expires_at,
        )

    def authenticate_session(self, token):
        """Return an authenticated principal, or None for invalid sessions."""
        if not isinstance(token, str) or not token or len(token) > 256:
            return None

        now = time.time()
        with self._connect() as connection:
            row = connection.execute(
                """SELECT users.id, users.email, users.role,
                          sessions.expires_at
                   FROM sessions
                   JOIN users ON users.id = sessions.user_id
                   WHERE sessions.token_hash = ?""",
                (self._token_hash(token),),
            ).fetchone()

            if row is None:
                return None
            if row[3] <= now:
                connection.execute(
                    "DELETE FROM sessions WHERE token_hash = ?",
                    (self._token_hash(token),),
                )
                return None

        return self._principal(row[:3])

    def issue_approval(self, session_token, action, approval_ttl=60):
        """Issue a short-lived approval bound to the owner and exact action."""
        if (
            not isinstance(action, str)
            or not re.fullmatch(
                r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*", action
            )
        ):
            raise ValueError("A valid action name is required.")

        if type(approval_ttl) is not int or not 1 <= approval_ttl <= 300:
            raise ValueError("Approval lifetime must be between 1 and 300 seconds.")

        if not isinstance(session_token, str) or not session_token or len(session_token) > 256:
            raise ValueError("A valid owner session is required.")

        now = time.time()
        token = secrets.token_urlsafe(32)
        expires_at = now + approval_ttl

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """SELECT users.id, users.role, sessions.expires_at
                   FROM sessions
                   JOIN users ON users.id = sessions.user_id
                   WHERE sessions.token_hash = ?""",
                (self._token_hash(session_token),),
            ).fetchone()

            if row is None or row[1] != "owner" or row[2] <= now:
                raise ValueError("A valid authenticated owner session is required.")

            connection.execute(
                """INSERT INTO approvals
                   (token_hash, user_id, action, created_at, expires_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (self._token_hash(token), row[0], action, now, expires_at),
            )
            connection.execute(
                "DELETE FROM approvals WHERE expires_at <= ?", (now,)
            )

        self._secure_permissions()
        return token

    def consume_approval(self, approval_token, user_id, action):
        """Atomically consume a matching approval exactly once."""
        if (
            not isinstance(approval_token, str)
            or not approval_token
            or len(approval_token) > 256
            or type(user_id) is not int
            or user_id <= 0
            or not isinstance(action, str)
        ):
            return False

        now = time.time()
        token_hash = self._token_hash(approval_token)

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """SELECT user_id, action, expires_at
                   FROM approvals WHERE token_hash = ?""",
                (token_hash,),
            ).fetchone()

            if row is None:
                return False

            if row[2] <= now:
                connection.execute(
                    "DELETE FROM approvals WHERE token_hash = ?",
                    (token_hash,),
                )
                return False

            if row[0] != user_id or row[1] != action:
                return False

            cursor = connection.execute(
                "DELETE FROM approvals WHERE token_hash = ?",
                (token_hash,),
            )
            return cursor.rowcount == 1

    def revoke_session(self, token):
        """Revoke a session token. Returns True only if one existed."""
        if not isinstance(token, str) or not token or len(token) > 256:
            return False

        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM sessions WHERE token_hash = ?",
                (self._token_hash(token),),
            )
            return cursor.rowcount == 1
