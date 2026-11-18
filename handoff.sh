cd ~/NEXUS || exit
{
echo "## GIT"; git log -12 --format='%h %s'; git status --short | head -10
echo "## TESTS"; python -m pytest -q 2>&1 | tail -3
echo "## FILES"; find nexus tests config -type f -not -path '*/__pycache__/*' -not -name '*.pyc' | sort
echo "## CODE MAP"
for f in $(find nexus -name '*.py' -not -path '*/__pycache__/*' | sort); do
  echo "# $f ($(wc -l < $f) lines)"; grep -nE '^(class|def) ' "$f" | cut -c1-90
done
echo "## ENGINE CONFIG"
python -c "import json;d=json.load(open('config/engine_routing.json'));print({k:d[k] for k in ('task_types','verification')})"
echo "## MODELS"; head -12 config/models.json 2>/dev/null
echo "## KEYS (presence only)"
for k in GEMINI_API_KEY OPENAI_API_KEY ANTHROPIC_API_KEY; do [ -n "$(printenv $k)" ] && echo "$k set" || echo "$k missing"; done
echo "## TODO"; grep -rnE 'TODO|FIXME' --include='*.py' nexus | cut -c1-100
} > handoff.txt 2>&1
wc -l handoff.txt
cat handoff.txt
