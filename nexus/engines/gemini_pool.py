"""Gemini engine that tries several models in order and remembers the one that works."""
import json, os, time
from pathlib import Path
import requests
from nexus.engines.adapters.gemini import GeminiEngine

CACHE = Path(__file__).resolve().parents[2] / "config" / "models.json"
URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"


def _load():
    try:
        return json.loads(CACHE.read_text()).get("gemini", {})
    except (OSError, ValueError):
        return {}


def _save(**fields):
    try:
        data = json.loads(CACHE.read_text())
    except (OSError, ValueError):
        data = {}
    data.setdefault("gemini", {}).update(fields, checked=time.time())
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(data, indent=2))


def candidate_models():
    c = _load()
    names = ([c["model"]] if c.get("model") else []) + c.get("candidates", [])
    if os.environ.get("GEMINI_MODEL"):
        names.append(os.environ["GEMINI_MODEL"])
    out = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return out


class GeminiPool(GeminiEngine):
    def __init__(self, models, api_key=None, timeout=40):
        super().__init__(models[0], api_key=api_key, timeout=timeout)
        self.models = list(models)

    def generate(self, prompt, instructions=None):
        last = None
        for m in self.models:
            self.model = m
            try:
                out = super().generate(prompt, instructions)
                if m != _load().get("model"):
                    _save(model=m)
                return out
            except Exception as exc:
                last = exc
        raise last


def probe_models(force=True):
    from nexus.engines import autoselect as a
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Set GEMINI_API_KEY first (type: setkey).")
    names = a.rank("gemini", a.list_models("gemini", key))[:8]
    best = None
    for m in names:
        try:
            code = requests.post(
                URL.format(m), headers={"x-goog-api-key": key},
                json={"contents": [{"parts": [{"text": "Reply OK"}]}]},
                timeout=45).status_code
        except requests.RequestException:
            code = "timeout"
        print(m, code)
        if code == 200 and best is None:
            best = m
    _save(candidates=names, **({"model": best} if best else {}))
    return {"gemini": best} if best else {}
