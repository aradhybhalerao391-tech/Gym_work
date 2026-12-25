# ROYAL GYM — System Architecture

Status: Phase 1 baseline. This document defines boundaries. If an implementation needs to cross a boundary, record the reason in `docs/DECISIONS.md` first.

## 1. Architectural style

ROYAL GYM is a **modular monolith** with two independent frontends.

- One FastAPI backend deployable.
- One PostgreSQL database.
- One Redis instance for cache, rate limits, and the Celery broker.
- Celery worker and beat processes from the same backend codebase.
- One private S3-compatible object store (MinIO locally, managed S3-compatible storage in production).
- No microservices, Kubernetes, or event streaming platform at initial scale.

The split between frontends is a product boundary, not a backend boundary. Both apps use the same API. The backend is the only component allowed to read/write the database or decide business outcomes.

```mermaid
flowchart LR
  M[Member browser] -->|HTTPS| MC[Member Next.js app]
  O[Owner browser] -->|HTTPS| OC[Owner Next.js app]
  MC -->|same-origin /api/v1| RP[Caddy / Next rewrite]
  OC -->|same-origin /api/v1| RP
  RP --> API[FastAPI modular monolith]
  API --> PG[(PostgreSQL)]
  API --> RD[(Redis)]
  API --> S3[(Private object storage)]
  API --> Q[Celery queues]
  Q --> W[Celery workers]
  Q --> B[Celery beat]
  W --> PG
  W --> S3
  W --> P[External providers]
  API --> P
  P -->|signed webhooks| API
```

### Why this shape

- One transaction boundary for payments, memberships, attendance, and stock.
- One authorization model.
- Low operational cost for one gym and 1,000 members.
- Python supports the API, workers, and scikit-learn without a second runtime.
- Two Next.js apps keep the member and owner interaction models independent while sharing packages.

## 2. Repository boundaries

```text
apps/member        Member UI. No DB access. Calls /api/v1.
apps/owner         Owner UI. No DB access. Calls /api/v1/owner/*.
backend/api        FastAPI routers, schemas, services, repositories.
backend/workers    Celery tasks, schedules, outbox dispatcher.
backend/ml         Feature pipeline, training, evaluation, inference.
packages/database  SQLAlchemy models, enums, Alembic migrations.
packages/shared-types  Generated OpenAPI types (no hand-maintained duplicates).
packages/validation    Zod form schemas for UX validation only.
packages/ui        Shared tokens, primitives, charts wrappers, brand components.
infrastructure     Compose, reverse proxy, deployment, backups.
docs               Architecture, requirements, decisions, operations.
assets             Original brand source files.
```

### Dependency rules

- `apps/*` may import `packages/ui`, `packages/validation`, and `packages/shared-types`.
- `apps/*` must not import backend code or database models.
- `backend/*` may import `packages/database`.
- `backend/workers` and `backend/ml` may import backend domain services, not the other way around.
- `packages/ui` must not import application-specific API clients or backend code.
- `packages/shared-types` is generated from FastAPI's OpenAPI document. Do not hand-edit generated files.
- `packages/validation` mirrors request shapes for UX; the backend re-validates everything.

## 3. Backend module map

```text
backend/api/
  main.py                 app factory, middleware, routers
  core/
    config.py             settings, environment validation
    security.py           cookies, CSRF, password/TOTP, token hashing
    errors.py             standard error envelope and handlers
    logging.py            structured logs, request IDs, redaction
    rate_limit.py         Redis token buckets
    time.py               UTC/Asia-Kolkata helpers
  modules/
    identity/             users, OTP, sessions, auth events, RBAC
    members/              member profiles, privacy settings, trainer assignments
    membership/           plans, memberships, expiration, extensions
    billing/              payments, Razorpay, webhooks, receipts, refunds, reconciliation
    attendance/           QR tokens, attendance, self-reports, confirmations, disputes
    support/              problem reports and attachments
    commerce/             products, variants, stock, orders, fulfillment
    training/             workout splits, sessions, fitness progress, photos
    engagement/           quotes, announcements, notifications, preferences
    assistant/            conversations, knowledge retrieval, intent, responses
    analytics/            owner dashboards, reports, exports
    forecasting/          crowd predictions and model metadata
    alerts/               emergency alerts and delivery records
    platform/             audit, files, outbox, provider adapters
  routers/
    public.py
    member_auth.py
    owner_auth.py
    member_*.py
    owner_*.py
    webhooks.py
    files.py
    health.py
```

