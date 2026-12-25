# ROYAL GYM — Security Model

Status: Phase 1 baseline. This document is the security contract for the backend and both frontends. Every control marked **Required** must exist in code and be covered by a test before the related feature is declared complete.

## 1. Principles

1. **Server authority.** The backend authorizes every object access. Hiding a button, route guard, or disabled control is UX, never security.
2. **Least privilege.** A member sees only their own data. A trainer sees only assigned members. An owner sees operational data but not secrets or other owners' credentials. Super-admin actions are separate and audited.
3. **Deny by default.** Unknown routes are unauthorized; unknown fields are rejected; unknown file types are rejected; unverified provider events are rejected.
4. **Fail closed on security boundaries.** Rate limits, signature checks, CSRF, and session checks fail closed if their dependency is unavailable. Non-critical caches may fail open.
5. **No secrets in the browser, logs, repository, or error messages.** Not even "temporarily".
6. **Every sensitive action is attributable.** Who, what, when, from where, why, and before/after state go to the audit log.
7. **Privacy by default.** Progress photos, report attachments, receipts, and exports are private. Sharing is explicit and revocable.

## 2. Assets

| Asset | Sensitivity | Where it lives |
| --- | --- | --- |
| Member PII (name, phone, email, DOB, emergency contact) | High | PostgreSQL |
| Progress photos, measurements | High | Private object storage + PostgreSQL metadata |
| Report attachments | High | Private object storage |
| Payment records and provider IDs | High | PostgreSQL |
| Session tokens | Critical (bearer) | Browser cookie + hashed in PostgreSQL |
| OTP codes | High (short-lived) | Hash in PostgreSQL; raw only in SMS/dev console |
| Owner credentials, TOTP secrets | Critical | Argon2id hash / encrypted TOTP secret in PostgreSQL |
| Provider API keys, webhook secrets, encryption keys | Critical | Environment / secret manager only |
| Audit log | High (integrity) | PostgreSQL, append-only |
| FCM device tokens | Medium | Encrypted in PostgreSQL |
| Public catalog, quotes, brand assets | Low | PostgreSQL + public bucket |

## 3. Actors and trust boundaries

| Actor | Trust |
| --- | --- |
| Anonymous internet user | Untrusted. Can read public catalog/quotes, request OTP, hit webhooks (must be signed). |
| Member | Authenticated, untrusted input. Own data only. |
| Trainer (future) | Authenticated, untrusted input. Explicitly assigned members only; no payments, analytics, alerts, or owner routes. |
| Owner | Authenticated + TOTP, trusted operationally but still constrained and audited. |
| Super admin | Owner capabilities plus owner-account and security settings. |
| Payment provider (Razorpay) | External. Verified by signature and server-to-server fetch. |
| SMS / WhatsApp / FCM | External. Outbound only; inbound webhooks verified. |
| Object storage | External. Private buckets never public; presigned URLs short-lived. |
| Browser / frontend | Untrusted. May be modified by the user. Never makes business decisions. |

Boundaries:

```text
Internet ──HTTPS──> Caddy ──> Next.js apps ──/api──> FastAPI ──> PostgreSQL
                                                      │  │  └──> Redis
                                                      │  ├──> private S3
                                                      │  └──> providers (outbound)
Providers ──signed webhooks──> Caddy ──> FastAPI
```

## 4. Threat model and controls

### 4.1 Authentication

