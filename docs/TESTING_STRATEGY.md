# ROYAL GYM — Testing Strategy

Status: Phase 1 baseline. This document defines how "done" is proven. A feature is not complete because it renders or because a happy-path unit test passes.

## 1. Test layers

| Layer | Tooling | Runs against | What it proves |
| --- | --- | --- | --- |
| Static checks | Ruff, mypy (backend), TypeScript `tsc --noEmit`, ESLint, OpenAPI drift check | Source | Types, lint, contract drift |
| Backend unit | pytest | Python only, deterministic fakes | Pure domain rules: pricing, date math, state transitions, validators, policy helpers |
| Backend integration | pytest + PostgreSQL + Redis | Real PostgreSQL 16, Redis 7 | Constraints, transactions, row locks, idempotency, outbox, queries, migrations |
| API tests | pytest + httpx ASGITransport | Real FastAPI app + PostgreSQL + Redis | Status codes, cookies, CSRF, authz, error envelope, pagination, end-to-end service flows |
| Frontend unit/component | Vitest + Testing Library + axe | jsdom | Rendering, state handling, accessibility basics, form validation UX |
| End-to-end | Playwright | Both Next.js apps + FastAPI + PostgreSQL + Redis + fake providers | Real browser workflows: register → pay (fake gateway) → activate → check in → renew; owner operations |
| Provider smoke (staging only) | Manual/scripted checklist | Razorpay test mode, SMS sandbox, WhatsApp sandbox, FCM, S3-compatible storage | Real provider wiring before production |
| Non-functional | k6 or Locust later; query plans; lighthouse-style checks | Staging | p95 latency budget, list pagination, no N+1; not claimed before measured |

**Current environment (25 December 2026):** Docker is not installed on the Windows development machine. Local PostgreSQL 16 (`.local/pgdata`, port 5433) and Redis (port 6379) run as machine-local processes so the PostgreSQL/Redis integration and API suite can execute locally against `royal_gym_test` (rebuilt from the Alembic head before the run). Container/Compose verification and CI remain unverified. Integration tests remain marked `@pytest.mark.integration` and must never be reported as passed when skipped.

## 2. Test database rules

- Separate database `royal_gym_test`; never point tests at development or production data.
- Tests run with `APP_ENV=test`; the app refuses real provider adapters in `test` mode.
- Schema is created by running Alembic migrations up from empty (`alembic upgrade head`), not `metadata.create_all()`, so migrations themselves are tested. A separate test asserts `alembic downgrade base` then `upgrade head` succeeds on a scratch database.
- Isolation: each test runs in a transaction rolled back at teardown; tests that need committed concurrent transactions (row locks, duplicate webhook races) use a dedicated database/schema reset and must not run in parallel against the same schema.
- `btree_gist` extension is created by migration 0001.
- Time: `time-machine` or `freezegun` freezes UTC time; all date-boundary tests use explicit `Asia/Kolkata` instants.

## 3. Deterministic fake providers

All fakes live in `backend/tests/fakes/` (and a `backend/app/testing/` provider bundle enabled only when `APP_ENV=test`). Fakes record calls for assertions and never hit the network.

| Interface | Fake behavior |
| --- | --- |
| `SmsSender` | Records `(phone, message)`; exposes last OTP through a test-only accessor (not through API responses). Can simulate provider failure. |
| `PaymentGateway` | Creates deterministic order IDs (`order_test_...`), signs checkout payloads with a test secret, simulates `captured`, `failed`, `pending`, `authorized`, amount mismatch, timeout. Verifies signatures like the real adapter. |
| `WebhookVerifier` | HMAC-SHA256 over raw body with test webhook secret; tests can send invalid/valid signatures. |
| `PushSender` | Records messages per device token; can fail per token. |
| `WhatsAppSender` | Records template sends; enforces that the recipient has consent in tests that assert policy. |
| `ObjectStorage` | Local filesystem-backed private/public buckets under a temp directory; presigned URLs are opaque test URLs served by a test route that checks expiry. The real S3 adapter is covered by a staging smoke checklist, not local unit tests. |
| `Clock` | Injectable UTC clock with fixed IST conversion. |
| `ReceiptRenderer` | Renders a minimal deterministic PDF (or HTML-to-PDF) for tests; real renderer is integration-tested. |

