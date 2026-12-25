# Disaster Recovery — ROYAL GYM

## 1. Overview

This document covers recovery procedures for PostgreSQL, Redis, Alembic migrations, deployment rollbacks, and secret rotation. It is intended for ops engineers and on-call personnel.

## 2. PostgreSQL Recovery

### 2.1. Verify PostgreSQL is running

```bash
# Check service status
pg_isready -h 127.0.0.1 -p 5433

# Or via Docker if applicable
docker ps | grep postgres
```

### 2.2. Restore from latest backup

Backups are assumed to be taken daily and stored in `.local/pgbackups/` or a remote location.

```bash
# Example: restore from a compressed backup
pg_restore -h 127.0.0.1 -p 5433 -U royal -d royal_gym_test /path/to/backup.latest.pg_dump.gz

# Or via psql if a SQL dump
psql -h 127.0.0.1 -p 5433 -U royal -d royal_gym_test -f /path/to/backup.latest.sql
```

### 2.3. Point-in-time recovery (PITR)

If WAL archiving is enabled, recover to a specific timestamp:

```bash
# Set target time
psql -h 127.0.0.1 -p 5433 -U royal -d royal_gym_test -c "SELECT pg_last_xact_replay_timestamp();"

# Recovery via recovery_target_time in postgresql.conf
# Then restart PostgreSQL
systemctl restart postgresql
```

### 2.4. Verify data integrity

```bash
# Row counts per table
psql -h 127.0.0.1 -p 5433 -U royal -d royal_gym_test -c "
SELECT reltuples::bigint AS est_rows FROM pg_class WHERE relname = 'users';
SELECT reltuples::bigint AS est_rows FROM pg_class WHERE relname = 'attendance';
"

# Check alembic version
psql -h 127.0.0.1 -p 5433 -U royal -d royal_gym_test -c "SELECT * FROM alembic_version;"
```

## 3. Redis Recovery

### 3.1. Verify Redis is running

```bash
redis-cli -h 127.0.0.1 -p 6379 PING
```

### 3.2. Restore from RDB snapshot

```bash
# If auto-RDB save is enabled, Redis may auto-recover on restart
systemctl restart redis-server

# Or restore manually from an snapshot
redis-server --daemonize yes
redis-cli SAVE  # force save
# Copy the .rdb file to a safe location
```

### 3.3. Restore from AOF

If append-only file is enabled, Redis recovers on restart automatically.

```bash
# Check AOF status
redis-cli CONFIG GET appendonly
redis-cli CONFIG GET appendfilename
```

### 3.4. Flush and re-seed (development only)

```bash
redis-cli FLUSHALL
# Re-run dev seed if needed
uv run python scripts/seed_dev.py
```

## 4. Alembic Migration Recovery

### 4.1. Check current migration head

```bash
uv run alembic -c packages/database/alembic.ini current
```

### 4.2. Downgrade to a known good revision

```bash
# Downgrade one step
uv run alembic -c packages/database/alembic.ini downgrade -1

# Downgrade to base
uv run alembic -c packages/database/alembic.ini downgrade base
```

### 4.3. Upgrade to latest

```bash
uv run alembic -c packages/database/alembic.ini upgrade head
```

### 4.4. Custom migration scenarios

If a test or deployment process corrupted the schema:

```bash
# Truncate all tables and re-apply from head
uv run alembic -c packages/database/alembic.ini downgrade base

# Then upgrade
uv run alembic -c packages/database/alembic.ini upgrade head
```

### 4.5. Reference table preservation

Reference tables (`plans`, `exercises`, `system_settings`) are preserved during test reset via `_snapshot_reference()` in `backend/tests/conftest.py`. In production, back up these rows before any destructive migration.

## 5. Deployment Rollback

### 5.1. Rolling back a FastAPI deployment

```bash
# If using uvicorn directly
pkill -f "uvicorn app.main:app"
# Deploy previous version
uv run uvicorn app.main:app --app-dir backend/api --port 8000
```

### 5.2. Docker rollback

```bash
# Tag and push previous image
docker tag royal-gym/api:latest royal-gym/api:v20261220
docker push royal-gym/api:v20261220

# Deploy previous image
docker run -d -p 8000:8000 royal-gym/api:v20261220
```

### 5.3. Environment variable rollback

If a bad env variable caused the issue (e.g., `DATABASE_URL` pointing to wrong host):

```bash
# Restore from .env backup
cp .env.production.backup .env
# Or via secret manager
# Restart the service
systemctl restart royal-gym-api
```

## 6. Secret Rotation

### 6.1. Rotate `SESSION_SECRET` and `OTP_PEPPER`

```bash
# Generate new 32-byte secrets
python3 -c "import secrets; print(secrets.token_hex(32))"

# Update .env (never commit!)
# Then restart the service so new sessions take effect
systemctl restart royal-gym-api
```

