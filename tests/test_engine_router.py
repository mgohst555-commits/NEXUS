import json
import pytest

from nexus.engines.base import EngineError, EngineUnavailableError
from nexus.engines.metrics import EngineMetrics
from nexus.engines.router import EngineRouter


class FakeEngine:
    def __init__(self, model, outputs, input_rate=0.0, output_rate=0.0):
        self.model = model
        self.outputs = list(outputs)
        self.input_cost_per_million = input_rate
        self.output_cost_per_million = output_rate

    def generate(self, prompt, instructions=None):
        result = self.outputs.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def response(text, input_tokens=100, output_tokens=50):
    return {
        "text": text,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }


def make_router(tmp_path, adapters, config=None):
    config_path = tmp_path / "routing.json"
    if config is None:
        config_path.write_text(
            (pytest.importorskip("pathlib").Path(__file__).parents[1]
             / "config" / "engine_routing.json").read_text(),
            encoding="utf-8",
        )
    else:
        config_path.write_text(json.dumps(config), encoding="utf-8")
    return EngineRouter(
        config_path=config_path,
        adapters=adapters,
        database_path=tmp_path / "metrics.db",
    )


def test_router_uses_configured_task_candidates_and_verifies(tmp_path):
    adapters = {
        "anthropic": FakeEngine("claude-test", [
            response("A complete proposed answer with enough detail."),
            response("PASS\nThe proposed answer is relevant and complete."),
        ]),
        "openai": FakeEngine("gpt-test", [
            response("PASS\nThe proposed answer is relevant and complete."),
        ]),
    }
    config = {
        "engines": {
            name: {
                "enabled": True, "base_score": score,
                "cost_weight": 0, "latency_weight": 0,
                "reliability_weight": 0,
            }
            for name, score in (("anthropic", 2), ("openai", 1))
        },
        "task_types": {
            "writing": {"candidates": ["anthropic", "openai"], "minimum_output_chars": 20},
            "verification": {"candidates": ["openai", "anthropic"], "minimum_output_chars": 20},
        },
        "verification": {"enabled": True, "task_type": "verification"},
    }
    router = make_router(tmp_path, adapters, config)

    result = router.generate("writing", "Write a useful explanation.")

    assert result["status"] == "verified"
    assert result["provider"] == "anthropic"
    assert result["verifier"] == "openai"
    assert result["attempts"][0]["status"] == "verified"


def test_router_falls_back_after_primary_engine_failure(tmp_path):
    adapters = {
        "anthropic": FakeEngine("claude-test", [EngineError("offline"), response("PASS\nThe fallback answer is acceptable.")]),
        "openai": FakeEngine("gpt-test", [
            response("A sufficiently complete fallback answer."),
        ]),
    }
    config = {
        "engines": {
            name: {
                "enabled": True, "base_score": score,
                "cost_weight": 0, "latency_weight": 0,
                "reliability_weight": 0,
            }
            for name, score in (("anthropic", 2), ("openai", 1))
        },
        "task_types": {
            "writing": {"candidates": ["anthropic", "openai"], "minimum_output_chars": 20},
            "verification": {"candidates": ["anthropic", "openai"], "minimum_output_chars": 20},
        },
        "verification": {"enabled": True, "task_type": "verification"},
    }
    router = make_router(tmp_path, adapters, config)

    result = router.generate("writing", "Prepare a written response.")

    assert result["status"] == "verified"
    assert result["provider"] == "openai"
    assert [attempt["engine"] for attempt in result["attempts"]] == [
        "anthropic", "openai"
    ]


