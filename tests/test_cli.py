import json
from pathlib import Path
from nexus.cli import _steps, run_goal
from nexus.engines.router import EngineRouter


class Fake:
    model = "fake"
    input_cost_per_million = 0.0
    output_cost_per_million = 0.0

    def __init__(self):
        self.calls = 0

    def generate(self, prompt, instructions=None):
        self.calls += 1
        text = '["Research it", "Write it"]' if self.calls == 1 else "A finished step output."
        return {"text": text, "input_tokens": 1, "output_tokens": 1,
                "provider": "gemini", "model": "fake"}


def test_steps_parses_fenced_json_and_falls_back():
    assert _steps('```json\n["a", "b"]\n```', "g") == ["a", "b"]
    assert _steps("not json", "goal") == ["goal"]


def test_run_goal_completes_and_writes_report(tmp_path):
    src = Path(__file__).resolve().parents[1] / "config" / "engine_routing.json"
    cfg = json.loads(src.read_text())
    cfg["verification"]["enabled"] = False
    (tmp_path / "c.json").write_text(json.dumps(cfg))
    router = EngineRouter(config_path=tmp_path / "c.json",
                          adapters={"gemini": Fake()}, database_path=tmp_path / "m.db")
    rec = run_goal(router, "Test goal", tmp_path / "runs", tmp_path / "reports", pause=0)
    assert rec["status"] == "done"
    assert [s["status"] for s in rec["steps"]] == ["done", "done"]
    assert "A finished step output." in open(rec["report"]).read()
