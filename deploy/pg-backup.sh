#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
mkdir -p data/backups
dest="data/backups/hw-$(date -u +%Y%m%dT%H%M%SZ).dump"
trap 'rm -f "$dest.part"' EXIT
docker compose exec -T db pg_dump -U postgres -d hazardwatch -Fc -n hw > "$dest.part"
docker compose exec -T db pg_restore --list < "$dest.part" >/dev/null
mv "$dest.part" "$dest"
echo "$dest"