Tests must fail if a live provider call is attempted in `APP_ENV=test` (guard in adapter factory).

## 4. Backend fixtures and factories

- `app` fixture with dependency overrides for providers, settings, clock.
- `db_session` transactional session.
- Factories: `make_user(role=MEMBER)`, `make_member_profile`, `make_owner`, `make_plan(...)`, `make_membership(...)`, `make_payment(...)`, `make_attendance(...)`, `make_product_variant(...)`.
- Phone numbers use a clearly fictitious test range (e.g. `+919000000001`…) and emails `@example.test`.
- Seeded reference data (plans, settings, exercises) loaded by migrations; tests assert the seed values (Monthly 700/30, Quarterly 2000/90).
- Error envelope assertions via a helper that validates `error.code`, `error.message`, `error.request_id`, and absence of stack traces.

## 5. Date and money rules to test explicitly

- Currency math uses `Decimal`, not float. Plan price 700.00/2000.00; amounts in API responses are decimal strings.
- Business date = `now_utc.astimezone(Asia/Kolkata).date()`.
- Boundary: `2026-12-21T18:29:59Z` is `2026-12-21 23:59:59 IST` (same IST date); `2026-12-21T18:30:00Z` is `2026-12-22 00:00:00 IST` (next IST date).
- Membership `[starts_on, ends_on]` inclusive. A 30-day plan starting 1 Jan ends 30 Jan; a 90-day plan starting 1 Jan ends 31 Mar (non-leap; test leap year separately).
- Access ends at the end of `ends_on` IST; the next day the membership is effectively expired even before the job flips status (access check must compute from dates and status, not rely only on the job).
- Early renewal captured while active (ends 30 Jan) creates `SCHEDULED` `[31 Jan, 1 Mar]` for the 30-day plan; renewal of an expired membership starts today IST.
- QR TTL: token valid at `expires_at - 1s`, rejected at `expires_at` (use `<= now` check).
- Reminder dedupe: one pre-expiry reminder per configured offset and one per post-expiry day; no duplicate on job re-run.
- Self-report cutoff 20:00 IST: job before cutoff sends nothing; at/after cutoff only for members with active membership and no verified attendance that day.
- Grace period days: after `ends_on + grace_days`, owner notification queued once.

## 6. Required backend test matrix

Legend: U = unit (no DB), I = integration/API (PostgreSQL + Redis required).

### Authentication and sessions

| ID | Test | Layer |
| --- | --- | --- |
| AUTH-01 | OTP request returns uniform 202 for known and unknown phone | I |
| AUTH-02 | OTP code stored hashed; raw code absent from DB and from API response | I |
| AUTH-03 | Expired OTP rejected (`OTP_EXPIRED`) | I |
| AUTH-04 | Replayed/consumed OTP rejected | I |
| AUTH-05 | 5 wrong attempts lock the challenge; 6th rejected even with correct code | I |
| AUTH-06 | Resend before 60 s returns 429 without sending a new OTP | I |
| AUTH-07 | Per-phone and per-IP request limits enforced | I |
| AUTH-08 | Verify new phone without name → 409 `PROFILE_REQUIRED`, no account/session created | I |
| AUTH-09 | Verify new phone with name creates MEMBER user, `ACTIVE` session, secure cookie flags | I |
| AUTH-10 | Member cookie cannot access `/owner/*` (403) and owner cookie cannot access `/me/*` (403/401) | I |
| AUTH-11 | `POST /me/*` without `X-CSRF-Token` or with mismatched origin → 403 `CSRF_FAILED` | I |
| AUTH-12 | Logout and revoke-all invalidate sessions server-side | I |
| AUTH-13 | Session expiry and absolute expiry enforced | I |
| AUTH-14 | Owner login requires password then TOTP; password-only gives no session | I |
| AUTH-15 | TOTP replay of same/earlier step rejected | I |
| AUTH-16 | Reauth required for sensitive owner action if `reauthenticated_at` older than 10 min (or null) | I |
| AUTH-17 | Rate limit fails closed when Redis unavailable | I |
| AUTH-18 | Phone normalization: `9876543210` → `+919876543210`; invalid rejected | U |
| AUTH-19 | Argon2id verification and TOTP window unit tests | U |
| AUTH-20 | Owner creates member → username derivation (email local part, explicit, name slug) with collision suffixes; returns one-time temporary password; DB stores only Argon2id hash; `must_change_password=true`; audit has no secret | I |
| AUTH-21 | Temporary password login → restricted session; `/me/*` returns `403 PASSWORD_CHANGE_REQUIRED`; OTP verify also refuses; weak passwords rejected (`422 WEAK_PASSWORD`); strong password change revokes all member sessions, rotates cookie, clears flag; old temporary password fails | I |
| AUTH-22 | Owner reset credentials (optional new username, conflicts) invalidates old password, forces change and revokes sessions; revoke-sessions returns count; member cannot call owner credential endpoints; anonymized member rejected (`MEMBER_ANONYMIZED`) | I |

