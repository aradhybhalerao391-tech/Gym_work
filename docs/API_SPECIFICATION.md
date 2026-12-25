# ROYAL GYM — API Specification

Status: Phase 1 baseline. FastAPI generates the executable OpenAPI document; this file defines the intended contract. Generated TypeScript types in `packages/shared-types` are the only frontend contract. If implementation and this document disagree, resolve the discrepancy and update both.

Base path: `/api/v1`.

## 1. Conventions

### Transport

- JSON request/response bodies, UTF-8, except webhooks (raw body needed for signature verification) and file uploads (S3 presigned POST).
- All timestamps are ISO 8601 UTC with `Z` (e.g. `2026-12-21T14:30:00Z`).
- Business dates are `YYYY-MM-DD` in `Asia/Kolkata`.
- Money fields are decimal strings (e.g. `"700.00"`), never floats. Currency is always `INR`.
- IDs are UUIDv7 strings.
- Request ID: server returns `X-Request-ID`; clients may send one; it appears in error bodies and logs.

### Authentication

- Cookie sessions. The browser sends `Cookie` automatically.
- Member cookie: `rg_member_session`; Owner cookie: `rg_owner_session`. Both `HttpOnly`, `Secure` in production, `SameSite=Lax`, `Path=/`.
- CSRF cookie (non-HttpOnly): `rg_member_csrf` / `rg_owner_csrf`. Every state-changing request authenticated by cookie must send `X-CSRF-Token` equal to the cookie value and matching the hash stored with the session. `Origin`/`Referer` must be an allowed app origin.
- CSRF is not required for: safe methods (`GET`, `HEAD`, `OPTIONS`), OTP/login requests before a session exists (protected by origin check + rate limit), and signed webhooks.
- Audience separation: a member session never authorizes `/owner/*` or `/auth/owner/*` session-scoped routes, and an owner session never authorizes member routes.

### Authorization column

| Label | Meaning |
| --- | --- |
| Public | No session required. Rate limited. |
| Member | Valid member session. Member can only affect their own records unless stated. |
| Owner | Valid owner session with role `OWNER` or `SUPER_ADMIN`. |
| Owner+Sensitive | Owner session with `reauthenticated_at` within the last 10 minutes. |
| SuperAdmin | Role `SUPER_ADMIN` only. |
| Webhook | Provider signature required; no session. |

### Error envelope

```json
{
  "error": {
    "code": "MEMBERSHIP_INACTIVE",
    "message": "An active membership is required for check-in.",
    "details": {},
    "request_id": "req_01J..."
  }
}
```

- `message` is safe for display. `details` holds field errors or context, never PII of another user.
- Stack traces, SQL, provider payloads, secrets, and internal paths never appear.

### Error codes

| HTTP | Code | When |
| --- | --- | --- |
| 400 | `VALIDATION_ERROR` | Malformed body, bad types, failed schema rules |
| 400 | `PAYMENT_SIGNATURE_INVALID` | Razorpay checkout signature mismatch |
| 400 | `INVALID_CURRENT_PASSWORD` | Member `change-password` supplied a wrong current/temporary password |
| 401 | `UNAUTHENTICATED` | Missing, expired, or revoked session |
| 401 | `INVALID_CREDENTIALS` | Owner password/TOTP wrong (uniform) |
| 401 | `OTP_INVALID` | Wrong OTP |
| 401 | `OTP_EXPIRED` | Expired or already-consumed OTP |
| 401 | `OTP_ATTEMPTS_EXCEEDED` | 5 failed attempts on a challenge |
| 403 | `FORBIDDEN` | Authenticated but not allowed |
| 403 | `CSRF_FAILED` | Missing/mismatched CSRF token or bad origin |
| 403 | `REAUTH_REQUIRED` | Sensitive action needs recent owner re-auth |
| 403 | `MEMBERSHIP_INACTIVE` | Check-in or gated action without active membership |
| 403 | `MEMBERSHIP_SUSPENDED` | Ordering/renewing while suspended |
| 403 | `PASSWORD_CHANGE_REQUIRED` | Member still holds an owner-issued temporary password; only `/auth/member/session`, `/auth/member/change-password` and `/auth/member/logout` are available (OTP verification also refuses to issue a session until resolved) |
| 404 | `NOT_FOUND` | Missing or not visible to the caller |
| 409 | `CONFLICT` | State conflict (generic) |
| 409 | `PROFILE_REQUIRED` | OTP verified for a new phone without a name |
| 409 | `ALREADY_VERIFIED` | Today's attendance is already verified |
| 409 | `SELF_REPORT_ALREADY_ANSWERED` | Different self-report response already recorded |
| 409 | `PHONE_TAKEN` | Owner member create/reset: phone already belongs to a member |
| 409 | `EMAIL_TAKEN` | Owner member create/reset: email already belongs to a member |
| 409 | `USERNAME_TAKEN` | Owner member create/reset: chosen username is already taken |
| 409 | `MEMBER_ANONYMIZED` | Owner action attempted on an anonymized member record |
| 409 | `IDEMPOTENCY_CONFLICT` | Idempotency key reused with a different request |
| 409 | `IDEMPOTENCY_IN_PROGRESS` | Same key still being processed |
| 409 | `INSUFFICIENT_STOCK` | Reservation exceeds available stock |
| 409 | `OVERLAPPING_MEMBERSHIP` | Date period conflicts with existing membership |
| 410 | `QR_TOKEN_EXPIRED` | QR token expired |
| 410 | `QR_TOKEN_REVOKED` | QR token revoked |
| 422 | `PAYMENT_NOT_CAPTURED` | Provider says payment is not captured |
| 422 | `PROVIDER_AMOUNT_MISMATCH` | Provider amount/currency differs from local order |
| 422 | `INVALID_PHONE` | Phone number is not a valid Indian mobile number |
| 422 | `INVALID_EMAIL` | Email address failed validation |
| 422 | `INVALID_USERNAME` | Username is outside `[a-z0-9._-]{3,64}` |
| 422 | `INVALID_NAME` | Name (member/product/plan) failed length validation |
| 422 | `WEAK_PASSWORD` | Member new password failed the policy (12–128 chars, upper, lower, digit, symbol, not containing the username or any name token, different from current) |
| 422 | `SETTING_NOT_ALLOWED` | Owner settings update tried to change a key outside the allowlist |
| 429 | `RATE_LIMITED` | Rate limit or resend cooldown; `Retry-After` header |
| 503 | `PROVIDER_UNAVAILABLE` | Razorpay/SMS/WhatsApp/FCM/storage failed safely |
| 503 | `SERVICE_UNAVAILABLE` | Database/Redis dependency unavailable |
| 500 | `INTERNAL_ERROR` | Unexpected error; logged with request ID |

