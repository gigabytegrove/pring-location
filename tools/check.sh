#!/bin/sh
# Every check, on your own machine. Needs only Docker, changes nothing that is running, and deploys nothing.
#   tools/check.sh                      all of them
#   tools/check.sh server|android|ha|audit   one of them
set -u
cd "$(dirname "$0")/.."
ROOT=$PWD; failed=""
part() { # name, command...
  name=$1; shift
  echo "== $name"
  if "$@"; then echo "== $name: OK"; else echo "== $name: FAILED"; failed="$failed $name"; fi
}
server() {
  docker build -q -t pring:check server > /dev/null &&
  docker run --rm -v "$ROOT/server/tests:/srv/tests:ro" pring:check sh -c "pip install -q --root-user-action=ignore pytest && python -m pytest -q -p no:cacheprovider tests" &&
  docker run --rm -v "$ROOT:/w:ro" -w /w node:22-alpine sh -c "node --check server/static/app.js && node --check custom_components/pring/frontend/pring-cards.js"
}
android() { docker compose run --rm --build apk test; }
ha() {
  docker run --rm -e PYTHONDONTWRITEBYTECODE=1 -v "$ROOT:/w:ro" -w /w python:3.13 \
    sh -c "pip install -q --root-user-action=ignore pytest-homeassistant-custom-component home-assistant-frontend && python -m pytest -q -p no:cacheprovider -c tests/ha/pytest.ini tests/ha"
}
# CVE-2026-137940 is in Pillow's ImageMath, which Pring doesn't use, and had no fixed release when this was written. Remove it once 13.1 is out.
audit() {
  docker run --rm -v "$ROOT/server:/w:ro" -w /w python:3.13-slim \
    sh -c "pip install -q --root-user-action=ignore pip-audit && pip-audit -r requirements.txt --ignore-vuln CVE-2026-137940"
}
case "${1:-all}" in
  all) for p in server android ha audit; do part $p $p; done ;;
  server|android|ha|audit) part "$1" "$1" ;;
  *) sed -n '2,4p' "$0"; exit 2 ;;
esac
if [ -n "$failed" ]; then echo "Failed:$failed"; exit 1; fi
echo "Everything passed."