### Membership

| ID | Test | Layer |
| --- | --- | --- |
| MEM-01 | Seed plans are Monthly 700/30 and Quarterly 2000/90 | I |
| MEM-02 | Second `ACTIVE` membership for same member fails (constraint + service) | I |
| MEM-03 | Overlapping dates in any non-cancelled status fail exclusion constraint | I |
| MEM-04 | Captured payment with active membership creates `SCHEDULED` next period, no overlap | I |
| MEM-05 | `SCHEDULED` promoted to `ACTIVE` on start date by job; idempotent on re-run | I |
| MEM-06 | Membership expired (past `ends_on` IST) denies check-in even before job flips status | I |
| MEM-07 | Extend changes end date, writes event + audit, cannot overlap next scheduled | I |
| MEM-08 | Suspend blocks access; resume restores; both audited | I |
| MEM-09 | Cancel requires re-auth, audited, frees overlap | I |
| MEM-10 | Payment captured while suspended creates no membership and notifies owner | I |
| MEM-11 | Activate-from-payment after suspension resolution links membership exactly once | I |
| MEM-12 | Plan price change leaves existing snapshots and memberships unchanged; audited | I |

### Payments

| ID | Test | Layer |
| --- | --- | --- |
| PAY-01 | Order amount comes from DB plan even if body includes extra `amount` field (rejected/ignored) | I |
| PAY-02 | Order creation requires Idempotency-Key; replay returns same order; different hash → 409 | I |
| PAY-03 | Invalid checkout signature → 400, payment unchanged, no membership | I |
| PAY-04 | Valid signature but provider status `failed` → payment `FAILED`, no membership | I |
| PAY-05 | Valid signature and captured, but provider amount/currency mismatch → no activation, flagged | I |
| PAY-06 | Valid captured payment creates payment `CAPTURED`, membership `ACTIVE`, event, audit, outbox in one transaction | I |
| PAY-07 | Duplicate `/verify` with same provider payment returns same membership; no second extension | I |
| PAY-08 | Reusing the same provider payment ID for another payment fails unique constraint | I |
| PAY-09 | Webhook with invalid signature → 401, nothing stored as processed | I |
| PAY-10 | Valid webhook before `/verify` captures and activates; later `/verify` returns same state | I |
| PAY-11 | Duplicate webhook with same event ID returns 200 and does not activate twice | I |
| PAY-12 | `payment.failed` webhook after capture does not downgrade captured payment | I |
| PAY-13 | Failed payment leaves membership untouched | I |
| PAY-14 | Refund requires re-auth, amount ≤ captured minus previous refunds, audited | I |
| PAY-15 | Offline payment records `provider=OFFLINE`, is audited, activates membership, cannot be created by member | I |
| PAY-16 | Provider timeout during order creation leaves no orphan `CAPTURED` payment; safe error | I |
| PAY-17 | Receipt generated only for captured payments; signed URL private to owner of payment | I |

