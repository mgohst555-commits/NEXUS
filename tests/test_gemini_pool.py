import json
from nexus.engines import gemini_pool as g


def test_pool_falls_through_to_next_model(monkeypatch, tmp_path):
    monkeypatch.setattr(g, "CACHE", tmp_path / "models.json")

    def fake(self, prompt, instructions=None):
        if self.model == "bad":
            raise RuntimeError("503")
        return {"text": "ok", "model": self.model}

    monkeypatch.setattr(g.GeminiEngine, "generate", fake)
    pool = g.GeminiPool(["bad", "good"], api_key="k")
    assert pool.generate("x")["model"] == "good"
    assert json.loads((tmp_path / "models.json").read_text())["gemini"]["model"] == "good"
