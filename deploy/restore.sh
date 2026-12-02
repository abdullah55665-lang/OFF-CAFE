#!/bin/sh
# Restore an encrypted backup into a database (test it on a copy first).
#   docker compose run --rm -v "$PWD/backups:/backups" backup sh /restore.sh /backups/salma-YYYYmmdd-HHMMSS.dump.enc
set -eu
file="$1"
command -v openssl >/dev/null 2>&1 || apk add --no-cache openssl >/dev/null
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$file" -out "$tmp"
pg_restore --clean --if-exists --no-owner -d "${PGDATABASE}" "$tmp"
echo "restored $file into ${PGDATABASE}"
