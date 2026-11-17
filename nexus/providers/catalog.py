import os


PROVIDERS = {
    "openai": {
        "key_env": "OPENAI_API_KEY",
        "model_env": "OPENAI_MODEL",
        "capabilities": [
            "reasoning", "coding", "writing", "vision",
            "multimodal", "general"
        ],
    },
    "gemini": {
        "key_env": "GEMINI_API_KEY",
        "model_env": "GEMINI_MODEL",
        "capabilities": [
            "reasoning", "coding", "writing", "vision",
            "multimodal", "research", "general"
        ],
    },
    "claude": {
        "key_env": "ANTHROPIC_API_KEY",
        "model_env": "ANTHROPIC_MODEL",
        "capabilities": [
            "reasoning", "coding", "writing", "analysis", "general"
        ],
    },
    "manus": {
        "key_env": "MANUS_API_KEY",
        "model_env": "MANUS_MODEL",
        "capabilities": [
            "research", "browser", "workflow", "general"
        ],
    },
}


def get_catalog():
    catalog = {}

    for name, details in PROVIDERS.items():
        key_present = bool(os.getenv(details["key_env"]))
        model = os.getenv(details["model_env"], "").strip()

        catalog[name] = {
            "credentials_present": key_present,
            "model_configured": bool(model),
            "model": model or None,
            "capabilities": details["capabilities"],
            "ready_for_routing": key_present and bool(model),
        }

    return catalog
