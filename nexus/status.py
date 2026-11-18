import os, glob

code = ""
for f in glob.glob("*.py"):
    if f != "status.py":
        code += open(f, errors="ignore").read().lower()

checks = {
    "Core manager + agents": "def manager" in code,
    "API key / LLM call": "api.anthropic.com" in code,
    "Task logging (SQLite)": "sqlite3" in code,
    "Tools (web fetch)": "def fetch" in code or "requests.get" in code,
    "Tools (file write)": "open(" in code and "'w'" in code or '"w"' in code,
    "Tools (email)": "smtplib" in code,
    "Flask dashboard": "flask" in code,
    "License keys": "license" in code,
}

done = [k for k, v in checks.items() if v]
todo = [k for k, v in checks.items() if not v]

print("\n✅ DONE")
for k in done: print("  ", k)
print("\n⏳ NOT DONE")
for k in todo: print("  ", k)
print(f"\nProgress: {len(done)}/{len(checks)}")
