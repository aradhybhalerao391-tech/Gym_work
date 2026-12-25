# ROYAL GYM — Product Requirements

Status: Phase 1 baseline. This document is authoritative for scope and acceptance. If code and this document disagree, stop and resolve the discrepancy before continuing.

## 1. Product

ROYAL GYM is a single-location premium gym management platform for approximately 1,000 members. It has two independent desktop-first web applications:

1. **ROYAL GYM Member** — a personal membership portal.
2. **ROYAL GYM Command Center** — an operational and analytical owner console.

Both use one FastAPI backend and one PostgreSQL database. The backend is authoritative for all business rules.

### Roles

| Role | Scope |
| --- | --- |
| `MEMBER` | Own profile, membership, payments, attendance, reports, orders, progress, workouts, assistant, notifications. |
| `TRAINER` | Explicitly assigned members only; attendance and training information; no payments, owner analytics, or emergency controls. No trainer UI in the initial release. |
| `OWNER` | Gym operations: members, memberships, payments, attendance, reports, merchandise, quotes, analytics, ML, emergency alerts. Cannot change system-level roles. |
| `SUPER_ADMIN` | Owner capabilities plus owner account management, system configuration, and full audit access. |

### Initial commercial terms

| Plan | Price | Duration |
| --- | --- | --- |
| Monthly | ₹700 | 30 days |
| Quarterly | ₹2,000 | 90 days |

Plans are database records. Owners may change price/duration in the future; historical payments and receipts must preserve the price and plan snapshot at the time of payment. The frontend never submits a price.

### Business calendar

- Storage: UTC `timestamptz`.
- Business dates and display: `Asia/Kolkata`.
- Membership start/end dates are local calendar dates, inclusive.
- Attendance is one record per member per local date.

## 2. Member application

### AUTH-01 — Registration and login

Members register with:
- Full name (required)
- Phone number (required, unique, E.164 normalized; India defaults to +91)
- Email (optional)
- Profile photograph (optional)

Sign-in paths (updated December 2026, see `MEMBER_USER_FLOWS.md` and `SECURITY_MODEL.md`):

- **Owner-issued credentials.** Owners create members from the Command Center with name, phone, optional email, optional username and a server-generated one-time temporary password. The member signs in at `/auth/member/login` with username, email or mobile plus that temporary password, then must set a personal strong password at `/set-password` before any other member API is available. The temporary password stops working immediately after the change, every existing session is revoked, and the owner can reset credentials or revoke all sessions at any time.
- **Mobile OTP.** Self-registration and OTP sign-in remain available for members created through OTP. A member still holding an owner-issued temporary password cannot obtain a session via OTP until the password is set (`403 PASSWORD_CHANGE_REQUIRED`).
- **Password policy:** 12–128 characters, upper and lower case, digit, symbol, different from the current password, and not containing the username or name tokens. Stored only as an Argon2id hash.

Required controls:
- 6-digit OTP, hashed at rest.
- 5-minute expiry.
- Maximum 5 verification attempts.
- 60-second resend cooldown.
- Per-phone and per-IP rate limits.
- Uniform response for known/unknown numbers to reduce enumeration.
- OTP never returned in an API response and never logged in production.
- Development OTP adapter may log to the local console only when `APP_ENV=development` and `DEV_OTP_IN_LOGS=true`.
- Secure HTTP-only session cookie, server-side session record, expiry, revocation, and login audit events.
- CSRF protection for state-changing requests.

First successful verification creates the member account. Membership remains inactive until a captured payment or an authorized offline payment creates an active membership.

Acceptance:
- A valid OTP creates a session (except for accounts pending password change); an expired, consumed, or over-attempted OTP is rejected.
- Owner-created members receive a unique username and a one-time temporary password shown once; first login forces a strong password change; the old temporary password fails afterwards; weak passwords and invalid usernames are rejected server-side.
- Owner credential reset and session revocation are authorized, audited and immediately invalidate existing member sessions.
- Resending before cooldown returns a rate-limit error without sending a new OTP.
- A member can revoke their own sessions.
- A member cannot use an owner session or owner routes.

