# ROYAL GYM — Owner Command Center User Flows

Companion to `PRODUCT_REQUIREMENTS.md`, `API_SPECIFICATION.md`, and `DESIGN_SYSTEM.md`. Routes are Next.js App Router paths in `apps/owner`. The console is desktop-first, dense, keyboard-efficient, and read-heavy with audited writes.

## 1. Information architecture

```text
/login                  Email + password → TOTP
/                       Overview
/members                Member directory
/members/[id]           Member detail (tabs: Overview, Attendance, Memberships, Payments, Reports, Progress)
/attendance             QR console + today + History + Disputes (tabs)
/payments               Payments list + detail drawer
/membership             Plans + expiring/expired queues
/reports                Problem report queue
/reports/[id]           Report detail
/merchandise            Products & stock · Orders (tabs)
/quotes                 Quotes
/knowledge              Assistant knowledge
/analytics              Charts with accessible tables
/forecast               Crowd forecast + model card
/alerts                 Alerts · Compose · Detail
/audit                  Audit log
/settings               Business settings, owner accounts (super admin)
```

Shell: 248 px sidebar, top bar with IST clock, global search, `Ctrl K` command menu, account menu. All navigation is real links. Active route uses gold text + left bar.

## 2. Login (`/login`)

1. Email + password → `POST /auth/owner/login`. No session is created yet.
2. If `mfa_required`, show TOTP field (6 digits; paste supported; autocomplete `one-time-code`). Submit → `POST /auth/owner/login/totp`.
3. On success, session cookies are set and the app loads `/` (or `next`).
4. Errors:
   - Wrong password or TOTP: generic "Email, password, or code is incorrect." Rate-limited responses show retry time.
   - Challenge expired: "Your sign-in timed out. Please start again."
   - No public sign-up link, no "forgot password" unless an admin-assisted reset flow exists; copy says "Contact the super admin to reset access."

## 3. Overview (`/`)

API: `GET /owner/dashboard/summary` (poll every 30–60 s; show `generated_at`).

- **KPI strip** (6 stats): Registered members · Active · Expired · Verified today · Self-reported today · Captured this month (IST). Each stat shows label, tabular value, small context line (e.g., "as of 8:42 pm IST").
- **Occupancy estimate**: labeled "Estimated on floor (verified check-ins in last 90 min)" with tooltip explaining there is no checkout scan. Never presented as exact headcount.
- **Attention columns**:
  - Expiring in 7 days (list → member).
  - Pending/failed/unreconciled payments (count + link).
  - New/open reports (count + oldest age).
  - Pending merchandise orders (count).
- **Recent activity**: last audit events relevant to operations, each linking to the entity.
- States: each widget has its own skeleton/error/empty; an error in one widget does not blank the page. Empty states read "No … yet", not zero-value fake sparklines.

## 4. Members (`/members`)

- Header action **Add member** opens a dialog: full name, phone (+91), optional email, optional username (if blank the server derives it from the email handle before `@`, or a name slug, with `-2`, `-3` suffixes on collision). Submitting → `POST /owner/members` → a one-time dialog shows the assigned username and temporary password with copy buttons; it is never retrievable again. Field conflicts map to `PHONE_TAKEN`, `EMAIL_TAKEN`, `USERNAME_TAKEN`, `INVALID_PHONE`, `INVALID_EMAIL`, `INVALID_USERNAME`.
- Metric strip: members in view, members awaiting their first password change, credential policy summary.
- Table includes a **Credentials** column showing `@username` and whether the member still holds a temporary password (`PASSWORD ACTIVE` only after the member sets a personal one) or relies on OTP only.
- Toolbar: search (name, phone, email; debounced 250 ms), filters (membership status, plan, joined date range), result count, Export CSV (queues a private `EXPORT` and provides a signed download).
- Table columns: Member (name + phone/email), Credentials (username + password state), Membership status, Plan, Expiry, Verified streak, Joined, row action.
- Server pagination via cursor ("Load more" or numbered pages backed by cursor); never load all members.
- Keyboard: `/` focuses search; `ArrowDown/Up` moves row focus; `Enter` opens member; `Esc` clears search.
- States: initial loading skeleton rows, "No members match" with clear-filters action, error banner with retry.

## 5. Member detail (`/members/[id]`)

Header: name, phone, email, joined, status badge, membership state, primary actions: Extend, Suspend/Resume, Record offline payment, more menu (Cancel membership — sensitive). All actions open a dialog; sensitive ones trigger re-auth first if `reauthenticated_at` is older than 10 minutes (dialog for password + TOTP via `POST /auth/owner/reauth`).

