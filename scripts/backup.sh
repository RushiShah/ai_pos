#!/bin/sh
# Database and uploaded files into one dated folder. Run daily; copy the folder off the server.
#   scripts/backup.sh [folder] [compose file]
set -eu
out="${1:-backups}/$(date -u +%Y%m%dT%H%M%SZ)"
compose="docker compose -f ${2:-docker-compose.prod.yml}"
mkdir -p "$out"
$compose exec -T postgres pg_dump -U postgres -Fc pos > "$out/pos.dump"
$compose exec -T api tar -C /data -cf - files > "$out/files.tar" 2>/dev/null || echo "no uploaded files copied"
echo "$out"