### Pagination

Query: `limit` (default 25, max 100), `cursor` (opaque, from previous response).

```json
{
  "data": [],
  "page": { "next_cursor": "eyJpZCI6Ii4uLiJ9", "has_more": true }
}
```

Sort order is deterministic (e.g. `created_at DESC, id DESC`). Cursors are signed or opaque to clients and encode only the sort key. Never return unbounded lists.

### Idempotency

Endpoints marked **Idempotent** require an `Idempotency-Key` header (client-generated UUID or 16–80 char string). The server stores `(key, user, endpoint, request_hash, response)` for 24 hours.

- Same key + same request hash → replay the stored response (same status/body).
- Same key + different hash → `409 IDEMPOTENCY_CONFLICT`.
- First request still in progress → `409 IDEMPOTENCY_IN_PROGRESS`.

Required on: payment order creation, payment verification, offline payment recording, refunds, merchandise order creation, emergency alert creation, plan changes, membership extensions.

### Rate limits (initial)

| Scope | Limit |
| --- | --- |
| OTP request per phone | 3 / 15 min, resend cooldown 60 s |
| OTP request per IP | 10 / 15 min |
| OTP verify per challenge | 5 attempts |
| OTP verify per IP | 20 / 15 min |
| Owner login per email+IP | 5 / 15 min, exponential backoff |
| Owner TOTP per challenge | 5 attempts |
| QR check-in per member | 10 / min, 30 / hour |
| QR check-in per IP | 60 / min |
| Self-report response | 10 / day |
| Report creation | 10 / day per member |
| Assistant messages | 30 / hour per member |
| File upload intents | 30 / hour per user |
| Authenticated reads | 300 / min per user |
| Owner mutations | 120 / min per owner |

Limits are enforced in Redis with atomic counters; auth and payment limits fail closed if Redis is unavailable. `429` responses include `Retry-After`.

## 2. Public endpoints

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| GET | `/health/live` | Public | Process liveness `{status:"ok"}` |
| GET | `/health/ready` | Public | Checks DB, Redis, storage with timeouts; `200` or `503` |
| GET | `/public/plans` | Public | Active plans: `[{code,name,description,price_inr,duration_days}]` |
| GET | `/public/quotes/today?lang=EN` | Public | Today's published quote in requested language, with fallback to EN; `204` if none |
| GET | `/public/announcements` | Public | Published, non-expired public announcements |
| GET | `/public/merchandise/products` | Public | Active products with `images`, `variants` (size, price, `available = stock_on_hand - stock_reserved`) and derived 3D preview fields: `model_3d_status` (`AVAILABLE` only when an `APPROVED` `ProductModel` with a URL exists, otherwise `UNAVAILABLE`), `model_url`, `model_note`. For the initial `royal-gym-tee` without an approved owner upload the member app renders its bundled optimized GLB preview; unapproved uploads are never exposed. |
| GET | `/public/merchandise/products/{slug}` | Public | Product detail, images, variants, and owner-managed `model_3d_status: "UNAVAILABLE"` when no model is approved |
| GET | `/public/brand` | Public | Approved public brand asset metadata (logo variants and bundled tee preview availability) |

## 3. Member authentication

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| POST | `/auth/member/otp/request` | Public | `{phone, full_name?}` → `202 {resend_after_seconds}` | Uniform response for known/unknown phones. Creates hashed OTP challenge. `full_name` stored as hint for new accounts. |
| POST | `/auth/member/otp/verify` | Public | `{phone, code}` → `200 {user, session_expires_at}` + cookies | New phone without name hint → `409 PROFILE_REQUIRED` (frontend switches to sign-up and requests a fresh OTP with name). Known phone → creates session. Wrong code increments attempts. |
| POST | `/auth/member/login` | Public | `{identifier, password}` → `200 {user, must_change_password, session_expires_at}` + cookies | `identifier` accepts username, email (case-insensitive) or Indian mobile. Uniform `401 INVALID_CREDENTIALS` for unknown identifier, wrong password, non-Active/member-role accounts. Rate limited per IP (20/15 min) and per identifier (10/15 min). Failed attempts audited without secrets. |
| POST | `/auth/member/change-password` | Member session (including restricted) | `{current_password, new_password}` → `200 {user, must_change_password:false, session_expires_at}` + rotated cookies | Verifies current password (`400 INVALID_CURRENT_PASSWORD`), enforces the strong-password policy (`422 WEAK_PASSWORD`), updates the Argon2id hash, clears `must_change_password`, sets `password_changed_at`, revokes **all** member sessions (including the current one) and issues a fresh session. |
| POST | `/auth/member/logout` | Member session (including restricted) | `{}` → `204` | Revokes current session, clears cookies. |
| GET | `/auth/member/session` | Member session (including restricted) | → `{user, session:{id, expires_at}, memberships_summary, must_change_password}` | Used at app boot. While `must_change_password` is true the UI routes to `/set-password`. |
| GET | `/auth/member/sessions` | Member | → list of own active sessions | For "signed-in devices" UI. |
| DELETE | `/auth/member/sessions/{id}` | Member | → `204` | Revoke one own session. |
| POST | `/auth/member/sessions/revoke-all` | Member | → `204` | Revokes all sessions except current (or all with `{include_current:true}`). |

OTP rules:

- 6 digits, Argon2id hash, 5-minute expiry, 60-second resend, max 5 attempts.
- `phone` normalized to E.164; Indian 10-digit input gets `+91`.
- Development adapter writes the OTP to the local server console only when `APP_ENV=development` and `DEV_OTP_IN_LOGS=true`. The response never contains the code.
- Verification consumes the challenge; replay fails with `OTP_EXPIRED`.
- If the account still has `must_change_password` set (owner-issued temporary password not yet replaced), OTP verification refuses to issue a session and returns `403 PASSWORD_CHANGE_REQUIRED`; the member signs in with username/email + temporary password instead.

Member credential rules (owner-issued):

