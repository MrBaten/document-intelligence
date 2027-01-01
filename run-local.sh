#!/bin/bash
# Runs the whole system on a Mac without Docker. Ctrl+C stops it.
# The database, uploads, search model and logs are kept in .local; delete that folder to start over.
set -euo pipefail
cd "$(dirname "$0")"

LOCAL=$PWD/.local
LOGS=$LOCAL/logs
BIN=$PWD/backend/.venv/bin
PG_PORT=5433
REDIS_PORT=6380

say() { printf '\n==> %s\n' "$*"; }
fail() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }
setting() { sed -n "s/^$1=//p" .env | tail -n 1; }
listening() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

install_programs() {
  command -v brew >/dev/null || fail "Install Homebrew from https://brew.sh first."
  local formula missing=()
  for formula in postgresql@18 pgvector redis tesseract uv; do
    brew list --versions "$formula" >/dev/null || missing+=("$formula")
  done
  node -e 'process.exit(process.versions.node.split(".")[0] < 22)' 2>/dev/null || missing+=(node)
  if [ "${#missing[@]}" -gt 0 ]; then
    say "Installing ${missing[*]}"
    brew install "${missing[@]}"
  fi
}

create_settings() {
  if [ ! -f .env ]; then
    say "Creating .env with new passwords"
    sed -e "s/^SECRET_KEY=.*/SECRET_KEY=$(openssl rand -hex 32)/" \
        -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 16)/" \
        -e "s/^ADMIN_PASSWORD=.*/ADMIN_PASSWORD=$(openssl rand -hex 8)/" .env.example >.env
  fi
  if [ -z "$(setting OPENROUTER_API_KEY)" ]; then
    say "OPENROUTER_API_KEY is empty in .env: PDFs and images cannot be read without it"
  fi
}

build() {
  say "Installing the backend and the search model"
  (cd backend && uv sync --frozen --no-dev --quiet &&
    "$BIN/python" -c "from app.search.embeddings import embed_query; embed_query('ready')")

  local version
  version=$(git rev-parse HEAD 2>/dev/null || echo download)
  if [ "$(cat "$LOCAL/web-version" 2>/dev/null)" != "$version" ]; then
    say "Building the web interface"
    (cd frontend && npm ci --no-audit --no-fund && npm run build &&
      cp -R .next/static .next/standalone/.next/) >"$LOGS/web-build.log" 2>&1 ||
      fail "The build failed: see .local/logs/web-build.log"
    echo "$version" >"$LOCAL/web-version"
  fi
}

start_databases() {
  say "Starting PostgreSQL and Redis"
  if [ ! -d "$LOCAL/postgres" ]; then
    "$PG_BIN/initdb" -D "$LOCAL/postgres" -U docintel --pwfile=<(setting POSTGRES_PASSWORD) \
      -A scram-sha-256 -E UTF8 --locale="$LC_ALL" >"$LOGS/initdb.log"
  fi
  # No socket file: its path could be longer than the system allows.
  "$PG_BIN/pg_ctl" -D "$LOCAL/postgres" -l "$LOGS/postgres.log" -w start \
    -o "-p $PG_PORT -c listen_addresses=127.0.0.1 -c unix_socket_directories=''" >/dev/null
  export PGPASSWORD
  PGPASSWORD=$(setting POSTGRES_PASSWORD)
  local connect=(-h 127.0.0.1 -p "$PG_PORT" -U docintel)
  "$PG_BIN/psql" "${connect[@]}" -d docintel -c '' 2>/dev/null ||
    "$PG_BIN/createdb" "${connect[@]}" docintel
  redis-server --port "$REDIS_PORT" --bind 127.0.0.1 --dir "$LOCAL" --appendonly yes \
    --daemonize yes --logfile "$LOGS/redis.log"
}

start() { # name, folder, command
  local name=$1 folder=$2
  shift 2
  (cd "$folder" && exec "$@") >"$LOGS/$name.log" 2>&1 &
}

start_application() {
  say "Starting the application"
  (cd backend && "$BIN/alembic" upgrade head && "$BIN/python" -m app.seed) >"$LOGS/migrate.log" 2>&1 ||
    fail "The database could not be prepared: see .local/logs/migrate.log"
  local celery=("$BIN/celery" -A app.workers.celery_app)
  start api backend "$BIN/uvicorn" app.main:app --port 8080 --timeout-keep-alive 75
  start worker-cpu backend "${celery[@]}" worker -Q cpu -c "${CPU_CONCURRENCY:-2}" -n cpu@local
  start worker-llm backend "${celery[@]}" worker -Q llm -c "${LLM_CONCURRENCY:-8}" -n llm@local --pool=threads
  start beat backend "${celery[@]}" beat -s "$LOCAL/beat"
  start web frontend env API_URL=http://127.0.0.1:8080 HOSTNAME=127.0.0.1 PORT=3000 node .next/standalone/server.js
}

stop() {
  say "Stopping"
  kill $(jobs -p) 2>/dev/null || true
  wait
  redis-cli -p "$REDIS_PORT" shutdown 2>/dev/null || true
  "$PG_BIN/pg_ctl" -D "$LOCAL/postgres" -m fast stop >/dev/null || true
}

if [ -z "${PG_BIN:-}" ]; then
  install_programs
  PG_BIN=$(brew --prefix postgresql@18)/bin
fi
for port in 3000 8080 "$PG_PORT" "$REDIS_PORT"; do
  if listening "$port"; then fail "Port $port is in use. Stop the program that uses it."; fi
done

umask 077
mkdir -p "$LOGS"
create_settings
export LC_ALL=en_US.UTF-8 NEXT_TELEMETRY_DISABLED=1 OMP_THREAD_LIMIT=1
export STORAGE_DIR=$LOCAL/storage FASTEMBED_CACHE_PATH=$LOCAL/models
# Without this macOS kills forked worker processes that use its system libraries.
export OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES

build
trap stop EXIT
trap exit INT TERM
start_databases
start_application
curl --silent --fail --retry 60 --retry-delay 1 --retry-all-errors --output /dev/null \
  http://localhost:3000/api/v1/health 2>/dev/null || fail "The system did not start: see .local/logs"

say "Ready: http://localhost:3000"
echo "    Sign in with $(setting ADMIN_EMAIL) and the ADMIN_PASSWORD in .env. Ctrl+C stops the system."
wait
