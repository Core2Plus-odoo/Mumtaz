#!/usr/bin/env bash
#
# TShirt Mart: database + filestore backup. install.sh copies this to
# /usr/local/sbin/tshirtmart-backup and runs it nightly from /etc/cron.d.
#
#   sudo tshirtmart-backup                  # take a backup
#   sudo tshirtmart-backup --restore-test   # load the newest dump into a
#                                           # throwaway database, then drop it
set -euo pipefail
cd /
umask 077

DB=tshirtmart_prod
FILESTORE="/opt/odoo/tshirtmart/data/filestore/$DB"
DIR=/var/backups/tshirtmart
KEEP_DAYS=14

[[ $EUID -eq 0 ]] || { echo "Run with sudo." >&2; exit 1; }

if [[ "${1:-}" == --restore-test ]]; then
  dump="$(find "$DIR" -name 'db-*.dump' -type f | sort | tail -1)"
  [[ -n "$dump" ]] || { echo "No backup in $DIR" >&2; exit 1; }
  target="tshirtmart_restore_test_$$"
  sudo -u postgres createdb --template=template0 "$target"
  trap 'sudo -u postgres dropdb --if-exists "$target"' EXIT
  sudo -u postgres pg_restore --no-owner --no-privileges --exit-on-error -d "$target" <"$dump"
  tar tzf "${dump/db-/files-}.tar.gz" >/dev/null
  count="$(sudo -u postgres psql -tAqd "$target" -c "SELECT count(*) FROM ir_module_module WHERE state='installed'")"
  (( count > 0 )) || { echo "Restored database is empty" >&2; exit 1; }
  echo "Restore test OK: $dump ($count modules installed)"
  exit 0
fi
[[ $# -eq 0 ]] || { echo "Unknown option: $1" >&2; exit 2; }

mkdir -p "$DIR"
stamp="$(date +%Y%m%d-%H%M%S)"
dump="$DIR/db-$stamp.dump"
# Written as .part first, so an interrupted run never looks like a backup.
# Database before files: attachments are only ever added alongside a row, so
# this order cannot produce a row whose file is missing.
sudo -u postgres pg_dump -Fc "$DB" >"$dump.part"
mkdir -p "$FILESTORE"
tar czf "$dump.files.part" -C "$FILESTORE" .
mv "$dump.files.part" "${dump/db-/files-}.tar.gz"
mv "$dump.part" "$dump"
find "$DIR" -type f \( -name 'db-*' -o -name 'files-*' \) -mtime "+$KEEP_DAYS" -delete
echo "$(date -Is) backup OK: $dump ($(du -h "$dump" | cut -f1))"