- Owner-created members are provisioned with a unique username and a server-generated 16-character temporary password (upper, lower, digit, symbol), stored only as an Argon2id hash. `must_change_password=true` and `password_changed_at=null` until the member sets a personal password.
- Login response exposes `must_change_password`; `apiFetch` redirects a member app to `/set-password` on `403 PASSWORD_CHANGE_REQUIRED` and on the login response flag.
- Changing the password revokes every member session and issues a new session cookie, so other devices are signed out immediately.
- Resetting credentials or revoking sessions by the owner requires an OWNER or SUPER_ADMIN session, is audited (`owner.member_credentials_reset`, `owner.member_sessions_revoked`), and never writes plaintext passwords to logs or audit rows.

## 4. Member profile and dashboard

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/me/dashboard` | Member | → `{member, membership, today_attendance, streak, quote, announcements, recent_activity}` | One aggregated call. No fabricated values; missing data is `null` or `[]`. |
| GET | `/me` | Member | → full own profile + preferences + privacy | |
| PATCH | `/me` | Member | `{full_name?, email?, date_of_birth?, gender?, address_line?, city?, emergency_contact_name?, emergency_contact_phone?}` → updated profile | Email unique. |
| PATCH | `/me/photo` | Member | `{file_id}` → updated profile | File must be READY and purpose `MEMBER_PHOTO`. |
| PATCH | `/me/leaderboard` | Member | `{opted_in, display_name?}` → setting | Opt-in requires a display name distinct from phone/email. |
| PATCH | `/me/privacy` | Member | `{progress_sharing: "PRIVATE"|"SUMMARY"|"PHOTOS"}` → setting | Changing to anything else requires explicit action; audited. |
| GET | `/me/activity?limit=&cursor=` | Member | → paginated recent activity | Derived from real attendance/payment/report/order records. |
| GET | `/me/data-requests?cursor=&limit=` | Member | → own access/erasure requests and status | |
| POST | `/me/data-requests` | Member | `{type:"ACCESS"|"ERASURE", details?}` → `202 {id, status:"OPEN"}` | Records a DPDP access/erasure request for owner/ops handling. Does not instantly delete financial records; the response explains the process. |

## 5. Membership and payments (member)

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/me/membership` | Member | → `{current, upcoming, history, renewal_quote}` | `renewal_quote` shows server-computed dates and plan price; `current` may be `null`. |
| POST | `/me/payments/orders` | Member, **Idempotent** | `{plan_code}` → `{payment_id, razorpay_order_id, razorpay_key_id, amount_inr, currency, plan:{code,name,duration_days}, intended_start_on, checkout_name, checkout_description}` | Server loads active plan and price from DB. Blocks when current membership is `SUSPENDED`. Creates local payment `CREATED` and provider order. |
| POST | `/me/payments/verify` | Member, **Idempotent** | `{razorpay_order_id, razorpay_payment_id, razorpay_signature}` → `{payment, membership?}` | Verifies HMAC signature, fetches provider payment, validates order/amount/currency/status, then captures in a transaction. Duplicate verify returns current state. |
| GET | `/me/payments?cursor=&limit=` | Member | → paginated own payments | Includes receipt status. |
| GET | `/me/payments/{id}` | Member | → own payment detail | `404` for other members' payments. |
| GET | `/me/payments/{id}/receipt` | Member | → `200 {status:"READY", url, expires_at}` or `202 {status:"GENERATING"}` | Only for `CAPTURED` payments. Signed private URL, 5-minute TTL. Worker generates the PDF. |

Payment verification rules:

1. `razorpay_order_id` must belong to this member's payment in `CREATED`/`PENDING`.
2. Signature = `HMAC_SHA256(order_id + "|" + payment_id, key_secret)` verified with constant-time compare.
3. Fetch the provider order and payment; require `order.amount == payment.amount == local amount_inr`, `currency == INR`, order `status in (paid, attempted)` and payment `status == captured` (or `authorized` then capture).
4. In one database transaction: lock payment row `FOR UPDATE`; if already `CAPTURED`, return existing result; otherwise set `CAPTURED`, fill provider IDs, snapshots, receipt number; activate membership:
   - current `ACTIVE` covering today → create `SCHEDULED` membership `[ends_on+1, ends_on+duration_days]`;
   - `EXPIRED`/none → create `ACTIVE` membership `[today_ist, today_ist+duration_days-1]`;
   - current `SUSPENDED` → do not create membership; notify owner via outbox; payment remains `CAPTURED`.
   - Membership source `ONLINE_PAYMENT`, `payment_id` set, membership event `ACTIVATED`/`RENEWED`, audit, outbox `payment.captured` and `membership.activated`.
5. Checkout callback success alone never changes state.

Provider failure handling:

- Signature invalid → `400 PAYMENT_SIGNATURE_INVALID`; payment stays `CREATED`/`PENDING`; rate limited.
- Provider says failed → payment `FAILED` with reason; no membership.
- Provider unreachable → `503 PROVIDER_UNAVAILABLE`; payment not captured; webhook/reconciliation will settle later.

