#!/usr/bin/env bash
set -euo pipefail

# Downloads the Pagila schema and data files into ./scripts so that
# docker-compose can mount them as init scripts. Run once before the
# first `docker compose up`.

cd "$(dirname "$0")"

if [ ! -f pagila-schema.sql ]; then
  curl -fsSL -o pagila-schema.sql \
    https://raw.githubusercontent.com/devrimgunduz/pagila/master/pagila-schema.sql
fi

if [ ! -f pagila-data.sql ]; then
  curl -fsSL -o pagila-data.sql \
    https://raw.githubusercontent.com/devrimgunduz/pagila/master/pagila-data.sql
fi

echo "Pagila SQL files ready in $(pwd)"

echo "Loading into database..."
docker compose exec -T db psql -U postgres -c "CREATE DATABASE pagila;" 2>/dev/null || true
docker compose exec -T db psql -U postgres -d pagila < pagila-schema.sql
docker compose exec -T db psql -U postgres -d pagila < pagila-data.sql
echo "Done."