### DASH-01 — Member dashboard

Show:
- Welcome and member identity.
- Membership status: active, expiring, expired, suspended, or no membership.
- Remaining membership days.
- Today's attendance state: verified, self-reported, pending, rejected, or none.
- Verified streak and self-reported attendance separately.
- Today's motivational quote in the selected language.
- Upcoming expiry and renewal action.
- Recent activity: attendance, payment, report status, order status.
- Gym announcements.

No fabricated metrics. If data is unavailable, show an explicit empty state.

### ATT-01 — Verified QR attendance

Flow:
1. Owner generates a dynamic QR token.
2. Token has a short TTL (default 60 seconds), is stored as a hash, and is rotated.
3. Member submits the token through the member app.
4. Backend validates token existence, expiry, revocation, and membership eligibility.
5. Backend creates or upgrades today's attendance to `VERIFIED` with a timestamp.
6. Duplicate verified attendance returns a conflict with the existing record; it must not create a second record.

Desktop-first assumption: the QR is displayed by the owner console. The initial member app also supports entering the short code printed beside the QR, so desktop members can check in without a phone camera. Camera scanning is a mobile-phase enhancement; the backend contract is unchanged.

### ATT-02 — Self-reported attendance

If no verified attendance exists by the configured cutoff (default 20:00 IST), the member receives a notification: **"Did you visit the gym today?"** with Yes/No.

- Yes creates or updates the day's attendance to `SELF_REPORTED`; it is never `VERIFIED`.
- No records a negative response and does not create attendance.
- Responses are timestamped and idempotent.
- Self-reported attendance does not count toward the verified streak or the primary leaderboard.
- Owner views must label it clearly.

### ATT-03 — Attendance states and methods

States: `VERIFIED`, `SELF_REPORTED`, `PENDING`, `REJECTED`.

Methods: `QR`, `MANUAL`, `SELF_REPORT`.

Rules:
- At most one attendance row per member per local date.
- A self-reported row may be upgraded by a valid QR/manual verification; the original self-report timestamp remains in the audit history.
- A rejected row cannot be silently treated as verified.
- Only `VERIFIED` rows count toward verified streaks, verified leaderboard entries, and verified attendance metrics.

### MEM-01 — Membership

Show:
- Current plan and status.
- Start date, expiry date, remaining days.
- Renewal options.
- Payment history and receipts.
- Expiry warning.

Renewal:
- Early renewal starts the new period after the current membership ends; periods must not overlap.
- Expired renewal starts on the selected start date (default today).
- The backend computes all dates; the frontend cannot submit arbitrary dates to bypass eligibility.

### PAY-01 — Payments

Razorpay workflow:
1. Member selects a plan code.
2. Backend loads the active plan and computes the amount.
3. Backend creates a Razorpay order and stores a local payment record.
4. Frontend opens Razorpay Checkout with the order ID.
5. Member pays.
6. Backend verifies the signature and fetches/validates the provider payment.
7. Webhook is authenticated and recorded.
8. Payment capture and membership activation occur in a transaction.
9. Receipt is generated.
10. Duplicate webhook/verification requests are idempotent.

Rules:
- Never trust a frontend "success" response.
- Never accept a price from the client.
- Failed/abandoned payments do not activate membership.
- Duplicate provider payment IDs cannot activate twice.
- Webhook events are stored with unique provider event IDs.
- Offline payments are recorded by an authorized owner and clearly marked `OFFLINE`; they are not presented as gateway transactions.
- Reconciliation compares local pending payments with provider state.
- Refunds are explicit owner actions, never simulated.

### EXP-01 — Expiration and reminders

