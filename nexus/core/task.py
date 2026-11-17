from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4


@dataclass
class Task:
    request: str
    domain: str
    id: str = field(default_factory=lambda: str(uuid4()))
    status: str = "planned"
    steps: list[str] = field(default_factory=list)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self):
        return {
            "id": self.id,
            "request": self.request,
            "domain": self.domain,
            "status": self.status,
            "steps": self.steps,
            "created_at": self.created_at,
        }