## 6. Attendance (member)

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/me/attendance/today` | Member | → `{business_date, attendance, has_self_report_prompt, prompt_responded}` | |
| GET | `/me/attendance?from=&to=` | Member | → own attendance rows for a date range (max 366 days) | |
| POST | `/me/attendance/qr-checkin` | Member | `{token}` or `{short_code}` → `{attendance}` | Hash lookup. Validates expiry, revocation, active membership. Creates or upgrades today's row to `VERIFIED`, `method=QR`, `qr_token_id`, `verified_at`. Duplicate verified → `409 ALREADY_VERIFIED`. |
| POST | `/me/attendance/self-report` | Member | `{prompt_id, response:"YES"|"NO"}` → `{attendance: attendance|null, prompt}` | Only for today's prompt. `YES` creates/upgrades `SELF_REPORTED`; `NO` records negative and creates no attendance. |
| GET | `/me/attendance/streak` | Member | → `{current_verified_streak_days, longest_verified_streak_days, this_month_verified, this_month_self_reported}` | Streak counts `VERIFIED` days only. |
| GET | `/me/leaderboard?period=week|month` | Member | → `{period, opted_in, entries:[{rank,display_name,verified_days}]}` | Opt-in members only. Deterministic tie-break by display name then member id hash. |
| POST | `/me/leaderboard/opt-in` | Member | `{display_name}` → setting | Alias of `PATCH /me/leaderboard {opted_in:true}`. |
| POST | `/me/leaderboard/opt-out` | Member | → `204` | |

Check-in failure mapping:

| Condition | Error |
| --- | --- |
| Unknown token/code | `404 NOT_FOUND` (no detail on why) |
| Expired | `410 QR_TOKEN_EXPIRED` |
| Revoked | `410 QR_TOKEN_REVOKED` |
| No active membership covering today (incl. suspended/expired/scheduled-only) | `403 MEMBERSHIP_INACTIVE` |
| Already `VERIFIED` today | `409 ALREADY_VERIFIED` with existing record in `details` |

Self-report rules:

- Prompts are created by a scheduled job after the cutoff (default 20:00 IST) only if no `VERIFIED` attendance exists and the member has an active membership.
- Prompts are idempotent per member per date (`dedupe_key`).
- Responding `YES` never produces `VERIFIED`. A later valid QR/manual verification upgrades the row and records an audit event.
- `NO` prevents the prompt from recurring that day.

## 7. Problem reports (member)

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/me/reports?status=&cursor=&limit=` | Member | → own reports | |
| POST | `/me/reports` | Member | `{category, subject, description, attachment_file_id?}` → report | Attachment must be READY `REPORT_ATTACHMENT` owned by member. |
| GET | `/me/reports/{id}` | Member | → report + event timeline | Own only. |
| POST | `/me/reports/{id}/close` | Member | `{reason?}` → report | Member may close own `RESOLVED` report. `OPEN`/`IN_REVIEW` close requires owner. |

## 8. Merchandise (member)

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/me/merchandise/orders?cursor=&limit=` | Member | → own orders | |
| POST | `/me/merchandise/orders` | Member, **Idempotent** | `{items:[{variant_id, quantity}], notes?}` → order | Locks variants `FOR UPDATE`; checks `available >= quantity`; increments reserved; creates `RESERVED` order, items, `RESERVATION` movements, `reserved_until`, pickup code; outbox expiry job. |
| GET | `/me/merchandise/orders/{id}` | Member | → order + items | Own only. |
| POST | `/me/merchandise/orders/{id}/cancel` | Member | → order (`CANCELLED`) | Only while `RESERVED`. Releases reserved stock with `RELEASE` movements. |
| POST | `/me/merchandise/orders/{id}/confirm-pickup` | Member | → order | Optional: expresses intent to pick up; does not mark fulfilled or paid. |

Order status transitions: `RESERVED → CONFIRMED → READY_FOR_PICKUP → FULFILLED`, or `* → CANCELLED` (member while `RESERVED`; owner with reason before fulfillment), `RESERVED → EXPIRED` (job after `reserved_until`). Payment is recorded at pickup by the owner as an `OFFLINE` payment; the order reads `payment_status=UNPAID` until then.

## 9. Progress (member)

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/me/progress?from=&to=` | Member | → entries + summary deltas | |
| POST | `/me/progress` | Member | `{recorded_on, weight_kg?, height_cm?, body_fat_pct?, chest_cm?, waist_cm?, hips_cm?, arms_cm?, thighs_cm?, notes?}` → entry | Unique per date; duplicate returns `409`. |
| PATCH | `/me/progress/{id}` | Member | partial fields → entry | Own only. |
| DELETE | `/me/progress/{id}` | Member | → `204` | Soft delete. |
| GET | `/me/progress/photos` | Member | → photos with short-lived URLs | URLs signed 5 min. |
| POST | `/me/progress/photos` | Member | `{file_id, taken_on, pose, notes?}` → photo | Private `PROGRESS_PHOTO` file owned by member. |
| DELETE | `/me/progress/photos/{id}` | Member | → `204` | Soft delete + queue object deletion. |
| GET | `/me/progress/photos/{id}/url` | Member | → `{url, expires_at}` | Short-lived signed URL. |

## 10. Workouts (member)

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/me/workouts/splits` | Member | → own splits with days, exercises | |
| POST | `/me/workouts/splits` | Member | `{name, days:[{weekday, focus, is_rest, exercises:[{exercise_id, sets, reps, rest_seconds}]}]}` → split | Validates exercise ids, 1–7 days. |
| POST | `/me/workouts/splits/generate` | Member | `{available_days:[0..6], days_per_week, avoid_consecutive_muscles?:bool}` → `{split, rules_applied:[...], disclaimer}` | Rule-based planning aid. Saves as active split. Clearly labeled not medically validated. |
| PATCH | `/me/workouts/splits/{id}` | Member | partial → split | Own only. |
| DELETE | `/me/workouts/splits/{id}` | Member | → `204` | |
| GET | `/me/workouts/sessions?from=&to=` | Member | → scheduled/completed/missed sessions | Generated 14 days ahead from active split. |
| POST | `/me/workouts/sessions/{id}/complete` | Member | `{notes?}` → session | Marks `COMPLETED`. |
| POST | `/me/workouts/sessions/{id}/miss` | Member | `{reschedule_to?}` → session | Marks `MISSED` or `RESCHEDULED`; never deletes history. |

## 11. Notifications, quotes, assistant (member)

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/me/notifications?unread_only=&cursor=&limit=` | Member | → own notifications | |
| POST | `/me/notifications/{id}/read` | Member | → `204` | Own only. |
| POST | `/me/notifications/read-all` | Member | → `204` | |
| GET | `/me/notification-preferences` | Member | → preferences + WhatsApp consent state | |
| PATCH | `/me/notification-preferences` | Member | `{push_enabled?, whatsapp_enabled?, sms_enabled?, email_enabled?, quiet_hours_start?, quiet_hours_end?, language?}` → preferences | Enabling WhatsApp records consent if a phone exists. |
| POST | `/me/devices` | Member | `{fcm_token, platform:"WEB"}` → `204` | Upserts an FCM web token for push delivery (`notification_devices`). Token stored encrypted. |
| DELETE | `/me/devices/{token_hash}` | Member | → `204` | Unregister. |
| GET | `/me/assistant/conversations?cursor=&limit=` | Member | → own conversations | |
| POST | `/me/assistant/conversations` | Member | → conversation | |
| GET | `/me/assistant/conversations/{id}` | Member | → conversation + messages | Own only. |
| POST | `/me/assistant/conversations/{id}/messages` | Member | `{content}` → `{user_message, assistant_message}` | Rate limited. Intent + retrieval over published knowledge. Response carries `automated: true` and `citations`. Never invents policies; unknown → escalation guidance to owner. |