Each module owns:
- Pydantic request/response schemas.
- Domain services with explicit transaction boundaries.
- Repository/query functions.
- Authorization dependencies.
- Tests.

Cross-module behavior goes through a service interface. For example, billing calls `membership_service.activate_for_payment(...)`; it does not update membership tables directly.

## 4. Request lifecycle

```mermaid
sequenceDiagram
  participant B as Browser
  participant N as Next app / Caddy
  participant F as FastAPI
  participant A as Auth dependency
  participant S as Domain service
  participant DB as PostgreSQL
  participant R as Redis
  participant O as Outbox

  B->>N: HTTPS request + session cookie + CSRF header
  N->>F: /api/v1/... (same-origin proxy)
  F->>F: request ID, security headers, rate limit
  F->>A: resolve session, audience, role
  A->>DB: session lookup + user status
  A->>R: rate-limit counters (if applicable)
  A-->>F: authenticated actor or 401/403
  F->>S: validated command/query
  S->>DB: transaction
  S->>O: write outbox event (same transaction)
  DB-->>S: commit
  S-->>F: domain result
  F-->>N: JSON + request ID
  N-->>B: response
  O-->>O: dispatcher enqueues Celery after commit
```

### Middleware order

1. Request ID / correlation ID.
2. Trusted proxy and client IP resolution.
3. Security headers.
4. CORS (restricted; normally same-origin).
5. Rate limiting for public/auth endpoints.
6. Session resolution.
7. Route authorization.
8. Validation.
9. Domain transaction.
10. Error mapping and structured logging.

### Standard error envelope

```json
{
  "error": {
    "code": "MEMBERSHIP_EXPIRED",
    "message": "An active membership is required for check-in.",
    "details": {},
    "request_id": "req_..."
  }
}
```

Never leak stack traces, SQL, provider secrets, or another member's data.

## 5. Authentication and sessions

### Member

- Two sign-in paths: (a) phone + OTP (self-registration and OTP-only accounts), and (b) owner-issued username/email/mobile + temporary password followed by mandatory strong-password setup (`must_change_password` gate; restricted session only reaches session/change-password/logout; OTP verification refuses to issue a session until the password is changed).
- Member password hashes use Argon2id; temporary passwords are 16 random characters returned once to the creating owner. Password change and owner credential reset/revoke invalidate every active member session server-side; password change issues a fresh rotated session.
- OTP challenge hashed with Argon2id or HMAC+pepper; 5-minute expiry; 5 attempts; 60-second resend; rate limits.
- Session token: 32 random bytes, stored as SHA-256 hash in `sessions`.
- Cookie: `rg_member_session`, `HttpOnly`, `Secure` in production, `SameSite=Lax`, `Path=/`.
- CSRF: non-HttpOnly `rg_member_csrf` + `X-CSRF-Token` on mutations; origin check.
- Session TTL: 30 days idle/sliding with absolute maximum; revocable.
- Login success/failure events recorded.

### Owner

- Email + password (Argon2id) + mandatory TOTP.
- Session token: `rg_owner_session`; shorter TTL (default 8 hours) and re-authentication for sensitive actions.
- CSRF: `rg_owner_csrf` + header.
- Owner accounts are bootstrapped/admin-created. No public signup.
- All owner mutations audited.

### Audience separation

Member and owner cookies have different names and audience values. A member session cannot satisfy an owner route even if the cookie is sent. Owner routes require role `OWNER` or `SUPER_ADMIN`; trainer routes (future) require an explicit assignment check.

