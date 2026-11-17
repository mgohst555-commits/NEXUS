import json
import sys

from nexus.orchestration.orchestrator import Orchestrator
from nexus.providers.catalog import get_catalog
from nexus.providers.router import ModelRouter


def main():
    if len(sys.argv) < 2:
        print('Usage: python -m nexus.route "Describe a task"')
        raise SystemExit(1)

    request = " ".join(sys.argv[1:]).strip()

    try:
        task = Orchestrator().plan(request)
        route = ModelRouter().select(task.domain)

        result = {
            "system": "NEXUS",
            "request": request,
            "domain": task.domain,
            "provider_catalog": get_catalog(),
            "routing": route,
            "execution": "not_started",
        }

        print(json.dumps(result, indent=2, ensure_ascii=False))

    except (ValueError, OSError, json.JSONDecodeError) as error:
        print(f"NEXUS ROUTER ERROR: {error}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
