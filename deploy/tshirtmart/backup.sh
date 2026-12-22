#!/usr/bin/env bash
# Database dump + filestore. Keeps 14 days. Copy the files off the server too.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
set -a; . ./.env; set +a
out="${BACKUP_DIR:-/opt/backups/tshirtmart}"
stamp="$(date +%Y%m%d-%H%M%S)"
umask 077; mkdir -p "$out"
docker compose exec -T db pg_dump -U "$POSTGRES_USER" -Fc "$DB_NAME" > "$out/$stamp.dump.part"
mv "$out/$stamp.dump.part" "$out/$stamp.dump"
docker compose exec -T odoo tar -C /var/lib/odoo -czf - filestore > "$out/$stamp.filestore.tar.gz.part"
mv "$out/$stamp.filestore.tar.gz.part" "$out/$stamp.filestore.tar.gz"
find "$out" -type f -mtime +14 -delete
echo "OK: $out/$stamp.{dump,filestore.tar.gz}"