A `notification_devices` table is required for FCM tokens and is defined in `DATABASE_SCHEMA.md`. Push tokens are stored encrypted, never logged, and never exposed to owners.

## 12. Owner authentication

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| POST | `/auth/owner/login` | Public | `{email, password}` → `202 {mfa_required:true, challenge_token, expires_at}` | Verifies Argon2id password. No session yet. Uniform errors. Rate limited. |
| POST | `/auth/owner/login/totp` | Public (challenge) | `{challenge_token, code}` → `{user, session_expires_at}` + owner cookies | Verifies TOTP (RFC 6238, 30 s step, ±1 window, replay prevention). Creates separate owner session. |
| POST | `/auth/owner/logout` | Owner | → `204` | |
| GET | `/auth/owner/session` | Owner | → `{user, session, reauthenticated_at, permissions}` | |
| POST | `/auth/owner/reauth` | Owner | `{password, totp_code}` → `{reauthenticated_until}` | Required before sensitive actions. |
| GET | `/auth/owner/sessions` | Owner | → own active sessions | |
| DELETE | `/auth/owner/sessions/{id}` | Owner | → `204` | |

Owner session: 8 hours default, 30 minutes idle timeout for the console? Keep 8-hour absolute, 2-hour idle refresh; document exact values in implementation. TOTP secret stored encrypted (Fernet key from environment) and never returned. Owner accounts are created by bootstrapping or a super admin.

## 13. Owner dashboard and members

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/owner/dashboard/summary` | Owner | → `{members:{total,active,expired,expiring_7d}, attendance:{today_verified,today_self_reported,current_occupancy_estimate}, revenue:{month_captured_inr,month_refunds_inr}, payments:{pending,failed,unreconciled}, reports:{open,new_today}, merch:{pending_orders}, recent_activity, generated_at}` | IST month/day boundaries. Occupancy is labeled an estimate: verified check-ins in the last 90 minutes. |
| GET | `/owner/members?query=&membership_status=&plan_code=&joined_from=&joined_to=&cursor=&limit=` | Owner | → paginated member summaries | `query` matches name/phone/email (normalized); server-side pagination. |
| GET | `/owner/members/{id}` | Owner | → member detail: profile, current/upcoming membership, attendance summary, payment summary, reports count, progress-sharing state, and `account: {username, must_change_password, has_password, password_changed_at, active_sessions}` | Does not include progress photos or password hashes. |
| POST | `/owner/members` | Owner | `{full_name, phone, email?, username?}` → `201 {member, credentials:{username, temporary_password}}` | Creates an ACTIVE member with `must_change_password=true`; `temporary_password` is shown once and never retrievable. `username` is optional: when omitted it is derived from the email handle (before `@`, sanitized to `[a-z0-9._-]`) with a numeric suffix on collision, or from a name slug when no email is given. Usernames must be `[a-z0-9._-]{3,64}`. Conflict/validation codes: `PHONE_TAKEN`, `EMAIL_TAKEN`, `USERNAME_TAKEN`, `INVALID_PHONE`, `INVALID_EMAIL`, `INVALID_USERNAME`. Audited as `owner.member_created`. |
| POST | `/owner/members/{id}/reset-credentials` | Owner | `{username?}` → `{credentials:{username, temporary_password}, must_change_password:true}` | Issues a new one-time temporary password (shown once), optionally changes the username, sets `must_change_password=true`, clears `password_changed_at`, and revokes every active member session. Audited as `owner.member_credentials_reset`. |
| POST | `/owner/members/{id}/revoke-sessions` | Owner | → `{revoked: <count>}` | Revokes every active session for the member without changing the password. Audited as `owner.member_sessions_revoked`. |
| PATCH | `/owner/members/{id}` | Owner | `{status?, notes?}` → member | Sensitive status changes audited. Trainer assignment is a later feature and is not exposed here. |
| GET | `/owner/members/{id}/attendance?from=&to=` | Owner | → attendance rows with status/method | |
| GET | `/owner/members/{id}/memberships` | Owner | → membership history + events | |
| GET | `/owner/members/{id}/payments` | Owner | → payment history | |
| GET | `/owner/members/{id}/reports` | Owner | → member's reports | |
| GET | `/owner/members/{id}/progress` | Owner | → progress entries **only if** `progress_sharing in (SUMMARY, PHOTOS)` | Photo URLs only when `PHOTOS`. Every access audited. |
| GET | `/owner/members/{id}/progress/photos/{photo_id}/url` | Owner+Sensitive | → signed URL | Requires active `PHOTOS` grant; audited. |
| POST | `/owner/members/{id}/membership/extend` | Owner, **Idempotent** | `{days, reason, effective_from?}` → membership | Extends current active/scheduled end date. Cannot create overlap. Audited. |
| POST | `/owner/members/{id}/membership/suspend` | Owner | `{reason}` → membership | `ACTIVE → SUSPENDED`; access blocked; audit. |
| POST | `/owner/members/{id}/membership/resume` | Owner | `{reason}` → membership | `SUSPENDED → ACTIVE`; audit. |
| POST | `/owner/members/{id}/membership/cancel` | Owner+Sensitive | `{reason}` → membership | Status `CANCELLED`; audit. |
| POST | `/owner/members/{id}/membership/activate-from-payment` | Owner | `{payment_id, reason}` → membership | Resolves the suspended-at-capture case. Verifies payment is `CAPTURED`, purpose `MEMBERSHIP`, not yet linked. |
| POST | `/owner/members/{id}/payments/offline` | Owner, **Idempotent** | `{plan_code, method:"CASH"|"OTHER", reference?, paid_on, notes?, amount_inr?}` → `{payment, membership}` | Amount defaults to current plan price. A different amount requires `notes` and is audited. Creates `OFFLINE` `CAPTURED` payment + membership in one transaction. |
| POST | `/owner/members/{id}/notifications` | Owner | `{title, body}` → `202` | Sends an operational in-app notification to that member. Audited. |

## 14. Owner plans and payments

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/owner/plans` | Owner | → all plans incl. inactive | |
| POST | `/owner/plans` | Owner, **Idempotent** | `{code, name, price_inr, duration_days, description?, is_active?}` → plan | New codes only; initial codes are seeded. Audited. |
| PATCH | `/owner/plans/{id}` | Owner, **Idempotent** | `{name?, price_inr?, duration_days?, description?, is_active?}` → plan | Audited with before/after. Existing memberships/payments keep snapshots. |
| GET | `/owner/payments?status=&method=&from=&to=&query=&cursor=&limit=` | Owner | → paginated payments | |
| GET | `/owner/payments/{id}` | Owner | → payment + member + membership + refunds + webhook events summary | |
| POST | `/owner/payments/{id}/refund` | Owner+Sensitive, **Idempotent** | `{amount_inr, reason}` → refund | Only `CAPTURED`/`PARTIALLY_REFUNDED`; total refunds ≤ captured; calls Razorpay Refund API via worker/outbox or synchronously with recorded intent. Offline refunds are recorded explicitly, not sent to a gateway. Audit. |
| POST | `/owner/payments/{id}/reconcile` | Owner | → `{payment, provider_state, mismatch?}` | Fetches provider state; applies only safe corrections; mismatches stay visible. |
| GET | `/owner/reconciliation?cursor=&limit=` | Owner | → recent runs + open mismatches | |

