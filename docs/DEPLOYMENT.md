# ROYAL GYM — Deployment and Operations

Status: Deployment implementation incomplete. Local run commands are available, but Compose, CI, production manifests, and provider verification are not yet present.

## 1. Environments

| Environment | Purpose | Providers | Data |
| --- | --- | --- | --- |
| `development` | Local work on this machine | Fake/dev adapters; OTP may log to console when explicitly enabled | Local; no production data |
| `test` | Automated tests | Deterministic fakes only; live adapters refused | Ephemeral test DB |
| `staging` | Production-like verification | Razorpay test mode, SMS/WhatsApp sandboxes, FCM test project, test buckets | Synthetic/test data only |
| `production` | Live gym | Real credentials from secret manager | Real member data |

`APP_ENV` gates behavior. The application refuses to start in production if placeholder secrets are detected or if `COOKIE_SECURE=false`.

## 2. Local prerequisites

| Tool | Status on current Windows machine | Notes |
| --- | --- | --- |
| Node 24 / npm 12 | Installed | Use `npm.cmd` (PowerShell blocks `.ps1`) |
| Python 3.13 + uv 0.12 | Installed | `uv sync` manages the backend environment |
| Git | Installed | |
| Docker + Compose | **Not installed** | Required for local PostgreSQL, Redis, MinIO unless provisioned another way |
| PostgreSQL 16 | Not installed system-wide; this checkout has local binaries and a test cluster under ignored `.local` | Test service must be started explicitly; this setup is machine-specific |
| Redis 7 | Not installed system-wide; this checkout has a local executable under ignored `.local` | Test service must be started explicitly; this setup is machine-specific |
| WSL | Service present, no distro | Not usable |
| OpenCode CLI | Desktop-bundled at `C:\Users\Asus\AppData\Roaming\ai.opencode.desktop\cli\2.4.6-x64\opencode-cli.exe` | npm `opencode` 2.5.1 binary is incompatible with this machine |

### Provisioning options (choose before Phase 2 verification)

1. **Docker Desktop** (recommended): once `infrastructure/docker/compose.dev.yml` is added, Compose can provide PostgreSQL 16, Redis 7, and MinIO. That file is not present yet.
2. **Native services** (alternative): install PostgreSQL 16 and Redis/Memurai for Windows, create `royal_gym` and `royal_gym_test` databases and a `royal_gym` role, set `DATABASE_URL`/`TEST_DATABASE_URL`/`REDIS_URL`. MinIO is still needed for storage integration tests unless using the filesystem fake.
3. **This checkout only:** the ignored `.local` directory contains PostgreSQL/Redis binaries and a test cluster used for the 22 December 2026 test run. It is not a portable setup and must not be committed.
4. **CI**: once a CI workflow is added, use service containers for integration + E2E. Record CI links as evidence. Unit tests and type checks still run locally.

Do not change the machine-wide PowerShell execution policy as a workaround. Use `.cmd` shims or the process-scoped `-ExecutionPolicy Bypass`.

## 3. Planned local topology

| Service | Port | Notes |
| --- | --- | --- |
| Member app (Next.js) | 3000 | Rewrites `/api/v1/*` to `http://localhost:8000` |
| Owner app (Next.js) | 3001 | Same rewrite |
| FastAPI | 8000 | `/api/v1`, `/api/v1/health/*` |
| PostgreSQL | 5433 (current local defaults) | `royal_gym` and `royal_gym_test` |
| Redis | 6379 | DB 0 app, DB 1 test |
| MinIO | 9000 / 9001 | S3 API / console |
| Mailpit or log-based mail | — | Optional; email is optional for the first release |

### Compose services (`infrastructure/docker/compose.dev.yml`, planned)

- `postgres`: `postgres:16`, named volume, healthcheck `pg_isready`, init script creating the test database and `btree_gist` extension.
- `redis`: `redis:7`, append-only off for dev, healthcheck.
- `minio`: pinned release, console on 9001, init job creating private/public buckets.
- `api`: optional container for parity; local development may run `uv run uvicorn` directly.
- `worker` / `beat`: optional containers using the same backend image.

Never commit real credentials to compose files. Use `.env` (git-ignored); commit only `.env.example`.

## 4. Local setup on this Windows checkout

