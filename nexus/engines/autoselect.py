"""Finds the newest model that actually works for each provider."""
import json, os, re, time
from pathlib import Path
import requests

CACHE = Path(__file__).resolve().parents[2] / "config" / "models.json"
MAX_AGE = 24 * 3600
TIMEOUT = 15
SKIP = re.compile(
    r"embed|image|tts|live|audio|veo|vision|robotics|computer|aqa|learnlm|"
    r"gemma|imagen|whisper|dall|moderation|realtime|transcribe|search|codex|"
    r"instruct|davinci|babbage", re.I)
PROV = {
    "gemini":    {"key": "GEMINI_API_KEY",    "env": "GEMINI_MODEL",    "pat": r"^gemini-"},
    "openai":    {"key": "OPENAI_API_KEY",    "env": "OPENAI_MODEL",    "pat": r"^gpt-"},
    "anthropic": {"key": "ANTHROPIC_API_KEY", "env": "ANTHROPIC_MODEL", "pat": r"^claude-"},
}


def _version(name):
    nums = []
    for t in re.split(r"[-_.]", name):
        m = re.match(r"\d+", t)
        if m and len(m.group()) <= 2:
            nums.append(int(m.group()))
    return tuple(nums[:2])


def _tier(name):
    if any(t in ("lite", "mini", "nano", "haiku") for t in re.split(r"[-_.]", name)):
        return 1
    if any(t in ("flash", "sonnet") for t in re.split(r"[-_.]", name)):
        return 2
    return 3


def rank(provider, names):
    pat = PROV[provider]["pat"]
    good = [n for n in set(names) if re.match(pat, n) and not SKIP.search(n)]
    def key(n):
        stable = 0 if re.search(r"preview|exp|latest|beta", n) else 1
        return (_version(n), stable, _tier(n), n)
    return sorted(good, key=key, reverse=True)


def _get(url, headers):
    r = requests.get(url, headers=headers, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def list_models(p, key):
    if p == "gemini":
        d = _get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                 {"x-goog-api-key": key})
        return [m["name"].split("/")[-1] for m in d.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]
    if p == "openai":
        d = _get("https://api.openai.com/v1/models", {"Authorization": f"Bearer {key}"})
        return [m["id"] for m in d.get("data", [])]
    d = _get("https://api.anthropic.com/v1/models?limit=100",
             {"x-api-key": key, "anthropic-version": "2023-06-01"})
    return [m["id"] for m in d.get("data", [])]


def probe(p, key, model):
    try:
        if p == "gemini":
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key},
                json={"contents": [{"parts": [{"text": "Reply OK"}]}]}, timeout=TIMEOUT)
        elif p == "openai":
            r = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": model, "max_completion_tokens": 16,
                      "messages": [{"role": "user", "content": "Reply OK"}]}, timeout=TIMEOUT)
        else:
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                json={"model": model, "max_tokens": 16,
                      "messages": [{"role": "user", "content": "Reply OK"}]}, timeout=TIMEOUT)
        return r.status_code == 200
    except requests.RequestException:
        return False


def refresh(force=False):
    """Pick the newest working model per provider and export it as *_MODEL."""
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    for p, c in PROV.items():
        key = os.environ.get(c["key"])
        if not key:
            continue
        old = cache.get(p, {})
        if not force and time.time() - old.get("checked", 0) < MAX_AGE:
            continue
        try:
            names = rank(p, list_models(p, key))
        except (requests.RequestException, ValueError, KeyError):
            continue  # offline or key problem: keep the last known model
        for m in names[:5]:
            if probe(p, key, m):
                cache[p] = {"model": m, "checked": time.time()}
                break
        else:
            cache[p] = {**old, "checked": time.time()}
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=2))
    for p, c in PROV.items():
        if "model" in cache.get(p, {}):
            os.environ[c["env"]] = cache[p]["model"]
    return {p: v["model"] for p, v in cache.items() if "model" in v}


if __name__ == "__main__":
    result = refresh(force=True)
    print("Best working models:", result or "none found (check your API keys)")
