import json
import sys

from nexus.orchestration.orchestrator import Orchestrator
from nexus.providers.registry import get_provider_status


def main():
    if len(sys.argv) < 2:
        print("Usage: python -m nexus \"Describe your task\"")
        return

    request = " ".join(sys.argv[1:])

    try:
        task = Orchestrator().plan(request)

        result = {
            "system": "NEXUS",
            "version": "0.1.0",
            "mode": "planning_only",
            "task": task.to_dict(),
            "providers": get_provider_status(),
            "execution_note": (
                "This version creates and classifies plans. "
                "It does not yet execute external AI tasks."
            ),
        }

        print(json.dumps(result, indent=2, ensure_ascii=False))

    except ValueError as error:
        print(f"ERROR: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
