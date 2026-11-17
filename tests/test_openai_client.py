import json
import unittest
from unittest.mock import patch

from nexus.providers.clients.openai_client import (
    OpenAIResponsesClient,
    ProviderError,
)


class FakeResponse:
    def __init__(self, data, headers=None):
        self.data = json.dumps(data).encode("utf-8")
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.data[:size]


class OpenAIClientTests(unittest.TestCase):

    def setUp(self):
        self.client = OpenAIResponsesClient(
            api_key="test-secret",
            model="test-model",
        )

    @patch("urllib.request.urlopen")
    def test_successful_response(self, mock_urlopen):
        mock_urlopen.return_value = FakeResponse(
            {
                "output": [{
                    "type": "message",
                    "content": [{
                        "type": "output_text",
                        "text": "NEXUS connection test passed."
                    }]
                }]
            },
            {"x-request-id": "test-request-123"},
        )

        result = self.client.generate("Test NEXUS")

        self.assertEqual(
            result["text"], "NEXUS connection test passed."
        )
        self.assertTrue(result["verified_response"])
        self.assertEqual(result["request_id"], "test-request-123")

        request = mock_urlopen.call_args.args[0]
        self.assertEqual(request.full_url, self.client.ENDPOINT)
        self.assertEqual(
            request.get_header("Authorization"),
            "Bearer test-secret",
        )

    def test_missing_credentials_rejected(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ProviderError):
                OpenAIResponsesClient(api_key="", model="test-model")

    def test_missing_model_rejected(self):
        with self.assertRaises(ProviderError):
            OpenAIResponsesClient(api_key="test-secret", model="")

    def test_empty_prompt_rejected(self):
        with self.assertRaises(ValueError):
            self.client.generate(" ")

    @patch("urllib.request.urlopen")
    def test_empty_provider_output_rejected(self, mock_urlopen):
        mock_urlopen.return_value = FakeResponse({"output": []})

        with self.assertRaises(ProviderError):
            self.client.generate("Test")

    @patch("urllib.request.urlopen")
    def test_network_failure_handled(self, mock_urlopen):
        from urllib.error import URLError

        mock_urlopen.side_effect = URLError("network unavailable")

        with self.assertRaises(ProviderError):
            self.client.generate("Test")


if __name__ == "__main__":
    unittest.main()
