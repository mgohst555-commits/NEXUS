import json
from pathlib import Path

from nexus.providers.catalog import get_catalog


PROFILE_PATH = Path(__file__).resolve().parents[2] / "config" / "model_profiles.json"

DOMAIN_CAPABILITIES = {
    "software": ["coding", "reasoning"],
    "website": ["coding", "reasoning"],
    "image": ["vision"],
    "video": ["vision"],
    "document": ["writing", "reasoning"],
    "engineering": ["reasoning"],
    "multi_domain": ["reasoning", "general"],
    "general": ["general"],
}


class ModelRouter:
    def __init__(self, profile_path=PROFILE_PATH):
        self.profile_path = Path(profile_path)
        self.profile = self._load_profile()

    def _load_profile(self):
        with self.profile_path.open("r", encoding="utf-8") as file:
            profile = json.load(file)

        strategy = profile.get("strategy")
        if strategy not in {"balanced", "fastest", "best_quality"}:
            raise ValueError("Unsupported routing strategy.")

        minimum_quality = profile.get("minimum_quality")
        if not isinstance(minimum_quality, (int, float)):
            raise ValueError("minimum_quality must be numeric.")
        if not 0 <= minimum_quality <= 1:
            raise ValueError("minimum_quality must be between 0 and 1.")

        if not isinstance(profile.get("models"), dict):
            raise ValueError("models must be a JSON object.")

        return profile

    def select(self, domain):
        required = set(DOMAIN_CAPABILITIES.get(domain, ["general"]))
        catalog = get_catalog()
        candidates = []

        for provider, details in catalog.items():
            if not details["ready_for_routing"]:
                continue

            if not required.issubset(set(details["capabilities"])):
                continue

            profile_key = f"{provider}:{details['model']}"
            metrics = self.profile["models"].get(profile_key)

            # Never invent quality or speed scores.
            if not isinstance(metrics, dict):
                continue

            quality = metrics.get("quality")
            speed = metrics.get("speed")
            reliability = metrics.get("reliability")

            values = [quality, speed, reliability]
            if any(
                not isinstance(value, (int, float)) or not 0 <= value <= 1
                for value in values
            ):
                continue

            if quality < self.profile["minimum_quality"]:
                continue

            if self.profile["strategy"] == "fastest":
                score = speed * 0.65 + quality * 0.25 + reliability * 0.10
            elif self.profile["strategy"] == "best_quality":
                score = quality * 0.65 + reliability * 0.25 + speed * 0.10
            else:
                score = quality * 0.45 + speed * 0.35 + reliability * 0.20

            candidates.append({
                "provider": provider,
                "model": details["model"],
                "score": round(score, 4),
                "measured_quality": quality,
                "measured_speed": speed,
                "measured_reliability": reliability,
            })

        if not candidates:
            return {
                "status": "no_verified_candidate",
                "strategy": self.profile["strategy"],
                "required_capabilities": sorted(required),
                "reason": (
                    "No configured model has sufficient verified benchmark "
                    "data and required capabilities."
                ),
                "candidates": [],
            }

        candidates.sort(key=lambda item: item["score"], reverse=True)

        return {
            "status": "selected",
            "strategy": self.profile["strategy"],
            "selected": candidates[0],
            "candidates": candidates,
        }
