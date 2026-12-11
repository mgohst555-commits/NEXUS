"""NEXUS command line: run goals end to end through the engine router."""
import argparse, importlib.util, json, os, re, shutil, sys, time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _steps(text, goal):
    t = re.sub(r"^```\w*|```$", "", text.strip(), flags=re.M).strip()
    try:
        data = json.loads(t)
    except ValueError:
        m = re.search(r"\[.*\]", t, re.S)
        try:
            data = json.loads(m.group()) if m else None
        except ValueError:
            data = None
    out = []
    for s in data if isinstance(data, list) else []:
        s = s.get("task") if isinstance(s, dict) else s
        if isinstance(s, str) and s.strip():
            out.append(s.strip())
    return out[:5] or [goal]


def plan(router, goal):
    prompt = ("Break this goal into 3 to 5 concrete steps an AI can complete by "
              "writing. Reply ONLY with a JSON list of short strings.\n\nGOAL: " + goal)
    try:
        return _steps(router.generate("planning", prompt)["text"], goal)
    except Exception:
        return [goal]


def run_goal(router, goal, runs_dir, reports_dir, retries=3, pause=5):
    runs_dir, reports_dir = Path(runs_dir), Path(reports_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    rid = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    rec = {"id": rid, "goal": goal, "status": "running", "cost_usd": 0.0, "steps": []}
    save = lambda: (runs_dir / f"{rid}.json").write_text(
        json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
    rec["steps"] = [{"task": s, "status": "pending", "output": ""}
                    for s in plan(router, goal)]
    save()
    work = ""
    for st in rec["steps"]:
        prompt = (f"GOAL: {goal}\n\nWORK SO FAR:\n{work[-3000:]}\n\n"
                  f"CURRENT STEP: {st['task']}\n\n"
                  "Complete this step. Output only the finished content.")
        err = ""
        for attempt in range(retries):
            try:
                out = router.generate("writing", prompt)
                if out.get("status") != "verified" or not out.get("text"):
                    raise RuntimeError("no accepted output (verification on with one engine?)")
                st.update(status="done", output=out["text"], engine=out["provider"])
                rec["cost_usd"] += out.get("cost_usd", 0.0)
                work += f"\n## {st['task']}\n{out['text']}\n"
                break
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"[:200]
                time.sleep(pause * (attempt + 1))
        else:
            st.update(status="failed", output=err)
            rec["status"] = "failed"
            save()
            break
        save()
    else:
        rec["status"] = "done"
    report = reports_dir / f"{rid}.md"
    report.write_text(f"# {goal}\n\nStatus: {rec['status']}\n{work}", encoding="utf-8")
    rec["report"] = str(report)
    save()
    return rec


def best_model():
    try:
        return json.loads((ROOT / "config" / "models.json").read_text())["gemini"]["model"]
    except (OSError, ValueError, KeyError):
        return os.environ.get("GEMINI_MODEL")


def build_router():
    os.chdir(ROOT)
    from nexus.engines.gemini_pool import GeminiPool, candidate_models
    from nexus.engines.router import EngineRouter
    key, model = os.environ.get("GEMINI_API_KEY"), best_model()
    if not key or not model:
        raise RuntimeError("Set GEMINI_API_KEY and GEMINI_MODEL first (type: setkey).")
    return EngineRouter(adapters={"gemini": GeminiPool(candidate_models(), api_key=key, timeout=40)})


def doctor():
    def line(ok, name, note=""):
        print(("OK   " if ok else "FAIL ") + name, note)
    line(sys.version_info >= (3, 9), "Python", sys.version.split()[0])
    for pkg in ("requests", "flask", "pytest"):
        line(importlib.util.find_spec(pkg) is not None, pkg)
    line(bool(os.environ.get("GEMINI_API_KEY")), "GEMINI_API_KEY")
    free = shutil.disk_usage(ROOT).free // 2**20
    line(free > 200, "Disk", f"{free} MB free")
    try:
        out = build_router().generate("cheap_fast", "Reply with OK")
        line(out.get("status") == "verified", "Gemini engine", out.get("model", ""))
    except Exception as exc:
        line(False, "Gemini engine", f"{type(exc).__name__}: {exc}"[:120])


def status():
    files = sorted((ROOT / "data" / "runs").glob("*.json"))
    if not files:
        print('No runs yet. Try: nexus run "your goal"')
    for f in files[-10:]:
        r = json.loads(f.read_text(encoding="utf-8"))
        done = sum(s["status"] == "done" for s in r["steps"])
        print(f"{r['id']}  {r['status']:8} {done}/{len(r['steps'])}  ${r['cost_usd']:.4f}  {r['goal'][:40]}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nexus")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run").add_argument("goal", nargs="+")
    for c in ("status", "doctor", "models"):
        sub.add_parser(c)
    a = ap.parse_args(argv)
    os.chdir(ROOT)
    try:
        if a.cmd == "run":
            r = run_goal(build_router(), " ".join(a.goal), ROOT / "data" / "runs", ROOT / "reports")
            done = sum(s["status"] == "done" for s in r["steps"])
            print(f"{r['status'].upper()}: {done}/{len(r['steps'])} steps, ${r['cost_usd']:.4f}\nReport: {r['report']}")
        elif a.cmd == "status":
            status()
        elif a.cmd == "doctor":
            doctor()
        else:
            from nexus.engines.gemini_pool import probe_models as refresh
            print("Best working models:", refresh(force=True) or "none found")
    except RuntimeError as exc:
        sys.exit(f"ERROR: {exc}")


if __name__ == "__main__":
    main()