- Membership access ends at the end of the expiry date unless an authorized extension exists.
- Send reminders before expiry and daily for 5–7 days after expiry, subject to notification preferences and dedupe.
- After the grace period (default 3 days), notify the owner.
- Owner can grant an extension, suspend, restrict, contact the member, or record an offline payment.
- Payment state and membership state are separate. A failed payment does not expire a membership; a successful payment does not repair a suspended membership without the appropriate action.

### REP-01 — Problem reporting

Categories: equipment, trainer behaviour, hygiene, facility, other.

Fields: description, optional photograph, timestamp, status, owner response, resolution notification.

States: `OPEN`, `IN_REVIEW`, `RESOLVED`, `CLOSED`.

Members see only their own reports. Attachments are private.

### MERCH-01 — Merchandise

Use the actual T-shirt photographs. The product is a black tee with a gold crowned lion on the front and ROYAL GYM branding on the back.

Initial catalog:
- Product and variant sizes (S–XXL, configurable).
- Price and stock availability.
- Booking/reservation with order history.
- Owner fulfillment status.
- Offline payment at pickup is recorded by the owner. Do not show an online payment as captured unless it is a real captured provider payment.
- Online merchandise payment is a later, explicit extension.

3D viewer requirements:
- Use the supplied UV-mapped T-shirt GLB, with its ROYAL GYM textures, as the bundled preview for the initial tee.
- Manual drag and zoom, accessible keyboard controls, lighting, existing size/stock selection, and reduced-motion behavior.
- Lazy load the viewer and model; show a clear fallback when WebGL or the model is unavailable.
- Never present a flat plane or primitive as a realistic 3D garment.

The supplied model is bundled as an optimized public derivative. Owner-uploaded replacement models remain unavailable until the backend's explicit approval workflow approves them.

### PROG-01 — Fitness progress

Optional member records:
- Weight, height, body measurements.
- Progress photographs.
- Historical charts and timelines.

Privacy:
- Progress data is private by default.
- Progress photographs are stored privately and served only through short-lived authorized URLs.
- Owner access requires the member's explicit sharing permission and is audited.
- Members can delete their records/photos subject to retention policy.

No medical diagnosis or guaranteed outcomes.

### WORK-01 — Workout splits

Members can create a split with:
- Workout days.
- Muscle groups.
- Exercise lists.
- Missed sessions and rescheduling.
- Recovery-aware adjustments.

Initial engine is transparent and rule-based:
- Respect selected available days.
- Avoid scheduling the same muscle group on consecutive days where configured.
- Apply a minimum recovery window (default 48 hours for a trained muscle group).
- Reschedule missed sessions without silently deleting history.
- Do not claim scientifically validated recommendations. Label the output as a planning aid.

### STREAK-01 — Streaks and leaderboard

- Verified weekly/monthly attendance.
- Current verified streak.
- Consistency leaderboard using verified attendance only.
- Self-reported attendance shown separately.
- Leaderboard is opt-in; use a display name, not private phone/email.
- Ties are deterministic.

### QUOTE-01 — Quotes and notifications

Languages: English, Hindi, Marathi, Hinglish.

- Owner-managed quotes, translations, images, scheduling, and notification settings.
- Original, licensed, or attributed content only.
- Contextual quote of the day.
- Member notification preferences and quiet hours.
- No excessive frequency; dedupe repeated notifications.

### AI-01 — Assistant

Gym-specific assistant using:
- Intent classification.
- Retrieval over an approved knowledge base.
- Contextual responses and citations.
- Conversation history.

Knowledge: timings, plans, policies, trainers, facilities, equipment, FAQs.

Transparency:
- Label the assistant as automated.
- Do not claim it is human or a real LLM when it is template/RAG-based.
- Do not fabricate policies, prices, or availability.
- Architecture must allow a future LLM provider adapter.
- No sensitive member data in prompts or logs.

## 3. Owner Command Center

### AUTH-02 — Owner authentication

