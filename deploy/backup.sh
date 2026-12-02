#!/bin/sh
# Daily encrypted backup of the database and uploaded photos.
#   sh backup.sh once   -> one backup now
#   sh backup.sh loop   -> every day at BACKUP_HOUR (UTC)
# Copy the backup folder off the server (rclone, scp, object storage): a backup that
# lives only on the same VPS does not survive losing the VPS.
set -eu

OUT_DIR="${BACKUP_OUT:-/backups}"
UPLOADS_DIR="${UPLOADS_DIR:-/uploads}"

ensure_tools() {
  if ! command -v openssl >/dev/null 2>&1; then
    apk add --no-cache openssl >/dev/null
  fi
}

run_once() {
  ensure_tools
  ts=$(date -u +%Y%m%d-%H%M%S)
  out="$OUT_DIR/salma-$ts"
  pg_dump --format=custom --no-owner > "$out.dump"
  if [ -d "$UPLOADS_DIR" ]; then tar -C "$UPLOADS_DIR" -czf "$out.uploads.tgz" . ; fi
  for f in "$out.dump" "$out.uploads.tgz"; do
    [ -f "$f" ] || continue
    openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:BACKUP_PASSPHRASE -in "$f" -out "$f.enc"
    shred -u "$f" 2>/dev/null || rm -f "$f"
  done
  # Verify: the encrypted dump must decrypt and be readable by pg_restore.
  check="$OUT_DIR/.verify.dump"
  openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE -in "$out.dump.enc" -out "$check"
  pg_restore --list "$check" > /dev/null
  rm -f "$check"
  echo "backup ok: $out.dump.enc"
  find "$OUT_DIR" -name 'salma-*' -mtime +"${BACKUP_KEEP_DAYS:-30}" -delete
}

if [ "${1:-once}" = "loop" ]; then
  while true; do
    if [ "$(date -u +%H)" = "$(printf %02d "${BACKUP_HOUR:-22}")" ]; then
      run_once || echo "BACKUP FAILED"
      sleep 3700
    fi
    sleep 600
  done
else
  run_once
fi