| Threat | Control |
| --- | --- |
| OTP brute force | 6 digits, Argon2id hash, 5 attempts per challenge, 5-minute expiry, per-phone and per-IP rate limits, lock challenge on exceeding attempts. |
| OTP replay | Single-use challenge consumed in the same transaction as session creation. |
| OTP interception/log leak | Never returned in API responses; never logged in production; dev logging gated by `APP_ENV=development` and `DEV_OTP_IN_LOGS=true`. |
| Phone enumeration | Uniform `202 {resend_after_seconds}` for known and unknown numbers; no "user exists" error on request. |
| SMS pumping/fraud | Per-phone and per-IP limits, resend cooldown, daily caps, provider spend alerts (operations). |
| Session hijack | 32 random bytes, SHA-256 stored, `HttpOnly; Secure; SameSite=Lax`, rotation on login, idle + absolute expiry, revocation list. |
| Session fixation | New session ID/token generated on every login; never accept a client-supplied session id. |
| CSRF | Double-submit CSRF cookie + `X-CSRF-Token` header compared to hash stored in session, plus `Origin`/`Referer` allowlist on all unsafe methods. |
| Owner credential stuffing | Argon2id, per-email+IP rate limits and backoff, mandatory TOTP, generic errors, audit + alert on repeated failures. |
| TOTP replay | Verify `±1` step, store last accepted step per user, reject reuse of the same/earlier step. |
| MFA bypass | No owner session exists until both password and TOTP succeed. Password success returns only a short-lived (5 min) single-use challenge token stored hashed. |
| Privilege escalation | Role checks on server; owners cannot change their own role or create super admins unless super admin; audience separation between member and owner sessions. |
| Member password brute force / credential stuffing | `POST /auth/member/login` is rate limited per IP (20 per 15 minutes) and per identifier kind+value (10 per 15 minutes); Argon2id verification; uniform `401 INVALID_CREDENTIALS` for unknown identifier, wrong password or unavailable account; failed attempts audited (`auth.member_login_failed`) without the secret. |
| Temporary password exposure | Server generates a 16-character password (upper, lower, digit, symbol), stores only the Argon2id hash, returns plaintext once to the creating/resetting owner, and never writes it to logs or audit rows. `must_change_password=true` gates the account. |
| Member forced-password gate bypass | While `must_change_password` is true every member route except `/auth/member/session`, `/auth/member/change-password` and `/auth/member/logout` returns `403 PASSWORD_CHANGE_REQUIRED` (`require_member`). OTP verification consumes the challenge and refuses to issue a session (`403 PASSWORD_CHANGE_REQUIRED`). Membership/payment/attendance eligibility still recomputes from server state, never from session flags. |
| Stolen temporary password used by someone else | Single sign-in works, but the holder must set a new password (invalidating the temporary one and all sessions) before any member data is readable; owner sees `must_change_password` state and can reset credentials or revoke sessions at any time. |
| Old session survives password reset/change | `POST /auth/member/change-password`, `POST /owner/members/{id}/reset-credentials` and `POST /owner/members/{id}/revoke-sessions` revoke every active member session server-side; password change immediately issues one fresh session with a rotated token and CSRF secret. |
| Weak member password | `validate_new_member_password`: 12–128 characters, upper, lower, digit, symbol, not equal to current password, not containing the username local part or any name token (case-insensitive); violations return `422 WEAK_PASSWORD`. |
| Identifier enumeration via login | Same generic error for every failure; timing may differ on unknown identifiers (accepted low-risk residual; Argon2id cost bounds practical probing and IP/identifier rate limits apply). |

### 4.2 Authorization

| Threat | Control |
| --- | --- |
| IDOR on member resources | Every query filters by `member_user_id = current_user.id`; detail endpoints return `404` (not `403`) for resources the caller cannot see, where that avoids existence leaks. |
| Member reaching owner API | Separate route prefix, separate cookie, audience check, role check; tests assert `403`. |
| Owner reading progress without permission | `progress_sharing` must be `SUMMARY` or `PHOTOS`; every owner access writes an audit row; photo URLs require `PHOTOS` + recent re-auth. |
| Trainer overreach (future) | Explicit `trainer_assignments` join; every query constrained to assigned member ids; trainer role cannot pass owner dependencies. |
| Mass assignment | Pydantic request schemas whitelist fields; never bind ORM models directly. Role, status, price, membership dates, and provider IDs are never client-writable. |
| Forced browsing to files | File access always goes through authorization for the file purpose and relationship; private bucket has no public policy. |

### 4.3 Input and output