def test_router_falls_back_when_output_is_too_weak(tmp_path):
    adapters = {
        "anthropic": FakeEngine("claude-test", [response("Too short"), response("PASS\nThis response meets the requirements.")]),
        "openai": FakeEngine("gpt-test", [
            response("A complete and sufficiently long response."),
        ]),
    }
    config = {
        "engines": {
            name: {
                "enabled": True, "base_score": score,
                "cost_weight": 0, "latency_weight": 0,
                "reliability_weight": 0,
            }
            for name, score in (("anthropic", 2), ("openai", 1))
        },
        "task_types": {
            "writing": {"candidates": ["anthropic", "openai"], "minimum_output_chars": 20},
            "verification": {"candidates": ["anthropic", "openai"], "minimum_output_chars": 20},
        },
        "verification": {"enabled": True, "task_type": "verification"},
    }
    router = make_router(tmp_path, adapters, config)

    result = router.generate("writing", "Write a detailed answer.")

    assert result["status"] == "verified"
    assert result["provider"] == "openai"


def test_failed_verification_triggers_fallback(tmp_path):
    adapters = {
        "anthropic": FakeEngine("claude-test", [
            response("A proposed answer that is long enough."),
            response("PASS\nThe alternative is accurate and relevant."),
        ]),
        "openai": FakeEngine("gpt-test", [
            response("FAIL\nThe answer contains unsupported claims."),
            response("A better alternative answer with sufficient detail."),
        ]),
    }
    config = {
        "engines": {
            name: {
                "enabled": True, "base_score": score,
                "cost_weight": 0, "latency_weight": 0,
                "reliability_weight": 0,
            }
            for name, score in (("anthropic", 2), ("openai", 1))
        },
        "task_types": {
            "writing": {"candidates": ["anthropic", "openai"], "minimum_output_chars": 20},
            "verification": {"candidates": ["anthropic", "openai"], "minimum_output_chars": 20},
        },
        "verification": {"enabled": True, "task_type": "verification"},
    }
    router = make_router(tmp_path, adapters, config)

    result = router.generate("writing", "Write a useful answer.")

    assert result["status"] == "verified"
    assert result["provider"] == "openai"
    assert result["attempts"][0]["status"] == "verification_failed"


def test_no_verifier_means_output_is_not_accepted(tmp_path):
    adapters = {
        "anthropic": FakeEngine("claude-test", [
            response("A long enough proposed answer.")
        ]),
    }
    config = {
        "engines": {
            "anthropic": {
                "enabled": True, "base_score": 1,
                "cost_weight": 0, "latency_weight": 0,
                "reliability_weight": 0,
            }
        },
        "task_types": {
            "writing": {"candidates": ["anthropic"], "minimum_output_chars": 20},
            "verification": {"candidates": ["anthropic"], "minimum_output_chars": 20},
        },
        "verification": {"enabled": True, "task_type": "verification"},
    }
    router = make_router(tmp_path, adapters, config)

    result = router.generate("writing", "Write something useful.")

    assert result["status"] == "unverified"
    assert result["text"] is None


def test_verification_can_be_disabled_explicitly(tmp_path):
    adapters = {
        "local": FakeEngine("local-test", [
            response("A complete answer without independent verification.")
        ]),
    }
    config = {
        "engines": {
            "local": {
                "enabled": True, "base_score": 1,
                "cost_weight": 0, "latency_weight": 0,
                "reliability_weight": 0,
            }
        },
        "task_types": {
            "cheap_fast": {"candidates": ["local"], "minimum_output_chars": 20},
        },
        "verification": {"enabled": False, "task_type": "verification"},
    }
    router = make_router(tmp_path, adapters, config)

    result = router.generate("cheap_fast", "Do a small task.")

    assert result["status"] == "verified"
    assert result["verifier"] is None


def test_engine_metrics_are_persisted_and_summarized(tmp_path):
    metrics = EngineMetrics(tmp_path / "metrics.db")
    metrics.record("openai", "test-model", "coding", 120, 0.02, True, True)
    metrics.record("openai", "test-model", "coding", 180, 0.04, False, False)

    summary = metrics.summary("openai", "test-model", "coding")

    assert summary["runs"] == 2
    assert summary["average_latency_ms"] == 150
    assert summary["average_cost_usd"] == pytest.approx(0.03)
    assert summary["success_rate"] == 0.5
    assert summary["verified_rate"] == 0.5


