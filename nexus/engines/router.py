"""Configurable engine selection, fallback, verification, and metrics."""
import json
import os
import time
from pathlib import Path

from nexus.engines.base import EngineError, EngineUnavailableError
from nexus.engines.metrics import EngineMetrics


DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "engine_routing.json"


class EngineRouter:
    def __init__(self, config_path=DEFAULT_CONFIG, adapters=None,
                 metrics=None, database_path=None):
        self.config_path = Path(config_path)
        self.config = self._load_config()
        self.adapters = dict(adapters or {})
        db_path = database_path or os.getenv(
            "NEXUS_ENGINE_DB", "data/engine_metrics.db"
        )
        self.metrics = metrics or EngineMetrics(db_path)

    def _load_config(self):
        with self.config_path.open("r", encoding="utf-8") as handle:
            config = json.load(handle)

        if not isinstance(config, dict):
            raise ValueError("Engine routing configuration must be an object.")
        if not isinstance(config.get("task_types"), dict):
            raise ValueError("task_types configuration is required.")
        if not isinstance(config.get("engines"), dict):
            raise ValueError("engines configuration is required.")
        if not isinstance(config.get("verification"), dict):
            raise ValueError("verification configuration is required.")

        for task_type, settings in config["task_types"].items():
            if not isinstance(settings, dict):
                raise ValueError("Task routing entry must be an object.")
            candidates = settings.get("candidates")
            if not isinstance(candidates, list) or not candidates:
                raise ValueError(f"Task type {task_type} needs candidates.")
            if any(name not in config["engines"] for name in candidates):
                raise ValueError("Task type references an unknown engine.")

        for name, details in config["engines"].items():
            if not isinstance(details, dict):
                raise ValueError(f"Invalid engine config: {name}")
            if type(details.get("enabled")) is not bool:
                raise ValueError(f"Engine {name} needs an enabled flag.")
            for key in ("base_score", "cost_weight", "latency_weight", "reliability_weight"):
                value = details.get(key)
                if type(value) not in (int, float) or value < 0:
                    raise ValueError(f"Invalid {key} for engine {name}.")

        return config

    def register_adapter(self, name, adapter):
        if name not in self.config["engines"]:
            raise ValueError("Engine is not declared in configuration.")
        if not callable(getattr(adapter, "generate", None)):
            raise TypeError("Adapter must implement generate().")
        self.adapters[name] = adapter

    def _score(self, name, task_type):
        details = self.config["engines"][name]
        adapter = self.adapters.get(name)
        if not details["enabled"] or adapter is None:
            return None

        model = getattr(adapter, "model", None)
        if not model:
            return None

        history = self.metrics.summary(name, model, task_type)
        success = history["success_rate"]
        reliability = success if success is not None else 0.5
        latency = history["average_latency_ms"] or 0
        cost = history["average_cost_usd"] or 0

        score = (
            details["base_score"]
            + details["reliability_weight"] * reliability
            - details["latency_weight"] * (latency / 1000.0)
            - details["cost_weight"] * cost
        )
        return score

    def candidates(self, task_type):
        if task_type not in self.config["task_types"]:
            raise ValueError(f"Unsupported task type: {task_type}")

        settings = self.config["task_types"][task_type]
        ranked = []
        for position, name in enumerate(settings["candidates"]):
            score = self._score(name, task_type)
            if score is not None:
                ranked.append((score, -position, name))
        ranked.sort(reverse=True)
        return [name for _, _, name in ranked]

    @staticmethod
    def _validate_result(result):
        if not isinstance(result, dict):
            raise EngineError("Engine returned an invalid result.")
        text = result.get("text")
        if not isinstance(text, str) or len(text.strip()) < 20:
            raise EngineError("Engine output is too weak or too short.")
        return text.strip()

    @staticmethod
    def _estimate_cost(adapter, result):
        input_rate = getattr(adapter, "input_cost_per_million", 0.0)
        output_rate = getattr(adapter, "output_cost_per_million", 0.0)
        input_tokens = result.get("input_tokens", 0)
        output_tokens = result.get("output_tokens", 0)
        if any(type(v) is not int or v < 0 for v in (input_tokens, output_tokens)):
            raise EngineError("Engine returned invalid token usage.")
        return (
            input_tokens * input_rate + output_tokens * output_rate
        ) / 1_000_000

    def _verify(self, engine_name, candidate_text, original_task_type, prompt):
        settings = self.config["verification"]
        if not settings.get("enabled", True):
            return True, "Verification disabled by configuration.", None

        verifier_type = settings.get("task_type", "verification")
        verifier_candidates = self.candidates(verifier_type)
        verifier = next(
            (name for name in verifier_candidates if name != engine_name),
            None,
        )
        if verifier is None:
            return False, "No independent verifier engine is available.", None

        verification_prompt = (
            "You are an independent quality verifier. Assess the proposed answer "
            "against the original task. Check correctness, completeness, relevance, "
            "and unsupported claims. Reply with PASS on the first line only if "
            "the answer is acceptable. Otherwise reply FAIL on the first line, "
            "then briefly explain the defects.\n\n"
            f"ORIGINAL TASK:\n{prompt}\n\n"
            f"PROPOSED ANSWER:\n{candidate_text}"
        )
        adapter = self.adapters[verifier]
        started = time.monotonic()
        try:
            result = adapter.generate(verification_prompt)
            if not isinstance(result, dict):
                raise EngineError("Verifier returned an invalid result.")

            text = result.get("text")
            if not isinstance(text, str) or not text.strip():
                raise EngineError("Verifier returned an empty verdict.")

            text = text.strip()
            verdict = text.splitlines()[0].strip().upper()
            if verdict not in ("PASS", "FAIL") and not verdict.startswith(("PASS ", "FAIL ")):
                raise EngineError("Verifier did not return an explicit PASS or FAIL verdict.")

            passed = verdict == "PASS" or verdict.startswith("PASS ")
            latency = (time.monotonic() - started) * 1000
            self.metrics.record(
                verifier, adapter.model, verifier_type, latency,
                self._estimate_cost(adapter, result), True, passed,
            )
            return passed, text, verifier
        except Exception:
            latency = (time.monotonic() - started) * 1000
            self.metrics.record(
                verifier, adapter.model, verifier_type, latency,
                0.0, False, False,
            )
            return False, "Independent verification failed.", verifier

    def generate(self, task_type, prompt, instructions=None):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be non-empty.")
        candidates = self.candidates(task_type)
        if not candidates:
            raise EngineUnavailableError(
                f"No configured and available engines for {task_type}."
            )

        attempts = []
        minimum_quality = self.config["task_types"][task_type].get(
            "minimum_output_chars", 20
        )
        for name in candidates:
            adapter = self.adapters[name]
            started = time.monotonic()
            try:
                result = adapter.generate(prompt, instructions=instructions)
                text = self._validate_result(result)
                if len(text) < minimum_quality:
                    raise EngineError("Output did not meet configured quality floor.")

                latency = (time.monotonic() - started) * 1000
                passed, verification, verifier = self._verify(
                    name, text, task_type, prompt
                )
                cost = self._estimate_cost(adapter, result)
                self.metrics.record(
                    name, adapter.model, task_type, latency, cost, True, passed
                )
                attempts.append({
                    "engine": name,
                    "status": "verified" if passed else "verification_failed",
                    "latency_ms": round(latency, 2),
                })

                if passed:
                    return {
                        "status": "verified",
                        "task_type": task_type,
                        "provider": name,
                        "model": adapter.model,
                        "text": text,
                        "verification": verification,
                        "verifier": verifier,
                        "cost_usd": cost,
                        "latency_ms": round(latency, 2),
                        "attempts": attempts,
                    }
            except Exception as exc:
                latency = (time.monotonic() - started) * 1000
                self.metrics.record(
                    name, adapter.model, task_type, latency, 0.0, False, False
                )
                attempts.append({
                    "engine": name,
                    "status": "failed",
                    "reason": type(exc).__name__,
                    "latency_ms": round(latency, 2),
                })

        return {
            "status": "unverified",
            "task_type": task_type,
            "text": None,
            "reason": "All available engines failed or failed independent verification.",
            "attempts": attempts,
        }