Tabs:

1. **Overview**: profile details, current and scheduled membership, quick stats (verified days this month, self-reported, last visit, lifetime captured), notes editor (audited).
2. **Attendance**: month calendar/list with status badges and method; filter range; self-reported rows clearly labeled. Manual entry button opens dialog (date defaults today IST, note required).
3. **Memberships**: history table with plan, period, status, source, linked payment, events timeline. Extend dialog shows current end date → new end date (computed by server after submit; preview text explains it extends the active period and respects any scheduled renewal). Reason required.
4. **Payments**: list with status, amount, method (Razorpay/Offline), created, receipt; link to payments drawer.
5. **Reports**: member's reports with status; link to report detail.
6. **Security**: username and credential state (temporary password pending vs personal password active since `password_changed_at`), Argon2id hash note, active member session count. Actions: **Reset credentials** (optional new username; server issues a new one-time temporary password, sets `must_change_password=true`, clears `password_changed_at` and revokes every member session; new credentials shown once) → `POST /owner/members/{id}/reset-credentials`; **Revoke all sessions** → `POST /owner/members/{id}/revoke-sessions` with confirmation and revoked count. Both audited (`owner.member_credentials_reset`, `owner.member_sessions_revoked`).
7. **Progress**:
   - If `progress_sharing=PRIVATE`: explanatory empty state "This member has not shared progress data with the gym." No data fetched.
   - `SUMMARY`: measurements table/chart only; photo section says "Photos are not shared."
   - `PHOTOS`: entries + photo grid; opening a photo calls the sensitive URL endpoint (re-auth if needed) and records an audit entry. Show a subtle note "Access is logged."
   - Changing this state is done by the member, never the owner.

### Action dialogs

| Action | Fields | Notes |
| --- | --- | --- |
| Extend membership | days (1–365), reason | Idempotency-Key. Shows new end date from server response. Blocked if no membership; offer offline payment instead. |
| Suspend | reason | Explains access is blocked and renewal is blocked until resumed. |
| Resume | reason | Restores access. |
| Cancel membership | reason + typed confirmation | Sensitive: re-auth + explicit consequence ("Member loses access immediately; this is recorded"). |
| Record offline payment | plan select (from active plans), method (Cash/Other), reference, paid_on, optional amount override + note | Defaults to plan price. Override requires note. Result shows payment + membership. |
| Activate from payment | choose captured unlinked payment, reason | Only shown when such a payment exists (suspended-at-capture case). |
| Send notification | title, body | Operational in-app message; audited. |

## 6. Attendance (`/attendance`)

Three tabs, URL-synced: `Live` (default), `History`, `Disputes`.

### Live

- **QR console** (left):
  - On mount or "Generate new code" → `POST /owner/qr-tokens`. Shows QR canvas rendered locally from `qr_payload`, the 8-character short code in large monospace with copy button, and "Valid for 47s" in text plus a countdown ring.
  - At expiry: QR is visually dimmed with overlay "Code expired — generate a new one". No stale code remains usable.
  - Refresh/new token → revokes previous. Note under the code: "For members checking in on the gym computer. Each code works for 60 seconds."
  - Errors: generation failure (retry), clock skew warning if server/client differ noticeably.
- **Today's list** (right): polls `GET /owner/attendance/today` every 10–15 s (pause when tab hidden). Summary counts by status; rows show member, time, status badge, method. Verified and self-reported are distinct; self-reported appears with warning tone and a "Verify" action (opens confirm with note) and "Reject" (reason required).
- **Manual entry** button: member search (server search, min 2 chars), date (default today IST), note required → `POST /owner/attendance`. Upgrading a self-report is allowed; existing verified returns `ALREADY_VERIFIED` and the dialog explains.

### History

- Range picker (max 366 days), filters status/method, table with member, date, time, status, method, verified by, notes.
- Export CSV: creates export, shows progress, then a signed download link (5-minute TTL).

### Disputes

- List of open/resolved disputes with attendance context; resolve/reject with notes.

## 7. Payments (`/payments`)

