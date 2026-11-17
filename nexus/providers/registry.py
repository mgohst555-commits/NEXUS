import os


PROVIDERS = {
    "openai": {
        "environment_key": "OPENAI_API_KEY",
        "models": ["GPT models"],
    },
    "gemini": {
        "environment_key": "GEMINI_API_KEY",
        "models": ["Gemini models"],
    },
    "claude": {
        "environment_key": "ANTHROPIC_API_KEY",
        "models": ["Claude models"],
    },
    "manus": {
        "environment_key": "MANUS_API_KEY",
        "models": ["Manus agents"],
    },
}


def get_provider_status():
    results = {}

    for name, details in PROVIDERS.items():
        configured = bool(os.getenv(details["environment_key"]))
        results[name] = {
            "configured": configured,
            "environment_key": details["environment_key"],
            "models": details["models"],
            "connection": (
                "credentials_present" if configured
                else "not_configured"
            ),
        }

    return results
