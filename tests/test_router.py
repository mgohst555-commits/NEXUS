import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus.providers.router import ModelRouter


class RouterTests(unittest.TestCase):

    def make_router(self, profile):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "profiles.json"
        path.write_text(json.dumps(profile), encoding="utf-8")
        return ModelRouter(path)

    @patch("nexus.providers.router.get_catalog")
    def test_no_benchmark_never_invents_winner(self, mock_catalog):
        mock_catalog.return_value = {
            "openai": {
                "ready_for_routing": True,
                "model": "test-model",
                "capabilities": ["coding", "reasoning"],
            }
        }
        router = self.make_router({
            "strategy": "balanced",
            "minimum_quality": 0.75,
            "models": {},
        })
        result = router.select("software")
        self.assertEqual(result["status"], "no_verified_candidate")

    @patch("nexus.providers.router.get_catalog")
    def test_selects_qualified_model(self, mock_catalog):
        mock_catalog.return_value = {
            "openai": {
                "ready_for_routing": True,
                "model": "test-model",
                "capabilities": ["coding", "reasoning"],
            }
        }
        router = self.make_router({
            "strategy": "balanced",
            "minimum_quality": 0.75,
            "models": {
                "openai:test-model": {
                    "quality": 0.95,
                    "speed": 0.80,
                    "reliability": 0.90,
                }
            },
        })
        result = router.select("software")
        self.assertEqual(result["status"], "selected")
        self.assertEqual(result["selected"]["provider"], "openai")

    def test_rejects_invalid_strategy(self):
        with self.assertRaises(ValueError):
            self.make_router({
                "strategy": "guess",
                "minimum_quality": 0.75,
                "models": {},
            })


if __name__ == "__main__":
    unittest.main()