- Filters: status, provider/method (Razorpay, Offline), date range, search (member, provider IDs, receipt). Table: date, member, purpose, plan, amount, status, method, receipt.
- Row opens a drawer (`/payments?id=...` or side panel):
  - Summary: amount, status, provider, provider order/payment IDs (copyable), signature verified, created/captured times, plan snapshot.
  - Member and linked membership links.
  - Webhook events list (type, event ID, received, status) — raw payload not shown by default.
  - Refunds list with amounts and provider refund IDs.
  - Actions (permission + state):
    - **Reconcile** → `POST /owner/payments/{id}/reconcile`; shows provider state and any mismatch.
    - **Refund** → dialog: amount (≤ refundable), reason; re-auth if needed; Idempotency-Key. For offline payments, label is "Record offline refund" and explains no gateway refund is sent; audited.
- Pending reconciliation view: filter `unreconciled`; mismatches show warning badge and explanation.
- Never show a "Mark as paid" control. Offline payments are recorded with their own method and actor.

## 8. Membership and plans (`/membership`)

- **Plans**: card per plan (name, price, duration, active badge, edit button). Edit dialog shows current → new values, requires reason, warns "Existing memberships and past payments keep their original price and dates." Sensitive price changes require re-auth. Audit entry.
- **Queues**: expiring in 7 days, expired, grace-period passed (owner notification list). Each row links to the member and offers "Record offline payment" when a membership is expired. No bulk fake actions.

## 9. Reports (`/reports`, `/reports/[id]`)

- Queue: filters status/category/priority, table with member, category, subject, age, status. Stats strip (open, in review, resolved this week, average resolution hours from server; empty-safe).
- Detail: member link, category, description, private attachment (fetch signed URL only on user action; logged), event timeline, response editor.
  - Status actions: Start review (`IN_REVIEW`), Resolve (requires response text; dialog explains the member is notified), Close (resolved → closed), Reopen with reason. Priority and assignment optional.
  - Response and status changes are recorded as events; resolution triggers the member notification via outbox.

## 10. Merchandise (`/merchandise`)

Tabs: `Catalog` and `Orders`.

### Catalog

- Product table: name, active, variants (size, price, on hand, reserved, available), model status. Create/edit product dialog (slug stable after creation, name, description).
- Variant editor: size, SKU, price, active. Stock adjustment dialog: delta (+/−), reason (`RESTOCK`/`ADJUSTMENT`), note; server forbids on-hand < 0 or < reserved.
- Images: upload via file intent (`PRODUCT_IMAGE`) → attach with alt text and primary flag. Show existing images; all public.
- 3D model section: the member storefront has a bundled baseline model for the ROYAL GYM Tee (served as an optimized public GLB derivative). The public API reports `model_3d_status` as `AVAILABLE` only when an `APPROVED` `ProductModel` exists; otherwise `UNAVAILABLE` with the bundled preview used only for the initial tee. Owner-uploaded replacements remain unavailable in this phase — the existing catalog contract is unchanged and no upload/approval bypass is exposed in the UI. Approval remains audited when enabled.

### Orders

- Filters status/payment; table: order #, member, items/size, total, status, payment, reserved until.
- Detail drawer: items snapshot, pickup code, member, notes; actions by state:
  - Confirm (`CONFIRMED`), Mark ready (`READY_FOR_PICKUP`), Cancel (reason; releases reservation before fulfillment).
  - Record pickup payment (if unpaid): method Cash/Other, reference, notes; Idempotency-Key → creates offline captured payment.
  - Fulfill: enabled only when payment recorded and status allows; dialog confirms handover; creates `SALE` movements, decrements on-hand and reserved, marks `FULFILLED`, audited.

## 11. Quotes and knowledge

### Quotes (`/quotes`)

- Table: text preview, languages present, author/source, scheduled/published, active.
- Create/edit dialog: text in English (required), Hindi, Marathi, Hinglish (optional, fallback EN), author, source, license, optional image upload (`QUOTE_IMAGE`), schedule date (today IST default for publish).
- Validation: if author is set and not the gym, source/license is required. No unlicensed content.
- Actions: Publish now / Schedule / Unpublish (soft). Preview card shows how members will see it and which language fallback applies.

### Knowledge (`/knowledge`)

- Articles for the assistant: slug, title, category, language, markdown body (plain text + formatting; sanitized on render), published toggle.
- Empty state explains the assistant cannot answer until knowledge is added. Create guide for timings, plans, policies, facilities, equipment, FAQs.
- Do not prefill fabricated policies. Placeholders in the editor are format hints only (not saved content).

## 12. Analytics (`/analytics`)

