#!/usr/bin/env bash
# Smoke test: must pass before the project goes to Aditya for review. Prints the first failure and exits 1.
set -euo pipefail
cd "$(dirname "$0")"
PY=${PY:-.venv/bin/python}
fail() { echo "CHECK FAILED: $1"; exit 1; }

[ -f PLAN.md ] || fail "PLAN.md is missing"
"$PY" generate_dataset.py >/dev/null || fail "generate_dataset.py crashed"
"$PY" -m pytest -q tests >/tmp/check-pytest.$$ 2>&1 || { tail -5 /tmp/check-pytest.$$; fail "tests failed"; }
grep -q " skipped" /tmp/check-pytest.$$ && fail "a test was skipped (is DATABASE_URL set in .env?)"
"$PY" helpers.py >/dev/null || fail "helpers.py could not load data or run the SQL on Neon"

"$PY" - <<'PY' || fail "project.json is incomplete"
import json, sys
p = json.load(open("project.json"))
left = [k for k, v in {**p, **p["intro"]}.items() if isinstance(v, str) and v.startswith("REPLACE:")]
if left: sys.exit(f"fill in: {', '.join(left)}")
if len(p["pitch"].split()) > 40: sys.exit("pitch is over 40 words")
PY
left=""
grep -q 'REPLACE:' README.md && left="$left README.md"   # {{LIVE_URL}} stays: deploy fills it
for f in app/index.html report/report.html; do grep -qE 'REPLACE:|\{\{[A-Z_]+\}\}' "$f" && left="$left $f"; done
[ -z "$left" ] || fail "placeholders left in:$left"
grep -q 'The prototype: one screen' app/index.html && fail "the prototype in app/index.html is still the empty template"

cp project.json app/project.json
chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
"$chrome" --headless --disable-gpu --no-pdf-header-footer --print-to-pdf="$PWD/report/report.pdf" "file://$PWD/report/report.html" 2>/dev/null
[ -s report/report.pdf ] || fail "report/report.pdf was not created"
echo "CHECK PASSED"