### Attendance

| ID | Test | Layer |
| --- | --- | --- |
| ATT-01 | Owner generates QR token; DB stores only hashes; raw token returned once | I |
| ATT-02 | Generating a new token revokes previous | I |
| ATT-03 | Valid token with active membership creates `VERIFIED` attendance for today IST | I |
| ATT-04 | Expired token rejected (`QR_TOKEN_EXPIRED`) | I |
| ATT-05 | Revoked token rejected (`QR_TOKEN_REVOKED`) | I |
| ATT-06 | Duplicate verified attendance returns 409 with existing record; still one row | I |
| ATT-07 | Member without active membership gets 403 `MEMBERSHIP_INACTIVE`; token not consumed incorrectly | I |
| ATT-08 | Short-code lookup works only while token valid; wrong code 404; rate limited | I |
| ATT-09 | Self-report cannot be submitted by member without a prompt for today | I |
| ATT-10 | Prompt job runs only after 20:00 IST, only for active members without verified attendance; idempotent | I |
| ATT-11 | Self-report `YES` creates `SELF_REPORTED`, never `VERIFIED`; `NO` creates no attendance | I |
| ATT-12 | Self-report response idempotent; changing answer → 409 | I |
| ATT-13 | Self-report upgraded by valid QR → `VERIFIED`, method `QR`, audit of transition | I |
| ATT-14 | Verified streak counts `VERIFIED` days only; self-reported excluded | I |
| ATT-15 | Leaderboard includes opt-in members only and uses verified days only; deterministic ties | I |
| ATT-16 | Owner manual verify/reject requires note/reason and is audited | I |
| ATT-17 | Self-reported excluded from verified analytics and forecast training data | I |
| ATT-18 | Concurrent check-ins for same member/date: one verified row, one 409 | I |

### Files and privacy

| ID | Test | Layer |
| --- | --- | --- |
| FILE-01 | Upload intent rejects disallowed MIME, oversize, and purpose not allowed for role | I |
| FILE-02 | Completion validates object existence/size; image re-encode strips EXIF | I |
| FILE-03 | Private file URL cannot be fetched without authorization | I |
| FILE-04 | Signed URL expires after TTL | I |
| FILE-05 | Member A cannot fetch member B's progress photo or report attachment | I |
| FILE-06 | Owner sees progress only when sharing is SUMMARY/PHOTOS; photos only when PHOTOS | I |
| FILE-07 | Every owner progress access writes an audit log | I |
| FILE-08 | Receipt URL accessible to payment owner and authorized owner only | I |

### Reports, merchandise, progress, workouts

| ID | Test | Layer |
| --- | --- | --- |
| REP-01 | Member creates report with optional attachment; only own reports listed | I |
| REP-02 | Member cannot read another member's report (404) | I |
| REP-03 | Owner status transitions recorded as events; resolve requires response + notifies member | I |
| MERCH-01 | Reservation decrements availability atomically; stock_reserved ≤ stock_on_hand holds | I |
| MERCH-02 | Two concurrent reservations for last unit: one succeeds, one `INSUFFICIENT_STOCK` | I |
| MERCH-03 | Member cancel releases reserved stock with movement | I |
| MERCH-04 | Expiry job releases stock and marks `EXPIRED` idempotently | I |
| MERCH-05 | Fulfillment without recorded payment fails; with payment creates offline payment, `SALE` movement, updates counts | I |
| MERCH-06 | Stock adjustment cannot make on-hand negative or below reserved; audited | I |
| MERCH-07 | Order total computed server-side from variant prices | I |
| PROG-01 | Progress entry unique per member/date; member-scoped CRUD | I |
| PROG-02 | Deleting progress soft-deletes and queues object deletion | I |
| WORK-01 | Generated split respects available days and avoids consecutive same muscle groups | U |
| WORK-02 | Missed session with reschedule keeps original row as `RESCHEDULED` and creates/shifts safely | I |
| QUOTE-01 | Quote language fallback to EN; only published and active quotes returned publicly | I |
| QUOTE-02 | Quote with author but no source/license is rejected by owner validation | I |

