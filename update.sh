#!/bin/sh
# Gets the newest Pring, rebuilds the app if it changed, and restarts the server. Phones then update themselves.
set -eu
cd "$(dirname "$0")"
git pull --ff-only
docker compose run --rm --build apk
docker compose up -d --build pring
docker compose ps pring