## 15. Owner attendance

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/owner/attendance/today?status=&cursor=&limit=` | Owner | → today's rows, counts by status/method | Near-real-time by polling (10–15 s). |
| GET | `/owner/attendance?from=&to=&status=&method=&cursor=&limit=` | Owner | → paginated history | Max range 366 days. |
| GET | `/owner/attendance/export.csv?from=&to=` | Owner | → `202 {export_id}` or streamed CSV | Uses private `EXPORT` file; download via signed URL. |
| POST | `/owner/qr-tokens` | Owner | → `{id, token, short_code, qr_payload, expires_at, ttl_seconds}` | Revokes previous active tokens. Raw token/short code returned once; only hashes stored. `qr_payload` is a URL the owner UI renders as a QR (e.g. `royalgym://checkin?t=...` plus text code). |
| POST | `/owner/qr-tokens/{id}/revoke` | Owner | → `204` | Audit. |
| POST | `/owner/attendance` | Owner | `{member_user_id, business_date, note}` → attendance | Manual `VERIFIED`, `method=MANUAL`. Upgrades a self-report; conflicts with existing verified. Audited. |
| POST | `/owner/attendance/{id}/verify` | Owner | `{note}` → attendance | Explicit verification of `PENDING`/`SELF_REPORTED`. Audited. |
| POST | `/owner/attendance/{id}/reject` | Owner | `{reason}` → attendance | Sets `REJECTED`. Audited. |
| GET | `/owner/attendance/disputes?status=` | Owner | → disputes | |
| POST | `/owner/attendance/disputes/{id}/resolve` | Owner | `{resolution:"RESOLVED"|"REJECTED", notes}` → dispute | Audited. |

## 16. Owner reports

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/owner/reports?status=&category=&cursor=&limit=` | Owner | → paginated reports | |
| GET | `/owner/reports/{id}` | Owner | → report + events + signed attachment URL (short-lived, audited) | |
| PATCH | `/owner/reports/{id}` | Owner | `{status?, priority?, assigned_to?, response?}` → report | Status transitions recorded as events. `RESOLVED` requires a response; triggers outbox notification to member. Audited. |
| GET | `/owner/reports/stats?from=&to=` | Owner | → `{by_status, by_category, avg_resolution_hours}` | Computed from real data; empty-safe. |

## 17. Owner merchandise

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/owner/merchandise/products` | Owner | → products with variants, stock, images, model status | |
| POST | `/owner/merchandise/products` | Owner | `{slug, name, description}` → product | Audited. |
| PATCH | `/owner/merchandise/products/{id}` | Owner | `{name?, description?, is_active?}` → product | Audited. |
| POST | `/owner/merchandise/products/{id}/variants` | Owner | `{size, sku, price_inr, stock_on_hand}` → variant | Initial movement `RESTOCK` recorded if stock > 0. |
| PATCH | `/owner/merchandise/variants/{id}` | Owner | `{price_inr?, is_active?}` → variant | Audited. |
| POST | `/owner/merchandise/variants/{id}/stock` | Owner | `{delta, reason:"RESTOCK"|"ADJUSTMENT", note}` → variant + movement | Delta cannot make stock negative or below reserved. Audited. |
| POST | `/owner/merchandise/products/{id}/images` | Owner | `{file_id, alt_text, sort_order?, is_primary?}` → image | File READY `PRODUCT_IMAGE` in public bucket. |
| POST | `/owner/merchandise/products/{id}/model` | Owner | `{file_id}` → model | Stores `UPLOADED`; owner-uploaded replacements enable the 3D viewer only after explicit approval. The member app also bundles the initial ROYAL GYM Tee preview. |
| GET | `/owner/merchandise/orders?status=&cursor=&limit=` | Owner | → paginated orders with member summary | |
| GET | `/owner/merchandise/orders/{id}` | Owner | → order + items + payment | |
| PATCH | `/owner/merchandise/orders/{id}` | Owner | `{status, reason?}` → order | Allowed transitions only. `FULFILLED` requires `payment_status=PAID`; fulfillment moves stock `SALE` and decrements reserved/on-hand. Audited. |
| POST | `/owner/merchandise/orders/{id}/record-payment` | Owner, **Idempotent** | `{method:"CASH"|"OTHER", reference?, notes?}` → `{order, payment}` | Creates `OFFLINE` `CAPTURED` payment, sets order `PAID`, audited. No gateway claim. |
| GET | `/owner/merchandise/stock-movements?variant_id=&cursor=&limit=` | Owner | → movements | |

