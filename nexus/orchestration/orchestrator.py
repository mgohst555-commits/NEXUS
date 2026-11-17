from nexus.core.task import Task


DOMAINS = {
    "software": [
        "app", "application", "software", "code", "program",
        "python", "android", "ios", "game", "api"
    ],
    "website": [
        "website", "webpage", "web app", "ecommerce", "landing page"
    ],
    "image": [
        "image", "photo", "picture", "logo", "illustration", "graphic"
    ],
    "video": [
        "video", "animation", "film", "movie", "clip"
    ],
    "document": [
        "document", "pdf", "book", "report", "spreadsheet",
        "presentation", "ebook"
    ],
    "engineering": [
        "cad", "3d model", "architecture", "engineering",
        "simulation", "circuit"
    ],
}


class Orchestrator:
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