## 6. API boundary

- Base path: `/api/v1`.
- Public: `/api/v1/public/*`, `/api/v1/webhooks/*`, `/api/v1/health`.
- Member: `/api/v1/auth/member/*`, `/api/v1/me/*`, and member-scoped resources.
- Owner: `/api/v1/auth/owner/*`, `/api/v1/owner/*`.
- Files: `/api/v1/files/*` with authorization and signed URLs.
- OpenAPI is generated by FastAPI. TypeScript types are generated from it. CI checks drift.

See `docs/API_SPECIFICATION.md` for endpoints and contracts.

### Frontend transport

In development:
- Member: `http://localhost:3000`
- Owner: `http://localhost:3001`
- API: `http://localhost:8000`
- Next.js rewrites `/api/v1/:path*` to the API.

In production:
- `member.example.com` and `owner.example.com` serve the Next apps.
- `api.example.com` or each app's `/api/*` path proxies to FastAPI through Caddy.
- Prefer same-origin proxying so cookies remain first-party and CSRF behavior is predictable.
- SSR may call the internal API URL, forwarding the incoming cookie; never call the DB from Next.js.

## 7. Data architecture

- PostgreSQL 16 is the source of truth.
- Migrations are Alembic-only; no manual production schema edits.
- Use UUIDv7 identifiers generated by the application.
- Use `timestamptz` for events; local dates for membership/attendance.
- Use `numeric(12,2)` for INR.
- Use check constraints for statuses and basic invariants.
- Use partial unique indexes and a GiST exclusion constraint to prevent overlapping active memberships.
- Use `ON DELETE RESTRICT` for financial/attendance history; cascade only for genuinely owned child rows.
- Audit logs are append-only.
- PII is minimized; progress photos are private.

See `docs/DATABASE_SCHEMA.md`.

## 8. Transactional outbox and background jobs

Domain code must not perform side effects (send WhatsApp, call Razorpay, send push) inside a database transaction.

Flow:
1. Domain transaction commits state + an `outbox_events` row.
2. Dispatcher claims pending rows with `FOR UPDATE SKIP LOCKED`.
3. Dispatcher enqueues Celery tasks with the outbox event ID.
4. Worker performs the side effect idempotently.
5. Worker marks the event processed or failed with a retry schedule.

Queues:
- `default` — general tasks.
- `billing` — payment verification, reconciliation, receipts, refunds.
- `notifications` — in-app, push, WhatsApp, SMS, email.
- `attendance` — reminders, self-report prompts, streak cache invalidation.
- `ml` — feature builds, training, prediction generation.
- `maintenance` — cleanup, retention, exports.

Scheduled jobs (Celery Beat, `Asia/Kolkata` where business-facing):
- Daily membership expiry/reminder pass.
- Daily self-report prompt pass.
- Payment reconciliation (hourly/daily).
- Quote publication.
- Notification retries/dead-letter review.
- Session/OTP cleanup.
- Crowd prediction generation (daily) and model retraining (weekly/monthly when data permits).
- Backup verification/monitoring hooks.

Idempotency:
- Each task has a stable dedupe key or outbox ID.
- Notification sends use a unique `dedupe_key`.
- Webhook handlers use `payment_webhook_events.provider_event_id`.
- Payment verification uses unique provider payment ID.
- Emergency deliveries use `(alert_id, user_id, channel)` unique.

Failure policy:
- Retry transient provider/network errors with exponential backoff and jitter.
- Do not retry permanent validation errors.
- Store terminal errors for owner/ops review.
- Do not silently drop notifications or payments.

## 9. Payments