## 18. Owner quotes, announcements, knowledge

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/owner/quotes?status=&cursor=&limit=` | Owner | → quotes | |
| POST | `/owner/quotes` | Owner | `{text_en, text_hi?, text_mr?, text_hinglish?, author?, source?, license?, image_file_id?, scheduled_for?}` → quote | Requires `source`/`license` when `author` is not the gym. Audited. |
| PATCH | `/owner/quotes/{id}` | Owner | partial → quote | Audited. |
| POST | `/owner/quotes/{id}/publish` | Owner | → quote | Publishing may be immediate or scheduled. |
| DELETE | `/owner/quotes/{id}` | Owner | → `204` (soft: `is_active=false`) | Audited. |
| GET | `/owner/announcements` | Owner | → announcements | |
| POST | `/owner/announcements` | Owner | `{title, body, audience, published_at?, expires_at?}` → announcement | Audited. |
| PATCH | `/owner/announcements/{id}` | Owner | partial → announcement | Audited. |
| DELETE | `/owner/announcements/{id}` | Owner | → `204` | Audited. |
| GET | `/owner/knowledge?cursor=&limit=` | Owner | → knowledge articles | |
| POST | `/owner/knowledge` | Owner | `{slug, title, category, language, body_markdown, is_published}` → article | Assistant source of truth. No fabricated policies. Audited. |
| PATCH | `/owner/knowledge/{id}` | Owner | partial → article | Audited. |

## 19. Owner analytics

All analytics endpoints accept `range=7d|30d|90d|month|custom` and optional `from`/`to` (IST dates). Every response includes `empty: true` and zeroed/null values when there is no underlying data; charts must show an explicit empty state.

| Method | Path | Auth | Response |
| --- | --- | --- | --- |
| GET | `/owner/analytics/attendance` | Owner | Verified vs self-reported counts and rates by day/hour; peak hours; method split |
| GET | `/owner/analytics/revenue` | Owner | Captured revenue by IST day/month, plan mix, refunds, offline vs online, renewal vs new |
| GET | `/owner/analytics/members` | Owner | New joins, active/expired, renewals, churn/retention cohorts (only real data) |
| GET | `/owner/analytics/reports` | Owner | Counts, categories, average resolution time, open backlog |
| GET | `/owner/analytics/merchandise` | Owner | Orders, fulfilled, cancelled, units by size, revenue recorded |
| GET | `/owner/analytics/overview` | Owner | Compact KPI bundle for charts (same data as dashboard, range-bound) |

## 20. Owner crowd forecasting and ML

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/owner/forecast?date=YYYY-MM-DD` | Owner | → forecast response | `date` defaults to today IST, max +14 days. |
| GET | `/owner/forecast/actuals?from=&to=` | Owner | → hourly verified attendance aggregates | For actual-vs-predicted charts. |
| POST | `/owner/forecast/train` | Owner, **Idempotent** | `{}` → `202 {job_id}` | Queues training. Refused with `409 INSUFFICIENT_DATA`? No: training returns a model only when thresholds met; job reports `INSUFFICIENT_DATA` honestly. |
| GET | `/owner/forecast/models?cursor=&limit=` | Owner | → model versions, metrics, active flag, training window, sample count | |

Forecast response:

```json
{
  "state": "OK",
  "date": "2026-12-22",
  "timezone": "Asia/Kolkata",
  "model": {
    "version": "baseline-2026-12-21",
    "algorithm": "BASELINE_HOUR_AVERAGE",
    "trained_at": "2026-12-21T02:00:00Z",
    "training_start": "2026-10-01",
    "training_end": "2026-12-20",
    "sample_count": 1840,
    "mae": 3.42,
    "rmse": 5.17
  },
  "hours": [
    { "hour": 6, "predicted": 12.4, "lower_bound": 8.0, "upper_bound": 17.0 },
    { "hour": 7, "predicted": 21.8, "lower_bound": 15.0, "upper_bound": 28.0 }
  ],
  "disclaimer": "Estimate from historical verified attendance. Not a guarantee of occupancy or safety."
}
```

When history is below thresholds (default `< 8` weeks or `< 500` verified records):

```json
{
  "state": "INSUFFICIENT_DATA",
  "date": "2026-12-22",
  "requirements": { "min_weeks": 8, "min_records": 500 },
  "available": { "weeks": 3, "records": 212 },
  "message": "Not enough verified attendance history to produce a forecast."
}
```

Rules: train on verified attendance only; time-based split; report MAE/RMSE; baseline before tree models; no protected attributes; no individual predictions.

## 21. Owner emergency alerts

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| POST | `/owner/alerts` | Owner (+Sensitive for `CRITICAL`), **Idempotent** | `{severity, title, message, audience, channels:["PUSH","WHATSAPP"]}` → alert | Creates alert + one delivery row per recipient/channel + outbox event in one transaction. Explicit confirmation is handled by the UI and re-auth for `CRITICAL`. Never sends synchronously in the request. |
| GET | `/owner/alerts?cursor=&limit=` | Owner | → alerts with delivery counts | |
| GET | `/owner/alerts/{id}` | Owner | → alert + delivery summary + failed recipients (redacted) | |
| POST | `/owner/alerts/{id}/retry-failed` | Owner, **Idempotent** | → `{requeued}` | Requeues only `FAILED` deliveries. |
| POST | `/owner/alerts/{id}/cancel` | Owner+Sensitive | `{reason}` → alert | Stops pending deliveries; already-sent cannot be recalled. Audited. |

Channel rules:

- WhatsApp requires member opt-in (`whatsapp_consents.opted_out_at IS NULL` and `whatsapp_enabled`), and an approved template; alerts contain a concise message plus a link to the authenticated status page on the member app. Do not send full member data through WhatsApp.
- Push requires a registered device token and `push_enabled`.
- Delivery rows are unique per `(alert_id, user_id, channel)`; retries are idempotent; emergency alerts bypass quiet hours only for `CRITICAL`.

## 22. Owner audit, settings, users, files

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| GET | `/owner/audit-logs?actor_id=&action=&entity_type=&entity_id=&from=&to=&cursor=&limit=` | Owner | → paginated audit entries | `SUPER_ADMIN` sees all; `OWNER` sees operational entries excluding security-config events. |
| GET | `/owner/settings` | Owner | → system settings + app config (no secrets) | |
| PATCH | `/owner/settings` | Owner | `{key, value}` list → settings | Allowlisted keys only. Security-affecting keys audited. |
| GET | `/owner/users` | SuperAdmin | → owner accounts | |
| POST | `/owner/users` | SuperAdmin, **Idempotent** | `{full_name, email, role, password, phone?}` → owner account | Password policy enforced; TOTP enrollment required at first login. Audited. |
| PATCH | `/owner/users/{id}` | SuperAdmin | `{full_name?, role?, status?}` → account | Cannot demote/deactivate self. Audited. |
| POST | `/owner/users/{id}/reset-password` | SuperAdmin | `{new_password}` → `204` | Forces session revocation. Audited. |
| GET | `/owner/data-requests?status=&cursor=&limit=` | Owner | → data access/erasure requests | |
| PATCH | `/owner/data-requests/{id}` | Owner+Sensitive | `{status:"IN_PROGRESS"|"COMPLETED"|"REJECTED", resolution_notes}` → request | Completing erasure runs the documented anonymization workflow; audited. Financial records are retained with PII minimized. |