Separate login from members. Public owner signup is disabled. Use email + password (Argon2id) + mandatory TOTP for `OWNER` and `SUPER_ADMIN`. Short session lifetime; sensitive actions require recent authentication. All login and privileged actions are audited.

### DASH-02 — Dashboard

Show:
- Total registered members.
- Active memberships.
- Expired memberships.
- Today's verified and self-reported attendance.
- Current occupancy estimate, clearly labeled as an estimate based on recent check-ins (no checkout hardware).
- Monthly captured revenue (IST month).
- Pending/failed payments.
- Expiring memberships.
- New complaints.
- Pending merchandise orders.
- Recent audit/activity.

### MEMBER-02 — Member management

- Search by name/phone/email.
- Filter by membership status, plan, attendance, and join date.
- Paginated server-side list (default 25, max 100). Never load all 1,000 members at once.
- Member profile, attendance history, membership history, payment history, reports.
- Manage membership status and grant audited extensions.
- Record authorized offline payments.
- Respect progress-sharing permissions.

### ATT-04 — Attendance management

- Near-real-time attendance (polling initially; no fake WebSocket claim).
- QR check-ins and manual entries.
- Self-reported entries labeled separately.
- Pending confirmations and disputes.
- Historical reports and CSV export.
- Generate/rotate dynamic QR; show countdown and short code.
- Manual verification requires an explicit action and audit record.

### MEM-02 — Membership management

- View plans and plan history.
- Modify price/duration with audit.
- Extend, suspend, cancel, or reactivate memberships with reason and audit.
- Review expired members and renewal rates.
- Prevent overlapping active periods.

### PAY-02 — Payment management

- List transactions with status, provider IDs, amount, member, plan, and date.
- Filter successful/failed/pending/refunded.
- Revenue reports.
- Record offline payment with reference and audit.
- Initiate refunds through the provider; update status from provider events.
- Reconciliation view for mismatches.
- Never fabricate a gateway transaction.

### MERCH-02 — Merchandise management

- Products, variants, prices, stock.
- Image upload and optional 3D model upload.
- Orders and fulfillment status.
- Stock adjustments with movement history.
- Prevent negative stock and overselling.

### REP-02 — Problem report management

- New/pending/resolved lists.
- Category distribution and resolution time.
- Owner response and status changes.
- Resolution notification.
- Attachment access is authorized and audited.

### QUOTE-02 — Quote management

- Create/edit text and images.
- Select language and schedule publication.
- Notification settings.
- History and archive.

### PROG-02 — Member progress access

- Only with explicit member permission.
- Do not expose progress photographs unnecessarily.
- Every access to sensitive progress data is audited.

### ANALYTICS-01 — Analytics

- Daily/weekly/monthly attendance.
- Revenue and renewals.
- Member retention.
- Complaint trends.
- Merchandise sales.
- Interactive charts with accessible tables and empty states.

### ML-01 — Crowd prediction

- Historical attendance, day, hour, holidays, calendar features.
- Baseline day/hour averages first.
- Random Forest / HistGradientBoosting where data justifies.
- Predict hourly attendance.
- Show historical patterns, predictions, actual vs predicted, MAE/RMSE, sample counts, model version, and data sufficiency.
- If history is insufficient (default: fewer than 8 weeks or 500 records), return `INSUFFICIENT_DATA`; do not claim accuracy.
- Peak-hour guidance is transparent and not a safety guarantee.

### EMERG-01 — Emergency alerts

- Owner initiates an alert with severity, message, and channels.
- Push and official WhatsApp Business Platform; optional in-app.
- Do not send the entire member database through WhatsApp.
- Batch processing, retries, delivery tracking, consent, and rate limits.
- Send a concise alert and a secure authenticated dashboard link.
- Emergency audit log.
- Destructive/urgent actions require explicit confirmation.
- Test with fake providers; never send a live campaign in development.

## 4. Security and privacy requirements