### 6.2. Rotate `OWNER_TOTP_ENCRYPTION_KEY`

```bash
# Generate a new Fernet key
python3 -c "
from cryptography.fernet import Fernet
key = Fernet.generate_key()
print(key.decode())
"

# Update `owner_totp_encryption_key` in .env
# Re-enroll all owners' TOTP (this is a manual/operator step)
# Notify all owner users to re-enroll their authenticator app
```

### 6.3. Rotate `DEVICE_TOKEN_ENCRYPTION_KEY`

Same approach as owner TOTP key.

### 6.4. Rotate Razorpay keys

```bash
# Generate new keys in Razorpay dashboard
# Update RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in .env
# Update payment provider configuration
```

### 6.5. WhatsApp template and token rotation

```bash
# Generate new template in Meta Business Suite
# Update WHATSMAPP_ACCESS_TOKEN and WHATSAPP_VERIFY_TOKEN in .env
# Rotate phone number ID if compromised
```

## 7. Rate Limiter and Cache Recovery

### 7.1. Redis rate limits

Rate limits are stored under `rg:rl:` keys. If Redis is lost and restored:

```bash
# Rate limits fail-closed (503) when Redis is down, so
# services will reject requests until Redis is back.
# No manual re-initialization needed — limits rebuild from scratch.
```

### 7.2. Cache warm-up

After PostgreSQL/Redis restoration, cache warm-up occurs automatically on first read. For production, consider a warm-up script:

```bash
# Example: warm up plans cache
uv run python -c "
from app.config import get_settings
from app.cache import cache_get, cache_set, KEY_PUBLIC_PLANS
from rg_db.db import get_db, make_engine
from rg_db.models import SystemSetting, Plan

engine = make_engine(get_settings().database())
session = get_session_factory()(engine)
plans = session.query(Plan).all()
cache_set(KEY_PUBLIC_PLANS, [p.payload() for p in plans], 300)
session.close()
"
```

## 8. Emergency Maintenance Mode

### 7.1. Enabling/disabling

```bash
# Via environment variable
echo "EMERGENCY_MAINTENANCE_MODE=true" >> .env
# Or via Redis
redis-cli SET nx rg:emergency_maintenance_mode 1 EX 86400
# Or via API (admin only, super-admin authenticated)
curl -X POST http://localhost:8000/api/v1/admin/maintenance/toggle \
  -H "Authorization: Bearer <super-admin-jwt>"
```

### 7.2. Behavior when active

- `GET /api/v1/health/live` and `GET /api/v1/health/ready` always return 200 (even in maintenance mode).
- All non-essential routes return `503 MAINTENANCE_MODE` with message: "The service is temporarily unavailable for maintenance. Please try again shortly."
- Essential routes remain available: auth (login, OTP, session), health checks, public endpoints.
- Audit logs continue to be written.

### 7.3. Disabling maintenance mode

```bash
# Via environment variable
unset EMERGENCY_MAINTENANCE_MODE
# Or via Redis
redis-cli DEL rg:emergency_maintenance_mode
# Or via API
curl -X POST http://localhost:8000/api/v1/admin/maintenance/toggle
```

## 9. Member Offline / Poor-Network Behavior

### 9.1. Client-side (frontend)

- The `OfflineBanner` component (`apps/member/src/components/OfflineBanner.tsx`) detects `navigator.online` changes.
- When offline, the banner shows a "You are offline" message with a Refresh button.
- Clicking Refresh dispatches a `online` event, which triggers `loadToday()` to re-fetch attendance data.
- All API calls from the member app include `audience: "MEMBER"` and will receive appropriate error codes (401, 429, 503) from the backend.

### 9.2. Server-side (backend)

- Rate limits fail-closed: if Redis is down, requests are rejected with 503 `RATE_LIMITER_UNAVAILABLE`.
- Redis cache is read-through: if Redis is unreachable, reads fall through to PostgreSQL and writes are silently skipped.
- All sensitive actions are authorized server-side; the frontend may show loading/error states but cannot bypass authorization.

## 10. Audit and Logging

- All state changes write an `AuditLog` row with `actor_user_id`, `actor_role`, `action`, `entity_type`, `entity_id`, `before`, `after`, `request_id`, and `ip`.
- Audit logs are queryable via `GET /api/v1/owner/audit-logs` (owner) and `GET /api/v1/me/audit-logs` (member, limited scope).
- In disaster recovery, audit logs in PostgreSQL are the authoritative source for what actions were taken and when.

## 11. Contact and Escalation

- On-call engineer: check PagerDuty/Slack #royal-gym-ops
- PostgreSQL admin: `.local/pgdata` directory, backup schedule daily at 02:00 UTC
- Redis backup: RDB saved every 60 seconds, AOF enabled
- Secret rotation: Coordinate with security team; update `.env` and restart services
- Escalation path: On-call → Engineering Lead → CTO