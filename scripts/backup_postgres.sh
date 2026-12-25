# Automated PostgreSQL backup script for Linux/production cron.
# Usage: DATABASE_URL=postgresql://... BACKUP_DIR=/var/backups/royal-gym RETENTION_DAYS=30 ./scripts/backup_postgres.sh
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL must be set}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/royal-gym}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"

mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="$BACKUP_DIR/royal_gym_${STAMP}.dump"
SUM_FILE="${OUT_FILE}.sha256"

# Custom format supports selective restore, compression, and parallel pg_restore.
pg_dump --format=custom --no-owner --no-acl --file="$OUT_FILE" "$DATABASE_URL"
sha256sum "$OUT_FILE" > "$SUM_FILE"

# Verify archive table of contents is readable.
pg_restore --list "$OUT_FILE" > /dev/null

# Retention policy: prune backups older than RETENTION_DAYS.
find "$BACKUP_DIR" -type f \( -name 'royal_gym_*.dump' -o -name 'royal_gym_*.dump.sha256' \) -mtime +"$RETENTION_DAYS" -delete

echo "Backup verified: $OUT_FILE"