- Range selector: 7d, 30d, 90d, this month, custom (IST dates). Changing range updates all queries and the URL.
- Tabs/sections:
  - **Overview**: KPI row (verified visits, unique visiting members, captured revenue, refunds, renewals, new members) + trend charts.
  - **Attendance**: daily verified vs self-reported bars/lines, hour-of-day heatmap from verified check-ins, method split. Note: hourly data comes from check-in timestamps.
  - **Revenue**: captured by day, plan mix, online vs offline, refunds.
  - **Members**: joins, active/expired, renewals, retention cohorts only when data exists.
  - **Reports**: volume, category mix, average resolution hours.
  - **Merchandise**: ordered/fulfilled/cancelled, units by size, recorded revenue.
- Every chart uses `ChartFrame` with a table toggle and an empty state explaining "No data in this range." Never draw fake trend lines.
- Loading: skeletons per panel; errors do not blank other panels.

## 13. Forecast (`/forecast`)

- Loads `GET /owner/forecast`.
- **`INSUFFICIENT_DATA`**: prominent informational panel: "Not enough verified attendance history to forecast yet." Shows requirements (8 weeks, 500 verified records), available (weeks, records), and a progress bar. Shows historical verified patterns if any exist. No predicted values are rendered.
- **`OK`**: date picker (today to +14 days IST), hourly bar chart with predicted counts and interval bands, peak-hour callout (transparent math, not safety advice). Below: actual vs predicted for past days from `/owner/forecast/actuals`; model card (version, algorithm, training window, samples, MAE, RMSE, trained at). Disclaimer text always visible.
- **Train now** button: confirm dialog explaining the data requirements; queues job; status polls models list/job state. Errors shown honestly. If job finds insufficient data, display that state.

## 14. Alerts (`/alerts`)

- Tabs: `History` and `Compose`.
- Compose: severity (`INFO`, `WARNING`, `CRITICAL`), title (≤140), message, audience (`ALL_MEMBERS`, `ACTIVE_MEMBERS`), channels (Push, WhatsApp; In-app optional). Preview shows exactly what members receive.
- Recipient estimate is shown from server-side counts per channel before sending (e.g., "Push: 412 devices · WhatsApp: 238 opted-in members"). Zero-recipient channels are labeled and can be unchecked.
- Confirm dialog summary: severity, audience counts, channels; for `CRITICAL` requires re-auth. Submit with Idempotency-Key → `202` alert `QUEUED`; never claims sent.
- History table: created, severity, title, status, counts sent/delivered/failed; row opens detail.
- Detail: per-channel totals, failed/skipped list (masked identifiers with reason), Retry failed (only failed), Cancel pending (sensitive, stops unsent), audit link. Live count updates via polling.

## 15. Audit (`/audit`)

- Filters: actor, action, entity type/id, date range, text. Table: time (IST), actor + role, action, entity, reason. Pagination cursor.
- Row expands to show before/after JSON diff (secrets and tokens are never present by design) and request ID.
- Owners see operational events; security/account events are restricted to `SUPER_ADMIN` (API enforces; UI hides restricted filter values rather than showing empty results misleadingly).

## 16. Settings (`/settings`)

- **Business settings**: grace days, QR TTL, self-report cutoff hour, self-report enabled, crowd thresholds, session durations, merchandise reservation hours. Each row shows current value, edit with confirmation, audit. Security-sensitive keys require re-auth.
- **Owner accounts** (`SUPER_ADMIN` only): list owners (name, email, role, status, last login), create owner (name, email, role, initial password; TOTP enrollment required at first login), edit role/status (cannot demote/deactivate self), reset password (revokes sessions). All audited.
- **Integrations status** (read-only): shows which provider adapters are configured (SMS provider name, Razorpay env, FCM, WhatsApp, storage) without exposing secrets. Missing providers are labeled "Not configured" rather than looking healthy.

## 17. Cross-cutting owner rules

- Every mutation waits for the server response, then updates UI and shows an audit-linked confirmation. No optimistic updates for money, membership, attendance, stock, or alerts.
- Re-auth: any dialog requiring it first checks session `reauthenticated_at`; if stale, show password + TOTP step in the same flow, then continue.
- All sensitive dialogs include a reason field where the API requires it and show the consequence in one sentence.
- Keyboard: `Ctrl K` command menu; `Esc` closes; focus returns to trigger; dialogs trap focus; tables are fully operable.
- Errors show the server's safe message and request ID; 403 `REAUTH_REQUIRED` opens the re-auth step; 409 conflicts explain the current state and refresh data.
- Dates/times in IST with a visible "IST" label where ambiguity is possible; money with `₹` and tabular numerals.
- Never show raw member data in audit/log views beyond what is needed; masked phones in lists unless the member detail is open.