| Threat | Control |
| --- | --- |
| SQL injection | SQLAlchemy parameterized queries; no raw SQL string interpolation; `LIKE` inputs escaped. |
| XSS | React escaping by default; no `dangerouslySetInnerHTML` on user/owner content; markdown rendered with a strict allowlist sanitizer (no raw HTML); CSP without `unsafe-eval`; cookies `HttpOnly`. |
| CSRF | See 4.1. |
| SSRF | No user-supplied URLs are fetched. Provider base URLs are configuration. Knowledge article body is text, not fetched. |
| Open redirect | No redirect parameters accepted by the API. Login redirects are fixed app paths. |
| Upload abuse | Presigned POST conditions bind bucket, key prefix, content type, and size; magic-byte validation; image re-encode strips EXIF/GPS; no SVG, HTML, or executables; random object keys. |
| Malicious GLB/images served to owner | Served from a separate public origin/path; `Content-Disposition` and strict `Content-Type`; uploads validated before `READY`. |
| Parameter pollution / invalid JSON | Pydantic strict types, reject unknown fields, body size limits. |

### 4.4 Payments

| Threat | Control |
| --- | --- |
| Price tampering | Server ignores client price; amount is computed from the active plan row at order creation and snapshotted on the payment. |
| Fake success callback | Only HMAC signature verification plus a server-side provider fetch of the payment/order can mark a payment captured. |
| Duplicate activation | Row lock on payment; provider payment ID unique; idempotent state transition; webhook event unique constraint; duplicate verify/webhook returns current state. |
| Forged webhook | Raw-body HMAC check with constant-time compare; invalid signature rejected before parsing side effects. |
| Webhook replay | Unique provider event ID; already-processed events return `200` without re-applying. |
| Amount mismatch | Compare local amount/currency to provider order and payment; mismatch blocks activation and alerts. |
| Failed payment activating membership | Activation occurs only on verified `captured` state inside the same transaction. |
| Unauthorized refunds | Owner + sensitive re-auth; refund amount ≤ captured minus prior refunds; provider refund ID persisted; audited. |
| Fake offline payments | Only owners can record them; method `OFFLINE`; reference and actor recorded; displayed separately from gateway payments. |
| Suspension bypass by paying | Payment while suspended captures but does not create membership until owner explicitly resolves. |
| Secret leakage | Razorpay key secret/webhook secret only server-side; never sent to browser; logs redact signatures and full payloads. |

### 4.5 Attendance

| Threat | Control |
| --- | --- |
| Old QR reuse | Short TTL (default 60 s), server `expires_at` check, rotation revokes previous tokens, hashed storage. |
| Token guessing | QR token ≥ 192 bits random; short code 8 chars from unambiguous alphabet, valid only while the paired token is valid, strict per-member/IP rate limits. |
| Duplicate attendance | Unique `(member_user_id, business_date)`; duplicate verified returns `409` with existing record. |
| Self-report treated as verified | Separate status and method; verified streak/leaderboard/analytics filter `status='VERIFIED'` and `method IN ('QR','MANUAL')`. |
| Backdated/forward attendance | Member check-in always uses server IST date; self-report only for today's prompt; owner manual entry requires explicit date + note + audit. |
| Expired/suspended member check-in | Active membership covering today is required server-side. |
| Self-report spam | One prompt per member/date; responses idempotent; changing an answer returns `409`. |

### 4.6 Files and privacy

| Threat | Control |
| --- | --- |
| Public photo leak | Two buckets; private bucket has no public access; signed URLs only after authorization; 5-minute TTL. |
| IDOR on signed URLs | URLs are minted per request after ownership/grant check, never stored or shared publicly. |
| EXIF/GPS leak | Re-encode images server-side, stripping metadata. |
| Orphaned/malicious upload | Presigned POST constraints, completion check, blocked until validated, owner can delete unreferenced files. |
| Owner snooping progress | Sharing flag + audit on every access; photo URLs require recent re-auth. |
| Unauthorized report attachment access | Only the reporting member and authorized owners; access audited for owner. |

### 4.7 Notifications and alerts