### Owner operations, analytics, ML, alerts

| ID | Test | Layer |
| --- | --- | --- |
| OWN-01 | Member list paginates server-side (25 default, max 100); filters work | I |
| OWN-02 | Sensitive owner actions write audit rows with actor, reason, before/after | I |
| OWN-03 | Non-owner role gets 403 on all `/owner/*` routes (route sweep test) | I |
| AN-01 | Dashboard counts match inserted fixtures; IST boundaries for today/month | I |
| AN-02 | Empty database returns zeroed/empty structures, not errors or fake values | I |
| AN-03 | Occupancy estimate labelled and computed from verified check-ins window | I |
| ML-01 | Fewer than 8 weeks or 500 records → `INSUFFICIENT_DATA` with requirements/available | U/I |
| ML-02 | Time-based split only; no future leakage (assert max train date < min test date) | U |
| ML-03 | Baseline MAE/RMSE calculated and reported with sample count | U |
| ML-04 | Forecast for today past hours returns only remaining hours (or explicit rule) | U |
| ALERT-01 | Alert creation writes alert + deliveries + outbox in one transaction; no provider call in request | I |
| ALERT-02 | Delivery worker sends via fakes, records attempts/status; retry idempotent per `(alert, user, channel)` | I |
| ALERT-03 | WhatsApp channel skips members without consent, records `SKIPPED` reason | I |
| ALERT-04 | Duplicate alert request with same Idempotency-Key returns same alert, no duplicate deliveries | I |
| ALERT-05 | Retry-failed requeues only failed deliveries | I |
| ALERT-06 | `CRITICAL` alert requires recent re-auth | I |
| OPS-01 | Outbox dispatcher claims rows with `FOR UPDATE SKIP LOCKED`, marks processed/failed, retries with backoff | I |
| OPS-02 | Auth/event logs redact OTP, session token, signatures, phone/email | U |
| ML/FILE/… | Migration upgrade/downgrade round trip | I |

## 7. Frontend and E2E tests

### Component tests (Vitest + Testing Library + axe)

- Every primitive renders states, supports keyboard, exposes accessible names/roles, and passes axe for its rendered markup.
- Forms: validation messages associated with inputs; submit disabled only while pending, not as a substitute for validation.
- Status badges: label present for every status (assert text, not just class).
- Owner tables: sortable header `aria-sort`, keyboard row activation, empty/loading/error states.
- Charts: accessible table toggle renders equivalent rows.
- Payment UI: never shows success without a verified API response (mock 200 verify vs pending/failed).
- Attendance UI: verified vs self-reported labels never collapse to the same text.
- 3D: the bundled `royal-gym-tee` model renders when no owner-managed model exists; pending/rejected replacement models do not mount a canvas, approved replacements use their API URL, and the rotation/scale controls remain keyboard accessible.

### Scripted browser verification (current phase)

- No automated Playwright suite exists yet. Browser workflows are exercised in the in-app browser and with a headless Chrome helper against the local dev stack: owner creates member and reads one-time credentials → member signs in with temporary password → `/set-password` rejects weak password and accepts strong password → dashboard; logout; old temporary password rejected; owner reset revokes the member session; new temporary password forces setup again; owner Settings renders runtime config. Member merchandise showroom verified with the bundled GLB (canvas renders, front/back controls, reserve order, order history). Screenshots at 1440 px are captured for member and owner primary routes. These are manual/scripted checks recorded in `PROGRESS.md`, not a CI E2E suite.

### Playwright E2E (runs in CI with real Postgres/Redis + fake providers)

