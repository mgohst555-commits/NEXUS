"""NEXUS task classification, planning, and persistent orchestration."""
from nexus.core.task import Task

DOMAINS = {
    "software": [
        "app", "application", "software", "code", "program",
        "python", "android", "ios", "game", "api",
    ],
    "website": [
        "website", "webpage", "web app", "ecommerce", "landing page",
    ],
    "image": [
        "image", "photo", "picture", "logo", "illustration", "graphic",
    ],
    "video": [
        "video", "animation", "film", "movie", "clip",
    ],
    "document": [
        "document", "pdf", "book", "report", "spreadsheet",
        "presentation", "ebook",
    ],
    "engineering": [
        "cad", "3d model", "architecture", "engineering",
        "simulation", "circuit",
    ],
}


class Orchestrator:
    """Plan tasks and optionally persist and manage their lifecycle."""

    def __init__(self, task_store=None):
        self.task_store = task_store

    def _require_store(self):
        if self.task_store is None:
            raise RuntimeError(
                "Persistent task storage is not configured."
            )
        return self.task_store

    def classify(self, request: str) -> str:
        text = request.lower()
        matches = [
            domain
            for domain, keywords in DOMAINS.items()
            if any(keyword in text for keyword in keywords)
        ]

        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            return "multi_domain"
        return "general"

    def plan(self, request: str) -> Task:
        request = request.strip()
        if not request:
            raise ValueError("Task request cannot be empty.")

        domain = self.classify(request)
        steps = [
            "Understand and validate the request.",
            f"Identify required capabilities for: {domain}.",
            "Check available AI providers and production tools.",
            "Prepare an execution plan.",
            "Execute only when the required tools and permissions exist.",
            "Verify deliverables before reporting completion.",
        ]

        return Task(
            request=request,
            domain=domain,
            steps=steps,
        )

    def create_persistent_task(self, request: str) -> dict:
        """Plan a task and save it in the configured task store."""
        task = self.plan(request)
        return self._require_store().create(task)

    def get_persistent_task(self, task_id: str):
        """Retrieve a previously persisted task, or None if absent."""
        return self._require_store().get(task_id)

    def list_persistent_tasks(
        self,
        status=None,
        domain=None,
        limit=100,
        offset=0,
    ) -> list:
        """List persisted tasks with optional filters and pagination."""
        return self._require_store().list_tasks(
            status=status,
            domain=domain,
            limit=limit,
            offset=offset,
        )

    def update_task_status(
        self,
        task_id: str,
        new_status: str,
        expected_version=None,
    ) -> dict:
        """Apply a validated, version-aware task lifecycle transition."""
        return self._require_store().update_status(
            task_id,
            new_status,
            expected_version=expected_version,
        )