```powershell
# Create .env only if it does not already exist, then replace the secret/password placeholders.
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Generate unique local values for SESSION_SECRET and OTP_PEPPER:
#   uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
# Generate separate Fernet keys for OWNER_TOTP_ENCRYPTION_KEY and DEVICE_TOKEN_ENCRYPTION_KEY:
#   uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# Set BOOTSTRAP_OWNER_PASSWORD to a local password of at least 10 characters.
# Keep DEV_OTP_IN_LOGS=false unless you need to read development OTPs in the API console.

# Dependencies
npm.cmd install
uv sync

# Start the local PostgreSQL cluster (this checkout only; .local is ignored).
& .local\pgsql\pgsql\bin\pg_ctl.exe start -D .local\pgdata -l .local\pg.log -o "-p 5433 -h 127.0.0.1"
# Start Redis in the background.
Start-Process -FilePath (Resolve-Path .local\redis\redis-server.exe) -ArgumentList '--port 6379 --bind 127.0.0.1 --save "" --appendonly no' -WindowStyle Hidden

# Migrate and seed the development database + bootstrap owner.
uv run alembic -c packages/database/alembic.ini upgrade head
npm.cmd run seed:dev

# Run these in three separate PowerShell terminals.
uv run uvicorn app.main:app --app-dir backend/api --reload --port 8000
npm.cmd run dev:member
npm.cmd run dev:owner

# Open http://localhost:3000 (member) and http://localhost:3001 (owner).
```

The local PostgreSQL/Redis binaries are specific to this checkout. Other machines need their own PostgreSQL/Redis installation; a portable Compose file is not present yet. The API uses local filesystem storage and development payment/SMS adapters by default; no MinIO or live provider credentials are required for this local start.

### Development owner bootstrap

- Development only: `BOOTSTRAP_OWNER_EMAIL`, `BOOTSTRAP_OWNER_PHONE`, `BOOTSTRAP_OWNER_NAME`, `BOOTSTRAP_OWNER_PASSWORD` seed a first owner via `npm.cmd run seed:dev` or `uv run python scripts/bootstrap_owner.py`. The standalone script refuses to run in production and test environments.
- If the configured email is new but the configured phone already belongs to an owner, bootstrap reuses that owner and preserves its existing login email and TOTP enrollment. It refuses to promote a non-owner found by phone.
- A new owner enrolls TOTP during first login; the setup secret is shown once and must be added manually to an authenticator app. Keep `OWNER_TOTP_ENCRYPTION_KEY` stable. If it is lost or changed, restore the original key or explicitly reset and re-enroll a development account; do not use a fixed OTP.
- For explicitly approved local recovery only: first set a new valid `OWNER_TOTP_ENCRYPTION_KEY` in ignored `.env`, then run `uv run python scripts/reset_dev_owner_totp.py --email <owner-email> --confirm`. This development-only command clears the targeted enrollment, revokes its owner sessions and pending login challenges, and writes an audit record. The next password login issues a fresh authenticator enrollment.
- Production owner creation: a one-time CLI on the server with secret-manager-injected env, or a super admin. Public signup does not exist.

### Development OTP

- `SMS_PROVIDER=dev`, `DEV_OTP_IN_LOGS=true`, `APP_ENV=development` → the OTP is printed to the local API console only.
- The API response never contains the code. If the console is unavailable, use the test adapter path from tests, not a bypass endpoint in the app.
- `http://localhost:8000/` intentionally returns API information JSON. The frontends run separately at `http://localhost:3000` (member) and `http://localhost:3001` (owner). API health routes are `/api/v1/health/live` and `/api/v1/health/ready`; `/health` is not defined.

## 5. Configuration reference

See `.env.example` for the full list. Key groups:

