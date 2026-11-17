import unittest

from nexus.orchestration.orchestrator import Orchestrator
from nexus.providers.registry import get_provider_status


class NEXUSTests(unittest.TestCase):

    def setUp(self):
        self.orchestrator = Orchestrator()

    def test_software_classification(self):
        self.assertEqual(
            self.orchestrator.classify("Build an Android application"),
            "software"
        )

    def test_website_classification(self):
        self.assertEqual(
            self.orchestrator.classify("Create a business website"),
            "website"
        )

    def test_image_classification(self):
        self.assertEqual(
            self.orchestrator.classify("Design a professional logo"),
            "image"
        )

    def test_multiple_domains(self):
        self.assertEqual(
            self.orchestrator.classify(
                "Create a website and produce a video"
            ),
            "multi_domain"
        )

    def test_task_creation(self):
        task = self.orchestrator.plan("Create a PDF report")
        self.assertEqual(task.domain, "document")
        self.assertEqual(task.status, "planned")
        self.assertTrue(task.id)

    def test_empty_request_rejected(self):
        with self.assertRaises(ValueError):
            self.orchestrator.plan(" ")

    def test_provider_registry(self):
        providers = get_provider_status()
        self.assertEqual(
            set(providers),
            {"openai", "gemini", "claude", "manus"}
        )


if __name__ == "__main__":
    unittest.main()
