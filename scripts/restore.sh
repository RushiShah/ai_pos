#!/bin/sh
# Restore a backup into a database. Restoring over the live one replaces it.
#   scripts/restore.sh <backup folder> <database name> [compose file]
set -eu
from="$1"; db="$2"
compose="docker compose -f ${3:-docker-compose.prod.yml}"
$compose exec -T postgres dropdb -U postgres --if-exists --force "$db"
$compose exec -T postgres createdb -U postgres -O pos_owner "$db"
$compose exec -T postgres pg_restore -U postgres -d "$db" --exit-on-error < "$from/pos.dump"
if [ -s "$from/files.tar" ]; then $compose exec -T api tar -C /data -xf - < "$from/files.tar"; fi
echo "restored into $db"