- App URLs and cookies (`APP_BASE_URL`, `MEMBER_APP_URL`, `OWNER_APP_URL`, `COOKIE_SECURE`, `COOKIE_DOMAIN`).
- Database/Redis (`DATABASE_URL`, `TEST_DATABASE_URL`, `REDIS_URL`).
- Secrets (`SESSION_SECRET`, `OTP_PEPPER`, `OWNER_TOTP_ENCRYPTION_KEY`, `DEVICE_TOKEN_ENCRYPTION_KEY`).
- SMS (`SMS_PROVIDER` = `dev|msg91|twilio`, provider keys, sender/template IDs).
- Razorpay (`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`, `RAZORPAY_ENV`).
- Storage (`STORAGE_ENDPOINT`, region, keys, buckets, path-style flag, signed URL TTL).
- FCM (`FCM_PROJECT_ID`, `FCM_SERVICE_ACCOUNT_FILE` or JSON from secret manager).
- WhatsApp (`WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_EMERGENCY_TEMPLATE_NAME`).
- Observability (`SENTRY_DSN`, `RELEASE_VERSION`).
- Business settings (`GRACE_DAYS`, `QR_TTL_SECONDS`, `SELF_REPORT_CUTOFF_HOUR`, `CROWD_MIN_WEEKS`, `CROWD_MIN_RECORDS`), mirrored in `system_settings` and editable by owner/super-admin where allowed.

Rules:

- Use separate credentials per environment. Never reuse production keys in staging.
- `RAZORPAY_ENV=test` must be enforced in non-production; the app refuses live keys when `APP_ENV != production`.
- Service account JSON files are mounted read-only from a secret mount and never committed.

## 6. Database migrations

- Alembic config: `backend/api/alembic.ini` (or `packages/database/alembic.ini` as scaffolded), migrations in `packages/database/migrations/`.
- Every change: migration + model + schema doc update + tests.
- Deploy order: backup → run migrations that are backward compatible with the previous app version → deploy app → verify. Destructive changes use expand/contract across releases.
- Release check: `uv run alembic current` reports head before starting traffic.
- Downgrades are tested in development; production rollback is forward-fix or restore from backup, not downgrade in place.

## 7. Production topology (planned)

Single VM or small managed platform is sufficient for one gym:

```text
Caddy (TLS via Let's Encrypt, HTTP->HTTPS)
  member.royalgym.example  -> Next.js member (127.0.0.1:3000)
  owner.royalgym.example   -> Next.js owner  (127.0.0.1:3001)
  api.royalgym.example     -> FastAPI        (127.0.0.1:8000)
  (or path-based /api proxied to FastAPI)

systemd or Compose:
  api (uvicorn/gunicorn workers)
  worker (Celery, queues: default,billing,notifications,attendance,ml,maintenance)
  beat (Celery Beat, single instance)
  redis (managed or private)
  caddy
Managed: PostgreSQL 16, S3-compatible private/public storage, optional managed Redis
```

- The member and owner apps are separate origins (subdomains). Cookies are host-only.
- The FastAPI service should only be reachable through Caddy/private network.
- PostgreSQL and Redis are never publicly exposed; firewall allows only the host/VPC.
- Use a dedicated deploy user; no root shells in app containers; read-only root filesystem where practical.
- Docker healthchecks and restart policies; resource limits for worker and API.
- Scheduled jobs (Celery Beat) run in exactly one beat process to avoid duplicate scheduling; task-level idempotency still required.

### Caddy sketch

```caddy
member.royalgym.example {
  encode zstd gzip
  reverse_proxy 127.0.0.1:3000
  header {
    Strict-Transport-Security "max-age=63072000; includeSubDomains"
  }
}
owner.royalgym.example {
  encode zstd gzip
  reverse_proxy 127.0.0.1:3001
  header {
    Strict-Transport-Security "max-age=63072000; includeSubDomains"
  }
}
api.royalgym.example {
  encode zstd gzip
  reverse_proxy 127.0.0.1:8000
}
```

Next.js rewrites `/api/v1/*` to the API origin so the browser uses same-origin requests for its own app. Razorpay's webhook targets `https://api.royalgym.example/api/v1/webhooks/razorpay`.

## 8. Background jobs and schedules (IST)