| Threat | Control |
| --- | --- |
| Spam/phishing | Official templates, opt-in for WhatsApp, preferences and quiet hours, dedupe keys, rate limits, no user-controlled links in transactional messages. |
| WhatsApp policy violation | Only approved templates, concise message + authenticated link; no bulk broadcast of member data. |
| Emergency alert abuse | Owner-only, `CRITICAL` requires recent re-auth + explicit UI confirmation, audited, cancel for pending deliveries. |
| Duplicate sends | `(alert_id, user_id, channel)` unique; `dedupe_key` on notifications; idempotent workers. |
| Provider outage | Delivery rows track attempts/errors; retries with backoff; failed deliveries visible and manually retryable. |
| Push token leakage | Encrypted at rest, never logged, never exposed in owner APIs. |

### 4.8 Audit and operations

| Threat | Control |
| --- | --- |
| Repudiation | Append-only `audit_logs` with actor, action, entity, before/after, reason, IP, request id. Application role has INSERT/SELECT only in production; no UPDATE/DELETE. |
| Log leakage | Structured logs with redaction of OTPs, tokens, cookies, signatures, phone/email (masked), file URLs, provider secrets. Sentry `before_send` scrubber. |
| Secret exposure | `.env` ignored; only `.env.example` with placeholders; production secrets from secret manager/env; CI secret scanning; no secrets in client bundles. |
| Supply chain | Lockfiles committed; dependency review before adding; pinned base images; CI audit; no postinstall scripts from untrusted packages. |
| Backup loss | Encrypted automated PostgreSQL + object storage backups; restore drilled quarterly; backups excluded from public access. |
| DoS | Rate limits, body size limits, pagination caps, timeouts on provider calls, bounded worker retries, queue depth alerts. |

## 5. Authorization matrix

Legend: ✓ allowed; ✓* allowed only with ownership/grant/conditions; — denied.

| Resource / action | Public | Member | Trainer (future) | Owner | SuperAdmin |
| --- | --- | --- | --- | --- | --- |
| View active plans, public catalog, published quotes | ✓ | ✓ | ✓ | ✓ | ✓ |
| Request/verify own OTP | ✓ | — | — | — | — |
| View/edit own profile | — | ✓ | — | — | — |
| View another member's profile | — | — | ✓* assigned | ✓ | ✓ |
| Member dashboard, membership, payments, attendance | — | ✓ own | — | — | — |
| Owner dashboard, member list, analytics | — | — | — | ✓ | ✓ |
| Record offline payment, extend/suspend membership | — | — | — | ✓ | ✓ |
| Cancel membership, refund payment | — | — | — | ✓ + re-auth | ✓ + re-auth |
| Change plans/prices | — | — | — | ✓ | ✓ |
| Generate/revoke QR token | — | — | — | ✓ | ✓ |
| Manual attendance verify/reject | — | — | — | ✓ | ✓ |
| View own reports; create report | — | ✓ | — | — | — |
| View/respond/resolve any report | — | — | — | ✓ | ✓ |
| View progress entries/photos | — | ✓ own | ✓* assigned + grant | ✓* only with member grant + audit | ✓* only with member grant + audit |
| Manage products, stock, orders | — | — | — | ✓ | ✓ |
| Record merchandise pickup payment | — | — | — | ✓ | ✓ |
| Manage quotes, announcements, knowledge | — | — | — | ✓ | ✓ |
| Send emergency alerts | — | — | — | ✓ (`CRITICAL` + re-auth) | ✓ |
| View audit logs | — | — | — | ✓ operational subset | ✓ all |
| Manage owner accounts | — | — | — | — | ✓ |
| Change security settings | — | — | — | — | ✓ |
| Direct database / object storage access | — | — | — | — | — (ops only via controlled access) |

## 6. Session and cookie specification

| Property | Member session | Owner session |
| --- | --- | --- |
| Cookie name | `rg_member_session` | `rg_owner_session` |
| CSRF cookie | `rg_member_csrf` | `rg_owner_csrf` |
| Attributes | `HttpOnly; SameSite=Lax; Path=/; Secure` (prod) | same |
| Token | 32 random bytes, base64url | same |
| Storage | SHA-256 hash in `sessions.token_hash` | same |
| Audience | `MEMBER` | `OWNER` |
| Idle expiry | 30 days (sliding, capped) | 2 hours, refreshed on activity |
| Absolute expiry | 90 days | 8 hours |
| Revocation | Logout, revoke-one, revoke-all, password/role change (owner), admin action | same |
| CSRF validation | `X-CSRF-Token` == cookie == hash in session; Origin allowlist | same |
| Re-auth | Not required | `reauthenticated_at` within 10 minutes for sensitive actions |