```mermaid
sequenceDiagram
  participant M as Member app
  participant API as FastAPI
  participant RZ as Razorpay
  participant DB as PostgreSQL
  participant W as Webhook

  M->>API: POST /payments/orders {plan_code, idempotency_key}
  API->>DB: load active plan, create payment CREATED
  API->>RZ: create order (server amount)
  RZ-->>API: order_id
  API->>DB: store provider_order_id
  API-->>M: order_id, public key, amount
  M->>RZ: Checkout
  RZ-->>M: payment_id + signature
  M->>API: POST /payments/verify {order_id, payment_id, signature}
  API->>API: verify HMAC signature
  API->>RZ: fetch payment/order, validate amount/status
  API->>DB: transaction: mark captured, activate membership, receipt, outbox
  RZ->>W: payment.captured webhook
  W->>API: POST /webhooks/razorpay (signature)
  API->>DB: insert unique webhook event
  API->>DB: idempotent reconcile; no double activation
  API-->>W: 200
```

Rules:
- The server creates the order amount from the database plan.
- The client receives only the order ID and public key.
- Signature verification uses the raw webhook body and the configured secret.
- Always verify the provider payment status and amount; do not trust the checkout callback.
- Activate membership in the same transaction as payment capture.
- A duplicate webhook returns 200 without a second activation.
- Failed payments remain failed; they do not activate.
- Offline payments are a separate provider/method and require owner authorization + audit.
- Reconciliation is a job, not a manual assumption.

## 10. Attendance

```mermaid
sequenceDiagram
  participant O as Owner app
  participant API as FastAPI
  participant DB as PostgreSQL
  participant M as Member app

  O->>API: POST /owner/qr-tokens
  API->>DB: store token hash + expires_at
  API-->>O: token + short code + expires_at
  M->>API: POST /attendance/qr-checkin {token}
  API->>DB: validate token hash, expiry, revocation
  API->>DB: validate active membership
  API->>DB: upsert today's attendance VERIFIED
  API-->>M: attendance state
```

- QR TTL default 60 seconds; token stored as a hash; old tokens revoked/expired.
- One attendance row per member per local date.
- If already verified, return 409 with the existing record.
- If a self-report exists, upgrade to verified and audit the transition.
- Self-report prompts are queued after the cutoff; response is idempotent.
- Verified streak uses only `VERIFIED`.
- Owner manual verification is explicit and audited; it must not silently convert self-reports.

## 11. Files and storage

Buckets:
- `royal-gym-private`: progress photos, report attachments, receipts, private exports.
- `royal-gym-public`: approved product images, brand derivatives, quote images intended for publication.

Rules:
- Upload through a server-issued presigned POST or server-side streaming upload.
- Validate MIME, extension, magic bytes, dimensions, and size.
- Re-encode images; strip EXIF/GPS.
- Store metadata in `file_objects` with owner and purpose.
- Never serve private objects directly. Issue a short-lived signed URL after an authorization check.
- Progress-photo access requires member ownership or explicit member sharing permission + owner audit.
- Receipts are private to the member and authorized owner roles.

## 12. Notifications

Channels: in-app, FCM push, WhatsApp Business Platform, SMS, email (optional).

- Member preferences and quiet hours are respected.
- WhatsApp requires opt-in/consent and approved templates; do not send arbitrary bulk messages.
- Emergency alerts use batching, retry, and delivery records.
- Dedupe keys prevent repeated reminders.
- Provider failures are visible to operations; no silent loss.
- Development uses fake adapters and writes deliveries to a local inbox/log.

## 13. Analytics and ML

- Owner analytics query indexed aggregates and are paginated/limited.
- Redis caches safe aggregates with short TTL; invalidate on relevant writes.
- Crowd prediction uses only aggregated attendance/calendar data.
- Data sufficiency gate: default fewer than 8 weeks or 500 verified attendance records means `INSUFFICIENT_DATA`.
- Baseline day/hour averages are always available. Random Forest / HistGradientBoosting only after evaluation.
- Time-based split; report MAE/RMSE, sample counts, model version, evaluation window.
- Predictions are guidance, not a guarantee of occupancy or safety.

## 14. Deployment topology

Initial production recommendation for one gym:

```text
Caddy (TLS, reverse proxy)
  ├── member Next.js
  ├── owner Next.js
  └── /api -> FastAPI
FastAPI (uvicorn/gunicorn)
Celery worker + Celery beat
PostgreSQL 16 (managed or dedicated)
Redis 7
S3-compatible private/public object storage
Sentry / uptime monitoring
```