| Job | Schedule | Notes |
| --- | --- | --- |
| Membership status refresh (expire / promote scheduled) | Every 5 minutes and 00:00 IST | Access checks do not depend on it; keeps statuses and notifications accurate |
| Pre-expiry reminders | Daily 09:00 IST | Offsets from settings (e.g. 7, 3, 1 days before); dedupe keys; respects preferences/quiet hours |
| Post-expiry reminders | Daily 09:00 IST | Daily for up to 7 days after expiry, unless renewed; dedupe per day |
| Owner grace-period notifications | Daily 09:05 IST | After `grace_days`; queued once per member |
| Self-report prompts | Daily at cutoff (20:00 IST) | Only active members with no verified attendance that day; prompt row idempotent |
| Payment reconciliation | Hourly for recent 24 h; daily for 7 days | Compares pending local payments with Razorpay; flags mismatches |
| Quote publication | Every 15 minutes | Publishes scheduled quotes due today |
| Outbox dispatcher | Continuous (few seconds) | Claims due rows with `SKIP LOCKED`; enqueues tasks |
| Notification/alert retries | Continuous with backoff | Max attempts then `FAILED` for manual retry |
| Cart/order reservation expiry | Every 15 minutes | Releases stock for `RESERVED` orders past `reserved_until` |
| Crowd prediction generation | Daily 05:00 IST | Uses active model; handles insufficient data explicitly |
| Crowd model training | Weekly (Sunday 03:00 IST) and on demand | Only if thresholds are met |
| Session/OTP cleanup | Hourly | Delete expired/revoked sessions after retention, consumed/expired OTPs after 24 h |
| Device token cleanup | Daily | Remove revoked/stale tokens per FCM feedback |
| Data retention/anonymization | Daily | Progress photo deletions, expired exports, data requests follow-up |
| Backup verification hooks | Daily | Healthchecks/monitoring ping (external backup service) |

## 9. Backups and restore

- **PostgreSQL:** managed automated daily snapshots + point-in-time recovery if available; at minimum daily `pg_dump` encrypted and uploaded to a separate bucket/account with 30-day retention. Weekly retain for 12 weeks.
- **Object storage:** versioning + lifecycle on the private bucket; replicate or back up to a separate destination; 30-day retention for deleted private files is acceptable for member deletion, with true purge documented.
- **Secrets:** backed up in the secret manager/password manager, not in the database backup.
- **Restore drill (quarterly and before major releases):** restore the latest PostgreSQL backup into a clean instance, restore/sync objects, point a staging API at it, run smoke checks (owner login, member lookup, payment record, receipt fetch), record date, backup timestamp, RTO, issues.
- A backup that has never been restored is unverified. Track drill evidence in `PROGRESS.md`/operations log.

## 10. Release process

1. CI green on main (lint, typecheck, unit, integration, contract, build, E2E).
2. Create a tagged release and changelog entry (`RELEASE_VERSION`).
3. Take/verify a database backup.
4. Deploy migrations (backward compatible) and verify `alembic current`.
5. Deploy API, worker, beat; wait for `/health/ready` and worker heartbeat.
6. Deploy member app, then owner app; run smoke checks on both origins.
7. Verify provider webhooks reach the new API (test event or recent event log).
8. Watch error rate, 5xx, queue depth, payment reconciliation, and auth failures for 30 minutes.
9. Record the release in `docs/PROGRESS.md`.

### Rollback

- App rollback: redeploy the previous image/tag. Migrations must remain backward compatible for one release (expand/contract).
- Bad migration: forward-fix with a new migration; if data corruption, restore from backup into a new instance and cut over per incident runbook.
- Feature kill switch: system settings/feature flags where implemented; otherwise previous release.

## 11. Monitoring and alerting

- Uptime checks: member app, owner app, `/api/v1/health/live`, `/health/ready`.
- Error tracking: Sentry for API and both apps with PII scrubbing (`before_send`).
- Metrics/logs: request rate, 5xx rate, p95 latency, DB connection pool, Redis availability, Celery queue depth, failed tasks, outbox backlog, webhook failures, notification failures, backup job status, TLS certificate expiry.
- Alerts:
  - API 5xx > 2% for 5 minutes.
  - `/health/ready` failing twice consecutively.
  - Outbox pending older than 10 minutes or > 100 rows.
  - Emergency alert deliveries failing beyond retry budget.
  - Payment reconciliation mismatches > 0.
  - Backup failure or missed backup window.
  - Repeated owner login failures / OTP lockouts spike.
- Log redaction is enforced in code and tested.

## 12. Provider setup checklists

### Razorpay

1. Create test-mode account and key pair; set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_ENV=test`.
2. Add webhook URL `https://<api-host>/api/v1/webhooks/razorpay` with events `payment.captured`, `payment.failed`, `payment.authorized`, `order.paid`, `refund.created`, `refund.processed`, `refund.failed`; set `RAZORPAY_WEBHOOK_SECRET`.
3. Run staging smoke: order → Checkout → verify → webhook → receipt → refund.
4. Before production: complete KYC, switch to live keys via secret manager, register live webhook, confirm `RAZORPAY_ENV=production` only in production.