- Server-side RBAC and object-level authorization.
- OTP expiry, attempts, resend cooldown, rate limits, hashed codes.
- Session expiry, rotation, revocation, audit.
- Secure HTTP-only cookies; `Secure` in production; `SameSite=Lax`.
- CSRF token/origin checks for cookie-authenticated mutations.
- Input validation at API boundaries; parameterized SQL.
- XSS-safe rendering; no untrusted HTML.
- File type/size validation; private buckets; signed access.
- Payment signature and webhook verification; idempotency.
- Audit logs for sensitive owner/member actions.
- Secrets in environment/secret manager only.
- Error monitoring and structured logs with PII redaction.
- Backups and restore tests.
- Data minimization and retention.
- Design for India's Digital Personal Data Protection Act (DPDP) obligations: notice, consent, purpose limitation, access/correction/erasure requests, and breach response. This is an engineering target, not legal advice.

## 5. Performance and scale

Initial capacity: 1,000 registered members, one gym.

- Server-side pagination everywhere.
- Indexed queries; no N+1.
- Redis caching for safe aggregate/public data and rate limits.
- Background jobs for reminders, reconciliation, notifications, ML, and exports.
- Lazy-load charts and 3D assets.
- Image optimization and size limits.
- Avoid Kubernetes/microservices without a measured need.
- Target p95 API latency under 500 ms for normal authenticated reads at initial scale, excluding provider calls and heavy analytics. Measure; do not assume.

## 6. Initial non-goals

- Public marketing/landing-page replacement.
- Mobile apps, PWA installability, or mobile camera scanning in this phase.
- Multi-branch tenancy.
- Trainer portal UI.
- Biometric/turnstile hardware integration.
- Class booking, payroll, or accounting suite.
- Medical advice or body-composition diagnosis.
- Real LLM dependency; the assistant must be honest without one.
- Live SMS/payment/WhatsApp/FCM sends in development.

## 7. Assumptions

These are reversible unless marked as a blocker.

1. One gym, India, INR, `Asia/Kolkata`.
2. Members self-register; membership activates only after payment/offline authorization.
3. Owner accounts are bootstrapped/admin-created; no public owner signup.
4. Grace period is 3 days for reminders/owner notification, but gym access ends on expiry unless an explicit extension is granted.
5. Merchandise is reserved/ordered with payment at pickup initially; online merchandise payment is deferred.
6. Desktop QR check-in uses the short code beside the QR; camera scanning comes with the mobile phase.
7. The initial tee uses the supplied UV-mapped garment mesh as a bundled preview. Do not fabricate a mesh from the raw product photographs.
8. The assistant is template/RAG-based until an LLM provider is configured; it must disclose that.
9. No live provider credentials are available. Development uses fake adapters.
10. The requested design skills are not installed. Use the documented design system, not an unverified skill claim.
11. Docker/PostgreSQL/Redis are not installed locally; integration tests require provisioning or CI.

## 8. Critical acceptance scenarios

1. A member cannot access another member's profile or private data.
2. A member cannot access owner routes or owner APIs.
3. Expired or revoked QR tokens are rejected.
4. Duplicate QR attendance does not create a second attendance row.
5. Self-reported attendance is never stored or displayed as verified.
6. A duplicate payment webhook does not extend membership twice.
7. A failed payment does not activate membership.
8. Unauthorized file/progress-photo access is denied.
9. Sensitive owner actions create audit records.
10. Emergency notifications are queued, retried, and tracked reliably.
11. Membership expiration reminders follow the configured schedule and dedupe rules.
12. Crowd prediction handles insufficient historical data explicitly.

## 9. Definition of done

Every feature requires:
- Requirements and acceptance criteria.
- Data model and migration.
- Backend logic and API contract.
- Server-side authorization and validation.
- Frontend implementation with real API integration.
- Loading, empty, error, and unavailable states.
- Audit where required.
- Tests covering the workflow and critical failure paths.
- Documentation and progress/handoff updates.

A feature is not complete because a page renders.
