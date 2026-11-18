from dataclasses import dataclass, field
import json
import os
import stat
from pathlib import Path
import keyword
import re
from datetime import datetime, timezone
from typing import Callable
from uuid import uuid4


def utc_now():
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Action:
    name: str
    handler: Callable
    required_fields: frozenset = field(default_factory=frozenset)
    optional_fields: frozenset = field(default_factory=frozenset)
    approval_required: bool = True
    verifier: Callable | None = None


@dataclass
class ExecutionRecord:
    id: str
    action: str
    actor: str
    status: str
    started_at: str
    finished_at: str | None = None
    result: object = None
    verified: bool = False
    error: str | None = None

    def to_dict(self):
        return {
            "id": self.id,
            "action": self.action,
            "actor": self.actor,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "result": self.result,
            "verified": self.verified,
            "error": self.error,
        }


class ExecutionEngine:
    def __init__(self, approval_verifier=None, audit_path=None, identity_store=None):
        if approval_verifier is not None and not callable(approval_verifier):
            raise TypeError("Approval verifier must be callable.")

        if audit_path is not None and not isinstance(
            audit_path, (str, os.PathLike)
        ):
            raise TypeError("Audit path must be path-like.")

        if identity_store is not None and not callable(
            getattr(identity_store, "authenticate_session", None)
        ):
            raise TypeError("Identity store must authenticate sessions.")
        if identity_store is not None and not callable(
            getattr(identity_store, "consume_approval", None)
        ):
            raise TypeError("Identity store must consume approval tokens.")

        self._actions = {}
        self._history = []
        # Retained for constructor compatibility only; it cannot authorize actions.
        self._approval_verifier = approval_verifier
        self._identity_store = identity_store
        self._audit_path = Path(audit_path) if audit_path is not None else None

        if self._audit_path is not None:
            self._audit_path.parent.mkdir(parents=True, exist_ok=True)
            self._load_history()

    def _load_history(self):
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW

        try:
            fd = os.open(self._audit_path, flags)
        except FileNotFoundError:
            return
        except OSError as exc:
            raise ValueError("Unable to safely open audit file.") from exc

        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("Audit path must be a regular file.")

            with os.fdopen(fd, "r", encoding="utf-8") as audit_file:
                fd = -1
                for number, line in enumerate(audit_file, 1):
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                        expected = {
                            "id", "action", "actor", "status",
                            "started_at", "finished_at", "verified", "error",
                        }
                        if not isinstance(data, dict) or set(data) != expected:
                            raise ValueError("Invalid audit record fields.")

                        for field_name in (
                            "id", "action", "actor", "started_at", "finished_at"
                        ):
                            if not isinstance(data[field_name], str) or not data[field_name]:
                                raise ValueError("Invalid audit record text field.")

                        allowed_statuses = {
                            "approval_required", "failed",
                            "succeeded_unverified", "succeeded_verified",
                            "verification_failed",
                        }
                        if data["status"] not in allowed_statuses:
                            raise ValueError("Invalid audit status.")
                        if type(data["verified"]) is not bool:
                            raise ValueError("Invalid verification field.")
                        if data["error"] is not None and not isinstance(data["error"], str):
                            raise ValueError("Invalid audit error field.")

                        self._history.append(ExecutionRecord(
                            id=data["id"],
                            action=data["action"],
                            actor=data["actor"],
                            status=data["status"],
                            started_at=data["started_at"],
                            finished_at=data["finished_at"],
                            result=None,
                            verified=data["verified"],
                            error=data["error"],
                        ))
                    except (ValueError, TypeError, KeyError) as exc:
                        raise ValueError(
                            f"Invalid audit record at line {number}."
                        ) from exc
        finally:
            if fd >= 0:
                os.close(fd)

    def _persist_record(self, record):
        if self._audit_path is None:
            return

        data = {
            "id": record.id,
            "action": record.action,
            "actor": record.actor,
            "status": record.status,
            "started_at": record.started_at,
            "finished_at": record.finished_at,
            "verified": record.verified,
            "error": record.error,
        }
        encoded = (
            json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode("utf-8")

        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW

        fd = os.open(self._audit_path, flags, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError("Audit destination is not a regular file.")
            os.fchmod(fd, 0o600)
            remaining = memoryview(encoded)
            while remaining:
                written = os.write(fd, remaining)
                if written <= 0:
                    raise OSError("Audit write did not complete.")
                remaining = remaining[written:]
            os.fsync(fd)
        finally:
            os.close(fd)

    def _complete(self, record):
        try:
            self._persist_record(record)
        except Exception:
            record.status = "audit_failed"
            record.verified = False
            record.error = "AuditPersistenceError"
        return record.to_dict()

    def register(self, action):
        if not isinstance(action, Action):
            raise TypeError("Expected an Action definition.")

        if not isinstance(action.name, str) or not re.fullmatch(
            r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*",
            action.name,
        ):
            raise ValueError("Action name must use valid lowercase segments.")

        if not callable(action.handler):
            raise ValueError("Action handler must be callable.")

        if action.verifier is not None and not callable(action.verifier):
            raise ValueError("Verifier must be callable.")

        if action.name in self._actions:
            raise ValueError("Action is already registered.")

        required = set(action.required_fields)
        optional = set(action.optional_fields)

        for field_name in required | optional:
            if (
                not isinstance(field_name, str)
                or not field_name.isidentifier()
                or keyword.iskeyword(field_name)
            ):
                raise ValueError("Action field names must be valid identifiers.")

        if required & optional:
            raise ValueError("Required and optional fields overlap.")

        self._actions[action.name] = action

    def registered_actions(self):
        return sorted(self._actions)

    def history(self):
        return [record.to_dict() for record in self._history]

    def execute(self, name, inputs=None, approved_by=None, actor="system", session_token=None, approval_token=None):
        if name not in self._actions:
            raise ValueError("Unknown action.")

        action = self._actions[name]

        if not isinstance(actor, str) or not actor.strip():
            raise ValueError("Actor must be a non-empty string.")

        if inputs is None:
            inputs = {}
        if not isinstance(inputs, dict):
            raise ValueError("Action inputs must be a dictionary.")

        payload = dict(inputs)
        supplied = set(payload)
        required = set(action.required_fields)
        allowed = required | set(action.optional_fields)

        if not required.issubset(supplied):
            raise ValueError("Required action inputs are missing.")
        if not supplied.issubset(allowed):
            raise ValueError("Unexpected action inputs supplied.")

        principal = None
        if self._identity_store is not None and session_token is not None:
            try:
                principal = self._identity_store.authenticate_session(session_token)
            except Exception as exc:
                record = ExecutionRecord(
                    id=str(uuid4()),
                    action=name,
                    actor="unauthenticated",
                    status="failed",
                    started_at=utc_now(),
                )
                self._history.append(record)
                record.error = "IdentityAuthenticationError:" + type(exc).__name__
                record.finished_at = utc_now()
                return self._complete(record)

        effective_actor = actor
        if self._identity_store is not None:
            effective_actor = (
                principal.email
                if principal is not None
                else "unauthenticated"
            )

        record = ExecutionRecord(
            id=str(uuid4()),
            action=name,
            actor=effective_actor,
            status="running",
            started_at=utc_now(),
        )
        self._history.append(record)

        if self._identity_store is not None and (
            principal is None or principal.role != "owner"
        ):
            record.status = "approval_required"
            record.error = "Authenticated owner session is required."
            record.finished_at = utc_now()
            return self._complete(record)

        if action.approval_required and self._identity_store is None:
            record.status = "approval_required"
            record.error = "Protected actions require an authenticated owner session."
            record.finished_at = utc_now()
            return self._complete(record)

        if action.approval_required:
            try:
                approved = self._identity_store.consume_approval(
                    approval_token, principal.user_id, name
                )
            except Exception as exc:
                record.status = "failed"
                record.error = "ApprovalVerificationError:" + type(exc).__name__
                record.finished_at = utc_now()
                return self._complete(record)

            if not approved:
                record.status = "approval_required"
                record.error = "A valid one-time action approval is required."
                record.finished_at = utc_now()
                return self._complete(record)

        try:
            result = action.handler(**payload)
            record.result = result
        except Exception as exc:
            record.status = "failed"
            record.error = type(exc).__name__
            record.finished_at = utc_now()
            return self._complete(record)

        if action.verifier is None:
            record.status = "succeeded_unverified"
        else:
            try:
                record.verified = action.verifier(result, payload) is True
                record.status = (
                    "succeeded_verified"
                    if record.verified
                    else "verification_failed"
                )
            except Exception as exc:
                record.status = "verification_failed"
                record.error = "VerifierError:" + type(exc).__name__

        record.finished_at = utc_now()
        return self._complete(record)

def register_workspace_actions(engine, workspace):
    from nexus.execution.workspace import Workspace

    if not isinstance(workspace, Workspace):
        raise TypeError("A valid Workspace instance is required.")

    engine.register(Action(
        name="workspace.write_text",
        handler=workspace.write_text,
        required_fields=frozenset({"relative_path", "content"}),
        verifier=lambda result, data: (
            result == data["relative_path"]
            and workspace.read_text(data["relative_path"]) == data["content"]
        ),
    ))

    engine.register(Action(
        name="workspace.read_text",
        handler=workspace.read_text,
        required_fields=frozenset({"relative_path"}),
        verifier=lambda result, data: isinstance(result, str),
    ))

    engine.register(Action(
        name="workspace.list_files",
        handler=workspace.list_files,
        verifier=lambda result, data: isinstance(result, list),
    ))