Notes:

- Cookies are host-only by default (no `Domain` attribute) so the member and owner subdomains do not share them.
- If both apps share a domain via path-based routing, cookie names still differ and audience checks still apply. Prefer separate subdomains.
- Login always rotates the session token. Logout deletes the row's active status and clears cookies.
- Password change (`POST /auth/member/change-password`) revokes all member sessions for the user, rotates the session token + CSRF secret and issues a fresh cookie pair, so other devices are signed out immediately.
- Owner credential reset invalidates the previous temporary/personal password hash by replacing it, clears `password_changed_at`, sets `must_change_password=true` and revokes every active member session (`sessions.revoked_at`).
- A restricted session (`must_change_password=true`) is a valid authenticated session for exactly three endpoints: `GET /auth/member/session`, `POST /auth/member/change-password`, `POST /auth/member/logout`.
- Session counts shown in the owner Security tab count non-revoked, non-expired member-audience sessions for that user.
- Session lookup happens before CSRF checks on unsafe methods; CSRF failure is audited for authenticated callers.

## 7. Secrets and configuration

| Variable | Notes |
| --- | --- |
| `SESSION_SECRET` | ≥ 32 random bytes; reserved for signed tokens and key derivation. Rotating invalidates sessions. |
| `OTP_PEPPER` | ≥ 32 random bytes; combined with Argon2id for OTP hashing. Rotation invalidates outstanding OTPs only. |
| `OWNER_TOTP_ENCRYPTION_KEY` | Fernet key (32 bytes base64). Rotating requires re-enrolling TOTP. |
| `DEVICE_TOKEN_ENCRYPTION_KEY` | Fernet key for FCM tokens. |
| `DATABASE_URL` / `TEST_DATABASE_URL` | Separate databases and roles. |
| `REDIS_URL` | Auth/rate-limit Redis; require auth/TLS in production. |
| `RAZORPAY_*` | Key ID, key secret, webhook secret, env. Test keys in development/staging. |
| `MSG91_*` / `TWILIO_*` | SMS provider. `SMS_PROVIDER=dev` locally. |
| `STORAGE_*` | S3-compatible endpoint/keys; bucket policy denies public access on the private bucket. |
| `FCM_*`, `WHATSAPP_*` | Service account file mounted from secret manager; access token, verify token, template names. |
| `SENTRY_DSN` | Error reporting; no PII. |

Rules:

- `.env` is never committed. `.env.example` contains placeholders only.
- Production secrets are injected by the platform/secret manager; the app validates required values at boot and refuses to start in production if placeholders are detected.
- Logs never print settings objects or request headers containing cookies.
- Key rotation procedure is documented in `DEPLOYMENT.md`.

## 8. Security headers and browser policy

Applied at Caddy/Next.js and verified in tests:

```text
Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline' https://checkout.razorpay.com; frame-src https://api.razorpay.com https://checkout.razorpay.com; connect-src 'self' https://api.razorpay.com https://lumberjack.razorpay.com; img-src 'self' data: blob: https://<public-storage-origin>; style-src 'self' 'unsafe-inline'; font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'
Strict-Transport-Security: max-age=63072000; includeSubDomains
X-Content-Type-Options: nosniff
Referrer-Policy: strict-origin-when-cross-origin
Permissions-Policy: camera=(), microphone=(), geolocation=()
X-Frame-Options: DENY
```

- Next.js inline bootstrap scripts may require a nonce-based CSP; implement nonces rather than weakening `script-src` with `unsafe-inline` if hydration breaks. Measure and fix; do not add `unsafe-eval`.
- Razorpay Checkout requirements must be added narrowly to `script-src`/`frame-src`/`connect-src` only where the payment page runs.
- Public storage images are served from a dedicated origin or path that cannot set cookies.

## 9. Privacy and India DPDP alignment

This is an engineering target, not legal advice. Counsel should confirm retention and notice wording.