### SMS (MSG91 or Twilio)

1. Complete DLT/template registration in India as required for transactional OTP.
2. Configure sender/template IDs and provider credentials in staging.
3. Smoke test OTP delivery, timeout, and wrong-number handling.
4. Set `SMS_PROVIDER` and disable `DEV_OTP_IN_LOGS` in production.

### Firebase Cloud Messaging

1. Create Firebase project, add web app, generate VAPID key for web push; service worker configured in the member app.
2. Provide service account via mounted file/secret (`FCM_SERVICE_ACCOUNT_FILE` or JSON env) for server sends.
3. Test token registration, push receipt, token refresh, unregister, and failure cleanup.
4. Configure `DEVICE_TOKEN_ENCRYPTION_KEY`.

### WhatsApp Business Platform (Meta)

1. Create Meta app with WhatsApp product, business verification, phone number, permanent access token stored as `WHATSAPP_ACCESS_TOKEN`.
2. Create and get approval for the emergency alert template (`WHATSAPP_EMERGENCY_TEMPLATE_NAME`) with a short body and a URL button/link to the member app.
3. Set webhook URL `https://<api-host>/api/v1/webhooks/whatsapp` and verify token (`WHATSAPP_VERIFY_TOKEN`); subscribe to message status updates.
4. Test opt-in flow, template send to test numbers, delivery statuses, opt-out handling.
5. Never send bulk messages outside approved templates; keep emergency alerts concise.

### Object storage

1. Create private and public buckets; block all public access on the private bucket; allow public reads only on the public bucket via CDN/policy.
2. Create a scoped access key limited to these buckets.
3. Configure CORS for direct browser presigned POST from the two app origins only.
4. Lifecycle: abort incomplete multipart uploads; expire pending uploads; optional versioning on private bucket.
5. Verify with the signed URL and EXIF-stripping checks.

## 13. Incident response runbook

1. **Detect/confirm:** alert, report, or anomaly. Record time (UTC/IST) and reporter.
2. **Contain:** revoke sessions/keys if credential compromise is suspected; disable affected provider channel; rate-limit or take the affected endpoint offline behind Caddy if necessary.
3. **Preserve evidence:** keep audit logs, provider event logs, request IDs; do not overwrite logs.
4. **Assess privacy impact:** which members, what data (PII, progress photos, payment data), duration. Notify the owner/super admin.
5. **Remediate:** rotate secrets (`SESSION_SECRET` invalidates sessions; `OTP_PEPPER` invalidates OTPs; provider keys via dashboards; TOTP encryption key rotation requires re-enrollment), patch, deploy, verify.
6. **Notify:** assess DPDP breach notification obligations with legal counsel; notify affected members if required; document decisions.
7. **Review:** blameless post-incident notes within 5 working days, add regression tests, update this runbook.

Emergency contacts and provider support escalation paths are filled in by the gym owner before launch (not stored in the repository if sensitive).

## 14. Launch checklist

- [ ] All migrations applied; seed plans verified (₹700/30, ₹2,000/90).
- [ ] Production secrets generated and stored in secret manager; `.env` not present in image/repo.
- [ ] `COOKIE_SECURE=true`, HTTPS on all origins, HSTS, CSP verified in browser console.
- [ ] Owner account created, TOTP enrolled, super-admin recovery procedure documented.
- [ ] Razorpay live keys + live webhook verified with a real ₹1 test or controlled live check; refund path checked.
- [ ] SMS DLT/templates approved; OTP delivery verified on real Indian numbers.
- [ ] FCM + WhatsApp (if enabled) templates approved; emergency alert dry-run with the owner's own phone.
- [ ] Private bucket not publicly accessible; signed URL expiry verified.
- [ ] Backups running and a restore drill completed.
- [ ] Uptime/error alerts and queue monitoring active.
- [ ] Privacy notice and consent text reviewed by counsel; data request process documented.
- [ ] Support/on-call contact for the gym recorded.
- [ ] E2E and integration tests green in CI; manual provider smoke evidence recorded.
- [ ] `PROGRESS.md` and `HANDOFF.md` updated with release version and evidence.