A single VM with Docker Compose is acceptable for initial scale if backups and isolation are configured. Managed PostgreSQL and object storage are preferred for durability. Do not introduce Kubernetes.

### Environments

- `development`: local fake providers; debug logging; no real sends.
- `test`: CI, ephemeral PostgreSQL/Redis, deterministic adapters.
- `staging`: production-like, provider sandboxes, test data only.
- `production`: real providers, strict secrets, backups, monitoring.

### Health

- `/api/v1/health/live` — process alive.
- `/api/v1/health/ready` — DB/Redis/storage checks with bounded timeout.
- Worker heartbeat and queue depth monitoring.
- Migration status check before release.

## 15. Observability

- Structured JSON logs with request ID, actor ID (redacted), route, status, latency.
- No OTPs, session tokens, payment secrets, full phone numbers, or file URLs in logs.
- Sentry for exceptions; release version and environment tags.
- Metrics: request rate/latency/error rate, DB pool, Redis, queue depth, job failures, payment webhook failures, notification delivery.
- Audit log is separate from application logs.
- Alerts: API 5xx, queue backlog, payment reconciliation mismatch, failed emergency deliveries, backup failure, certificate expiry.

## 16. Performance budgets

Initial scale: 1,000 members.

- List endpoints: server-side pagination (default 25, max 100).
- Avoid N+1 queries; use explicit joins/aggregates.
- Index common filters and date ranges.
- Cache public quotes, dashboard aggregates, and leaderboards with short TTL and invalidation.
- Lazy-load Recharts and 3D assets.
- Optimize images via Next.js/Sharp; limit upload sizes.
- Payment and provider calls have timeouts and retries.
- Target p95 < 500 ms for normal authenticated reads, excluding provider calls and heavy reports. Measure in staging; do not claim without evidence.

## 17. Failure modes

| Failure | Expected behavior |
| --- | --- |
| Redis unavailable | Rate limiting fails closed for auth/payment; non-critical caches bypass; jobs pause/retry; API remains read-capable where safe. |
| PostgreSQL unavailable | API returns 503; no state changes; health fails; alert. |
| Razorpay unavailable | Payment order/verification fails with a safe error; no membership activation; retry/reconcile later. |
| Duplicate webhook | Unique event insert + idempotent handler; 200; no double extension. |
| Worker crash | Outbox row remains pending/retryable; task idempotent; alert on backlog. |
| Storage unavailable | Upload/access fails safely; private data not exposed; retry. |
| ML insufficient data | Explicit `INSUFFICIENT_DATA`; baseline/no prediction; no fabricated accuracy. |
| Notification provider failure | Delivery record `FAILED` with attempts; retry; owner/ops visibility. |
| Session theft | Revocation, short owner sessions, audit, CSRF, secure cookies; incident runbook. |

## 18. Architecture decision records

Non-obvious decisions are recorded in `docs/DECISIONS.md`. Read it before changing:
- Modular monolith vs services.
- Two apps + same-origin proxy.
- Member auth: phone + OTP with owner-issued username/password credentials and mandatory first-login password setup; owner password + TOTP.
- Cookie sessions + CSRF.
- Outbox + Celery.
- Daily attendance uniqueness.
- Desktop QR short code.
- Offline merchandise payment.
- The initial tee preview uses a bundled model; owner-managed replacement models remain approval-gated.
- Imperial Noir design language (Midnight/Gold/Ivory/Graphite) with self-hosted Cormorant Garamond, Manrope and Bebas Neue; GSAP/ScrollTrigger motion in the member app, Motion in the owner console.
- Re-authentication is enforced by the server (`REAUTH_REQUIRED`); the owner client opens the verification dialog and retries the action after success rather than deciding locally.
- Template/RAG assistant.
- ML data sufficiency.
- Local environment limitations.
- Agent/model routing.