- **Notice and consent:** sign-up shows what data is collected (name, phone, optional email/photo, attendance, payments) and why. WhatsApp consent is explicit and recorded. Marketing notifications default off.
- **Purpose limitation:** phone/email are used for authentication, transactional notifications, and receipts. Progress data is used only for the member's own tracking and optional sharing.
- **Data minimization:** no government IDs, no medical records, no continuous location. Photos are optional.
- **Access/correction:** member can view and edit profile, progress, and workout data. A `data_requests` flow lets an owner record access/erasure requests and completion.
- **Erasure:** members can request account deletion. Financial records are retained per statutory requirements with PII minimized; attendance/analytics rows are anonymized; progress data and photos are deleted; sessions and devices revoked.
- **Sharing:** owner access to progress requires an explicit grant that the member can revoke at any time. Access is audited.
- **Breach response:** documented in `DEPLOYMENT.md`; includes severity classification, containment, credential rotation, notification assessment, and post-incident review.
- **Vendors:** Razorpay, SMS, WhatsApp/Meta, Firebase, object storage, and hosting are processors. Keep their access scoped and keys rotated.
- **Data location:** prefer India-region hosting/storage where available. Confirm provider regions before production.

## 10. Security verification checklist

Before any feature is declared complete:

- [ ] Route has explicit authentication and role dependency.
- [ ] Object ownership or grant is checked in the query or service, not just the route.
- [ ] Request schema rejects unknown fields and enforces types/lengths/enums.
- [ ] Business rule is server-computed (price, dates, status, eligibility).
- [ ] State change is transactional with the related audit/outbox rows.
- [ ] Sensitive action writes an audit row with actor and before/after.
- [ ] Errors do not leak internals or other users' data.
- [ ] CSRF applies to cookie-authenticated mutations.
- [ ] Rate limits apply where abuse is possible.
- [ ] Private files are accessed only through authorized, short-lived URLs.
- [ ] Provider callbacks are signature-verified and idempotent.
- [ ] Tests cover unauthorized, expired/replayed, duplicate, and cross-user cases.
- [ ] Credential flows tested: temporary password login, forced change, weak-password rejection, temporary password invalid after change, reset revokes sessions, revoke-sessions, owner-only authorization, generic login errors, no secret in audit rows or logs.
- [ ] `must_change_password` accounts are blocked from every member endpoint except session/change-password/logout.

## 11. Accepted residual risks (development phase)

| Risk | Impact | Mitigation / status |
| --- | --- | --- |
| No live provider credentials yet | Payment/SMS/WhatsApp/FCM flows tested with deterministic fakes only | Provider-specific integration tests and a staging smoke test are required before production. Documented as blocked, not claimed as verified. |
| Docker not installed on the development machine | No Compose/container build verification | Local PostgreSQL 16 (`.local/pgdata`, port 5433) and Redis (port 6379) are running, so the integration/API suite runs locally against `royal_gym_test`. Compose deployment and container builds remain unverified. |
| Temporary password handover is manual | Owner reads the one-time password aloud / copies it to the member; no SMS/email delivery for credentials exists in this phase | The password is high entropy, shown once, never logged, gated by mandatory change, and reset/revoke are audited. Do not paste credentials into audited notes or messages. |
| No automated browser E2E or CI workflow | Browser verification is manual/scripted locally | Credential and showroom flows were exercised in the in-app browser and desktop screenshots reviewed; Playwright E2E and CI remain outstanding. |
| Login rate limit depends on Redis | Redis outage could weaken brute-force protection | Rate-limit helper fails closed (existing AUTH-17 coverage); Redis must be available in production. |
| Single owner account initially | Compromise of one owner affects the gym | Mandatory TOTP, short session, re-auth for sensitive actions, audit, alerts. Super-admin supports multiple owners. |
| Short-code QR is lower entropy than QR token | Brute force within 60 s window | 8-char code from 32-char alphabet (≈ 2^40), per-member/IP rate limits, server-side expiring hash. |
| Browser push support varies | Members may miss prompts | In-app prompt is always present; push/WhatsApp are optional channels. |
| DPDP legal specifics | Compliance scope may evolve | Engineering controls are in place; legal review required before launch. |
