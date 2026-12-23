#!/bin/bash
# Copy the project to a server over SSH, build, run the tests in the image, then (re)start it.
# Usage: server/deploy.sh [ssh-host]   (default: $PLUGWAY_SSH or "my-server")
# The server's own server/.env and its volumes are never touched. PLUGWAY_DIR is the folder there, inside the home folder.
set -euo pipefail
cd "$(dirname "$0")/.."
HOST="${1:-${PLUGWAY_SSH:-my-server}}"
DIR="${PLUGWAY_DIR:-Desktop/plugway}"

# The landing page is served at /, from inside the package.
if [ -f site/index.html ]; then
  mkdir -p plugway/web/landing
  rsync -a --delete --exclude /dev/ --exclude .DS_Store site/ plugway/web/landing/
fi
rsync -az --delete --exclude .git --exclude '.venv*' --exclude .tmp --exclude __pycache__ --exclude '*.egg-info' \
  --exclude .pytest_cache --exclude .ruff_cache --exclude .DS_Store --exclude /server/.env --exclude /server/power \
  --exclude /android/ --exclude /brand/ --exclude /docs/ --exclude /site/ ./ "$HOST:$DIR/"
ssh "$HOST" bash -s -- "$DIR" <<'REMOTE'
set -euo pipefail
cd ~/"$1/server"
setting() { sed -n "s/^$1=//p" .env 2>/dev/null | tail -1 | tr -d "\"' \r" || true; }
PORT=$(setting PLUGWAY_PORT); PORT="${PORT:-8640}"
AT=$(setting PLUGWAY_BIND); case "$AT" in ''|0.0.0.0|::) AT=127.0.0.1;; esac

# Without build notes in them, images that didn't change keep their id, and their containers are left running.
export BUILDX_NO_DEFAULT_ATTESTATIONS=1
docker compose build -q
log=/tmp/plugway-tests.log
if ! docker run --rm --init --network none --entrypoint python plugway-api -m pytest -q -n 4 -p no:cacheprovider /src/tests > "$log" 2>&1; then
  tail -20 "$log"; echo "The tests failed, so nothing was restarted. See $log on the server."; exit 1
fi
tail -1 "$log"

# Docker would make a missing folder for the power helper as root, and the helper couldn't put its socket there.
docker compose config --format json | grep -o '"source": *"/[^"]*"' | cut -d'"' -f4 | while read -r folder; do mkdir -p -m 700 "$folder"; done
docker compose up -d 2>&1 | tail -4
want=$(docker image inspect -f '{{.Id}}' plugway-api)
for s in api tray; do
  got=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.image"}}' "plugway-$s-1")
  [ "$want" = "$got" ] || { echo "The running $s container isn't the new build."; exit 1; }
done
h=""
for _ in $(seq 1 30); do
  h=$(curl -fsS -m 3 "http://$AT:$PORT/api/v1/health" 2>/dev/null || true)
  case "$h" in *'"app":"plugway"'*) echo "$h"; exit 0;; esac
  sleep 2
done
echo "Plugway isn't answering on port $PORT (got: ${h:-nothing}). See: docker logs plugway-api-1"; exit 1
REMOTE