1. **Member journey:** register with name+phone (fake OTP retrieved from test-only endpoint or dev log fixture) → dashboard shows no membership → choose Monthly → fake Razorpay checkout → verify → membership active for 30 days (assert IST dates) → owner generates QR → member checks in → verified attendance and streak 1 → owner view shows verified.
1b. **Credential journey:** owner creates member (temporary password) → member signs in with temporary password → forced `/set-password` → weak password rejected → strong password set → dashboard → logout → old temporary password rejected → new password works; owner reset credentials revokes active member session.
2. **Renewal:** active member renews early → payment captured → next period shown as scheduled starting after current end → duplicate webhook replay does not change dates.
3. **Self-report:** after cutoff (clock control or seeded prompt) member responds Yes → attendance `SELF_REPORTED` in both apps → leaderboard/streak unaffected → later QR upgrades to `VERIFIED`.
4. **Owner operations:** login with password+TOTP → generate QR → manual attendance → record offline payment → member sees membership → suspend/resume → extend with reason → audit entries visible.
5. **Merchandise:** owner creates product/variant with stock → member reserves last unit in size M → owner records pickup payment → fulfills → stock 0; second member sees out of stock.
6. **Reports:** member submits with attachment → owner views attachment, responds, resolves → member sees resolution and notification.
7. **Security spot checks:** member opens `/owner` and gets no owner UI/data; API call to `/owner/members` with member cookie returns 403; logout revokes.
8. **Accessibility smoke:** keyboard-only path through login, dashboard primary action, owner member search, dialog confirm; axe scan on key pages (no serious/critical violations).

E2E specs live in `e2e/` and use a dedicated seeded test stack. They must not depend on production credentials.

### Manual/staging checklist (provider wiring)

Not automatable locally; must be executed before production and recorded with date/evidence:

- Razorpay test-mode order → checkout → captured → webhook received with valid signature → refund processed → webhook for refund.
- MSG91/Twilio OTP delivered to a controlled test number; failure/timeout handling.
- FCM web push received in a real browser with VAPID/service worker configured; token unregister.
- WhatsApp Business sandbox/template message delivered; opt-out respected; status webhook updates delivery.
- S3-compatible storage: private bucket blocks anonymous GET; presigned upload works; signed URL expires; image re-encode strips EXIF.
- Backup restore drill from latest backup into a clean database and object store; verify app boots and key records exist.

## 8. CI pipeline

Proposed `.github/workflows/ci.yml` (created in Phase 1; not yet present):

1. `lint-typecheck`: `uv run ruff check .`, `uv run mypy backend packages`, `npm.cmd run typecheck`, `npm.cmd run lint`.
2. `backend-unit`: `uv run pytest -m "not integration"`.
3. `backend-integration`: services `postgres:16` + `redis:7`; `uv run alembic upgrade head`; `uv run pytest -m integration`; migration round-trip on scratch DB.
4. `frontend-unit`: `npm.cmd run test`.
5. `contract`: export OpenAPI, generate TS types, fail on diff.
6. `build`: build both Next apps and backend image.
7. `e2e`: Playwright against composed stack with fake providers, upload traces/screenshots on failure.
8. `security`: dependency audit and secret scan (gitleaks/trufflehog) — non-blocking findings reviewed.

Branch protection: required checks listed above. No merge with failing tests.

## 9. Evidence discipline

- Every progress update lists exact commands and results, e.g. `uv run pytest -m "not integration"` → `34 passed`.
- Integration tests that did not run are listed as blocked with the missing dependency (`Docker/PostgreSQL/Redis not installed`).
- A test that was skipped is never reported as passed.
- Every bug fix adds a regression test.
- Coverage: track branch coverage for `backend/api/modules/{identity,billing,membership,attendance,files}`; target ≥ 85% on those modules. Coverage is not a substitute for scenario tests.
- Screenshots or Playwright traces are attached as evidence for UI work when available. Vision-capable QA agent may review them.

## 10. Definition of test-complete for a feature

- [ ] Unit tests for domain rules and edge cases.
- [ ] Integration tests for DB constraints/transactions where the feature writes.
- [ ] API tests for success, validation, unauthorized, forbidden, not-found, conflict, rate-limit paths.
- [ ] Authorization tests including cross-user access.
- [ ] Idempotency/duplicate tests for money, attendance, stock, alerts.
- [ ] Audit assertions for sensitive actions.
- [ ] Frontend component tests for states and accessibility.
- [ ] E2E path added or updated for the user workflow.
- [ ] Commands run and results recorded; blocked items named.