def test_metrics_reject_invalid_cost_and_latency(tmp_path):
    metrics = EngineMetrics(tmp_path / "metrics.db")

    with pytest.raises(ValueError):
        metrics.record("openai", "model", "coding", -1, 0, True, True)
    with pytest.raises(ValueError):
        metrics.record("openai", "model", "coding", 1, -1, True, True)


def test_router_uses_learned_reliability_in_scoring(tmp_path):
    adapters = {
        "openai": FakeEngine("gpt-test", []),
        "anthropic": FakeEngine("claude-test", []),
    }
    config = {
        "engines": {
            name: {
                "enabled": True, "base_score": 1,
                "cost_weight": 0, "latency_weight": 0,
                "reliability_weight": weight,
            }
            for name, weight in (("openai", 2), ("anthropic", 1))
        },
        "task_types": {
            "coding": {"candidates": ["openai", "anthropic"]},
        },
        "verification": {"enabled": False, "task_type": "verification"},
    }
    router = make_router(tmp_path, adapters, config)
    router.metrics.record("openai", "gpt-test", "coding", 100, 0, False, False)
    router.metrics.record("anthropic", "claude-test", "coding", 100, 0, True, True)

    assert router.candidates("coding") == ["anthropic", "openai"]


def test_router_rejects_unknown_task_type(tmp_path):
    router = make_router(tmp_path, {})
    with pytest.raises(ValueError, match="Unsupported task type"):
        router.candidates("unknown")


def test_router_rejects_empty_prompt(tmp_path):
    router = make_router(tmp_path, {})
    with pytest.raises(ValueError, match="Prompt"):
        router.generate("coding", "  ")


def test_router_reports_unavailable_when_no_adapters_exist(tmp_path):
    router = make_router(tmp_path, {})
    with pytest.raises(EngineUnavailableError):
        router.generate("coding", "Implement a feature.")


def test_router_does_not_accept_unverified_output(tmp_path):
    adapters = {
        "openai": FakeEngine("gpt-test", [
            response("A sufficiently long proposed answer."),
            response("FAIL\nThe output is incorrect."),
        ]),
    }
    config = {
        "engines": {
            "openai": {
                "enabled": True, "base_score": 1,
                "cost_weight": 0, "latency_weight": 0,
                "reliability_weight": 0,
            }
        },
        "task_types": {
            "writing": {"candidates": ["openai"], "minimum_output_chars": 20},
            "verification": {"candidates": ["openai"], "minimum_output_chars": 20},
        },
        "verification": {"enabled": True, "task_type": "verification"},
    }
    router = make_router(tmp_path, adapters, config)

    result = router.generate("writing", "Write an answer.")

    assert result["status"] == "unverified"
    assert result["text"] is None


def test_config_disables_manus_adapter():
    config_path = __import__("pathlib").Path(__file__).parents[1] / "config" / "engine_routing.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))

    assert config["engines"]["manus"]["enabled"] is False
    with pytest.raises(EngineUnavailableError):
        from nexus.engines.adapters.manus import ManusEngine
        ManusEngine()


def test_local_adapter_requires_model():
    from nexus.engines.adapters.local import LocalEngine

    with pytest.raises(EngineUnavailableError):
        LocalEngine(model=None)


def test_official_adapters_require_credentials():
    from nexus.engines.adapters.openai import OpenAIEngine
    from nexus.engines.adapters.anthropic import AnthropicEngine
    from nexus.engines.adapters.gemini import GeminiEngine

    with pytest.raises(EngineUnavailableError):
        OpenAIEngine(model="test", api_key="")
    with pytest.raises(EngineUnavailableError):
        AnthropicEngine(model="test", api_key="")
    with pytest.raises(EngineUnavailableError):
        GeminiEngine(model="test", api_key="")
