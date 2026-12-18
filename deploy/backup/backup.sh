#!/usr/bin/env bash
# Nightly logical backup of the database: pg_dump (custom format) -> encrypted -> local copy + optional S3 upload.
# Config (from /srv/vedic/backup.env, chmod 600):
#   PGHOST PGPORT PGDATABASE PGUSER PGPASSWORD    connection (a read-only backup role is best)
#   BACKUP_DIR=/srv/vedic/backups                 local folder
#   BACKUP_PASSPHRASE=...                         REQUIRED: used for gpg symmetric encryption. Store it OFF the server too.
#   KEEP_DAYS=14                                  local retention
#   S3_URI=s3://bucket/prefix  S3_ENDPOINT=https://<region>.digitaloceanspaces.com   (optional; needs awscli configured)
set -euo pipefail
: "${BACKUP_DIR:=/srv/vedic/backups}" "${KEEP_DAYS:=14}"
: "${BACKUP_PASSPHRASE:?BACKUP_PASSPHRASE is required: backups contain personal data and must be encrypted}"
umask 077
mkdir -p "$BACKUP_DIR"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
out="$BACKUP_DIR/vedic-$stamp.dump.gpg"

pg_dump --format=custom --no-owner --compress=6 | \
  gpg --batch --yes --pinentry-mode loopback --passphrase "$BACKUP_PASSPHRASE" --symmetric --cipher-algo AES256 -o "$out"

# Refuse to call it a backup if it is implausibly small.
size=$(stat -c %s "$out")
if [ "$size" -lt 2048 ]; then echo "backup suspiciously small ($size bytes): $out" >&2; exit 1; fi
sha256sum "$out" > "$out.sha256"

if [ -n "${S3_URI:-}" ]; then
  aws s3 cp "$out" "$S3_URI/" ${S3_ENDPOINT:+--endpoint-url "$S3_ENDPOINT"}
  aws s3 cp "$out.sha256" "$S3_URI/" ${S3_ENDPOINT:+--endpoint-url "$S3_ENDPOINT"}
fi

find "$BACKUP_DIR" -name 'vedic-*.dump.gpg*' -mtime +"$KEEP_DAYS" -delete
echo "backup ok: $out ($size bytes)"