Files:

| Method | Path | Auth | Request → Response | Notes |
| --- | --- | --- | --- | --- |
| POST | `/files/upload-intents` | Member/Owner | `{purpose, filename, content_type, size_bytes}` → `{file_id, upload:{url, fields, method:"POST"}, expires_at}` | Validates allowed purpose for role, MIME allowlist, size limits before issuing presigned POST to the private or public bucket. |
| POST | `/files/{id}/complete` | Owner of `file_objects` | → `{file}` | Verifies object exists, size and content type; images are validated/re-encoded by a worker before status `READY`. |
| GET | `/files/{id}/url` | Member/Owner per purpose | → `{url, expires_at}` | Member: own files. Owner: product/quote public files; private files only through purpose-specific endpoints (`reports`, `progress`, `receipts`). |
| DELETE | `/files/{id}` | Member owner of file | → `204` | Only `PENDING` or unreferenced files. |

File limits:

| Purpose | Allowed types | Max size | Bucket |
| --- | --- | --- | --- |
| `MEMBER_PHOTO` | JPEG, PNG, WebP | 5 MB | private |
| `PROGRESS_PHOTO` | JPEG, PNG, WebP | 15 MB | private |
| `REPORT_ATTACHMENT` | JPEG, PNG, WebP, PDF | 10 MB | private |
| `PRODUCT_IMAGE` | JPEG, PNG, WebP | 8 MB | public |
| `PRODUCT_MODEL` | GLB | 25 MB | public |
| `QUOTE_IMAGE` | JPEG, PNG, WebP | 5 MB | public |
| `RECEIPT` | PDF (system generated) | 2 MB | private |
| `EXPORT` | CSV (system generated) | 25 MB | private |

## 23. Webhooks

### Razorpay

`POST /api/v1/webhooks/razorpay`

- Read raw body; verify `X-Razorpay-Signature` = HMAC-SHA256(raw_body, `RAZORPAY_WEBHOOK_SECRET`) with constant-time compare.
- Invalid/missing signature → `401`, no state change, security log.
- Parse `event` + `payload`; derive `provider_event_id` from the provider event id (or a deterministic hash of the raw body if absent).
- Insert `payment_webhook_events` with unique `provider_event_id`. Conflict → already received: return `200` immediately without reprocessing.
- Events handled: `payment.captured`, `payment.failed`, `payment.authorized`, `order.paid`, `refund.created`, `refund.processed`, `refund.failed`.
- Processing is idempotent:
  - `payment.captured`/`order.paid`: locate payment by `provider_order_id`; verify amount/currency/order; if `CREATED`/`PENDING`, attempt capture + activation with the same service as `/me/payments/verify`; if already `CAPTURED`, no-op.
  - `payment.failed`: mark `FAILED` only if not already `CAPTURED`/`REFUNDED`; never downgrade a captured payment.
  - refund events: update `refunds` and payment status.
- Return `200` for handled, duplicate, or ignored-but-valid events; `5xx` only for transient failures so the provider retries. Never return provider secrets or internal errors.
- Webhook handlers are bounded (no long provider loops); longer work goes to the outbox/worker.

### WhatsApp Business Platform

- `GET /api/v1/webhooks/whatsapp` — verification handshake (`hub.mode`, `hub.verify_token`, `hub.challenge`), returns challenge only when token matches.
- `POST /api/v1/webhooks/whatsapp` — verifies `X-Hub-Signature-256` HMAC over raw body with the app secret; records status updates for message deliveries; always `200` quickly; invalid signature → `401`.

## 24. OpenAPI and type generation

- FastAPI app publishes `/api/v1/openapi.json` (non-production or auth-restricted in production).
- CI runs `python scripts/export_openapi.py` and `npm.cmd run generate:types`; the generated types are diffed. Drift fails CI.
- Frontend must not hand-maintain duplicate request/response interfaces; use generated types plus Zod form validation in `packages/validation`.
- Breaking changes require a new base version. Additive optional fields are allowed within v1.

## 25. Contract acceptance matrix

| Requirement | Endpoints | Must prove |
| --- | --- | --- |
| AUTH-01 | `/auth/member/*` | OTP expiry, attempts, resend cooldown, uniform request response, session revocation, audience isolation |
| PAY-01 | `/me/payments/orders`, `/verify`, `/webhooks/razorpay` | Server price, signature check, amount check, failed payment no activation, duplicate webhook idempotent, suspended member not auto-activated |
| ATT-01/02 | `/owner/qr-tokens`, `/me/attendance/qr-checkin`, `/me/attendance/self-report` | Expired/revoked QR rejected, duplicate verified rejected, self-report never verified, prompt idempotent |
| MEM-01 | `/me/membership`, `/owner/members/{id}/membership/*` | Renewal scheduling, expiry, suspension, extension audit, no overlap |
| REP-01/02 | `/me/reports`, `/owner/reports` | Own-only visibility, attachment auth, status transitions, resolution notification |
| MERCH-01/02 | `/me/merchandise/orders`, `/owner/merchandise/*` | Stock reservation atomicity, no oversell, offline payment separate, fulfillment requires paid |
| PROG-01 | `/me/progress*`, `/owner/members/{id}/progress*` | Private by default, grant required for owner, short-lived URLs, access audited |
| QUOTE-01 | `/public/quotes/today`, `/owner/quotes` | Language fallback, schedule, no unlicensed content flag |
| AI-01 | `/me/assistant/*` | Automated disclosure, citations, no fabricated policy, own conversations only |
| ML-01 | `/owner/forecast*` | `INSUFFICIENT_DATA`, time-based split, metrics reported |
| EMERG-01 | `/owner/alerts*` | Queued not synchronous, idempotent retries, delivery records, consent respected |
| ANALYTICS-01 | `/owner/analytics/*`, `/owner/dashboard/summary` | Server-side aggregation, IST boundaries, empty states |
