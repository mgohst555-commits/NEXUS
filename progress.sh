#!/data/data/com.termux/files/usr/bin/bash
cd ~/NEXUS || exit
echo "== COMMIT =="
git log -1 --format='%h  %s  (%cr)' 2>/dev/null || echo "no git history"
echo; echo "== UNCOMMITTED =="
git status --short 2>/dev/null | head -10
echo; echo "== TESTS =="
python -m pytest -q 2>&1 | tail -3
echo; echo "== SIZE =="
echo "Python files: $(find . -name '*.py' -not -path './.git/*' | wc -l)"
echo "Lines of code: $(find . -name '*.py' -not -path './.git/*' -exec cat {} + | wc -l)"
echo "TODO/FIXME left: $(grep -rniE 'todo|fixme' --include='*.py' . | wc -l)"
echo; echo "== FEATURES =="
chk() { grep -rqiE "$2" --include='*.py' . && echo "✅ $1" || echo "⏳ $1"; }
chk "Manager"            "def manager|class manager"
chk "Agents"             "researcher|class .*agent"
chk "LLM call"           "api.anthropic.com|anthropic"
chk "SQLite logging"     "sqlite3"
chk "Tools"              "requests.get|smtplib|def fetch"
chk "Flask dashboard"    "flask"
chk "Auth / identity"    "jwt|login|api_key|token"
chk "Execution security" "sandbox|allowlist|permission"
chk "License keys"       "license"
