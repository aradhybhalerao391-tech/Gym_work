# ROYAL GYM — Member User Flows

Companion to `PRODUCT_REQUIREMENTS.md`, `API_SPECIFICATION.md`, and `DESIGN_SYSTEM.md`. Routes are Next.js App Router paths in `apps/member`. Every screen has loading, empty, error, and unavailable states per the design system.

## 1. Information architecture

```text
/login                     Password sign-in (username/email/mobile) · Mobile → OTP → (name if new)
/set-password              Forced strong-password setup after temporary credential sign-in
/                          Dashboard
/membership                Membership status, plans, history
/membership/pay            Checkout for a selected plan
/membership/payments/[id]  Payment detail + receipt
/attendance                Check in, today's state, streaks, calendar
/progress                  Measurements, charts, photos, privacy
/workouts                  Splits, today's session, history
/merchandise               Product page, variants, 3D state
/merchandise/orders        Orders + pickup codes
/support                   Report list
/support/new               New problem report
/support/[id]              Report detail + timeline
/assistant                 Conversations
/assistant/[id]            Thread
/notifications             Notifications + preferences
/profile                   Profile, leaderboard, privacy, sessions
```

The shell (`MemberShell`) loads the session once from `GET /auth/member/session`. Unauthenticated users are redirected to `/login`. When `must_change_password` is true, or any member API returns `403 PASSWORD_CHANGE_REQUIRED`, the member is routed to `/set-password` and cannot reach other member screens or data until a strong password is set. A member never sees owner navigation.

## 2. Registration and login

### Password sign-in

- Default tab is **Password**: identifier (username, email or Indian mobile) + password → `POST /auth/member/login {identifier, password}`. First-time members use the temporary password handed over by the club desk.
- Errors are uniform: `401 INVALID_CREDENTIALS` ("The identifier or password is incorrect."), `429 RATE_LIMITED` with retry time.
- `200 {must_change_password: true}` (or any later `403 PASSWORD_CHANGE_REQUIRED`) → `/set-password`. `200 {must_change_password: false}` → intended route or `/`.

### First-login password setup (`/set-password`)

- Shows the signed-in member identity and the password policy: 12–128 characters, upper and lower case, a number, a symbol, different from the temporary password, and not containing the username or name.
- Submit → `POST /auth/member/change-password {current_password, new_password}`. The server revokes every member session (including the current one) and issues a fresh session; redirect to `/`.
- Errors: `400 INVALID_CURRENT_PASSWORD`, `422 WEAK_PASSWORD` with the specific rule, `401 UNAUTHENTICATED` (session expired → `/login`).
- Members who already have a personal password can change it from Profile → Change password (same page).

### Step 1 — Phone (Mobile code tab)

- Input: full name (shown under "New here? Add your name", optional for returning members) + phone with fixed `+91` prefix and 10-digit input.
- Submit → `POST /auth/member/otp/request {phone, full_name?}`.
- UI shows "If this number can receive messages, a code is on its way." plus a 60-second resend timer. The same message appears for any number.
- Errors: validation (invalid phone), `429 RATE_LIMITED` with retry time, `503 PROVIDER_UNAVAILABLE` ("We couldn't send the code right now. Try again shortly.").

### Step 2 — OTP

- Six OTP cells; paste fills all; auto-submit only when all six are entered (explicit button remains).
- Submit → `POST /auth/member/otp/verify {phone, code}`.
- Outcomes:
  - `200` → session cookie set; redirect to intended route or `/`.
  - `401 OTP_INVALID` → keep phone, clear code, show "That code didn't match. {n} attempts left." Remaining attempts from response details when provided.
  - `401 OTP_EXPIRED` → "That code expired. Send a new one."
  - `401 OTP_ATTEMPTS_EXCEEDED` → code entry disabled; user must request a new code after cooldown.
  - `409 PROFILE_REQUIRED` → switch to the name step: ask full name (required), optional email, then request a new OTP with `full_name` and verify again. Explain: "We need your name to create your membership."
  - `403 PASSWORD_CHANGE_REQUIRED` → the account holds an owner-issued temporary password; direct the member to the Password tab to sign in with it and set a personal password.
  - `429` → retry time.

### Logged-in shell

- Header shows brand mark, member name, notification bell (unread count with text alternative), and profile menu.
- Session expiry (`401 UNAUTHENTICATED`) anywhere → clear local state and redirect to `/login?next=...`.

## 3. Dashboard (`/`)

API: `GET /me/dashboard`.

Layout top to bottom:

1. **Greeting**: "Good evening, {first name}." + date in IST.
2. **Membership panel** (primary emphasis):
   - Active: plan name, "12 days left" as a large display numeral, ends on date, progress line (start → end), primary action "Renew early" (opens `/membership`), secondary "View payments".
   - Expiring within 7 days: warning tone + label "Expiring soon", same CTA emphasized.
   - Expired: danger tone + "Expired on …", primary "Renew membership".
   - Suspended: danger tone + "Membership suspended", explanation "Contact the gym to resolve this before renewing", renewal CTA hidden.
   - None: empty state with the two real plans from `GET /public/plans` and "Choose a plan".
   - Scheduled renewal exists: small note "Next period: 31 Jan – 1 Mar 2027".
3. **Today's attendance panel**:
   - Eligible + not checked in: short-code input (8 chars) + "Check in" button. Copy explains: "Get the code from the screen at the gym."
   - Verified: success label "Verified today at 7:12 am", streak count.
   - Self-reported: warning label "Self-reported today — not verified at the gym", with explanation and option to verify with the gym code if still at the gym.
   - Pending prompt (after 20:00 IST, no verified attendance): card "Did you visit the gym today?" with Yes / No actions → `POST /me/attendance/self-report`. After answering: confirmation text; Yes shows the self-reported label.
   - Inactive membership: panel explains check-in requires an active membership; no code input.
   - Errors: expired code → "That code expired. Ask the desk to show a fresh code."; already verified elsewhere → refresh state and show verified; inactive → show explanation.
4. **Quote of the day** (if published): large editorial serif/display text, author/source, language follows preference; hidden (not placeholder) when none.
5. **Announcements**: published non-expired announcements for the member's audience; hidden when none.
6. **Recent activity**: last 5 real events (payment captured, attendance verified, report resolved, order ready). Empty text "Nothing yet."

No analytics or invented metrics on this screen.

## 4. Membership (`/membership`)

API: `GET /me/membership`, `GET /public/plans`, `POST /me/payments/orders`.

- **Current** panel: plan, status badge, start/expiry, days remaining, renewal quote from the server (shows the computed period start/end for each plan: early renewal starts after current expiry; expired starts today).
- **Plans**: two options from the server with price and duration ("Monthly — ₹700 — 30 days", "Quarterly — ₹2,000 — 90 days"). Selecting opens `/membership/pay?plan=CODE`. If the member is suspended, plans are shown but the action is replaced with "Renewal is blocked while your membership is suspended. Contact the gym."
- **Upcoming** (`SCHEDULED`): plan, dates, "Starts after your current period."
- **History**: table (plan, period, status, payment, source). Offline records are labeled "Offline payment recorded by gym".
- **Payments**: table with status, amount, method (Razorpay/Offline), date, receipt action.

## 5. Checkout (`/membership/pay?plan=CODE`)

1. On load, confirm details from server: plan name, price, duration, intended period. Never compute price in the browser.
2. Click "Pay ₹700" → `POST /me/payments/orders {plan_code}` with an `Idempotency-Key` generated once per checkout attempt (regenerating only after a terminal failure or new attempt).
3. Response gives `razorpay_order_id`, `razorpay_key_id`, amount, checkout name/description. Open Razorpay Checkout.
4. On checkout handler success → `POST /me/payments/verify` with `razorpay_order_id`, `razorpay_payment_id`, `razorpay_signature`.
5. **Result states**:
   - `verified: true` → show captured amount, membership active/scheduled dates, receipt link. Do not show success before this response.
   - Verification pending / network error → "We're confirming your payment with the bank. This can take a moment." Poll `GET /me/payments/{id}` every few seconds for up to 2 minutes; allow manual "Check again". If still pending, direct to payment detail and say the gym will be notified by the provider.
   - `400 PAYMENT_SIGNATURE_INVALID` → "We couldn't verify this payment. If money was deducted, it will be confirmed automatically or refunded by the bank." Show payment reference; do not claim success or failure.
   - `422 PAYMENT_NOT_CAPTURED` / failed → show failure reason from server (safe message), button "Try again" creating a new order.
   - `503 PROVIDER_UNAVAILABLE` → "Payments are temporarily unavailable. No money was collected by us." Allow retry.
6. Closing checkout without paying → payment stays pending/created; page shows "Payment not completed" and allows a new attempt.
7. Suspended during checkout: verification returns captured payment with no membership → show "Payment received. Your membership is suspended, so activation needs the gym team. They have been notified." and link to contact.

## 6. Payment detail (`/membership/payments/[id]`)

- Status, amount, plan snapshot, provider (Razorpay/Offline), IDs for reference, dates.
- Receipt: for captured payments, request `GET /me/payments/{id}/receipt`; if `202 GENERATING`, poll with a short spinner; when ready, show "Download receipt" (opens signed URL).
- Refund state if any, with amount and date.
- Never expose provider secrets.

## 7. Attendance (`/attendance`)

- Today's card mirrors the dashboard attendance panel.
- **Short code entry**: 8 characters, auto-uppercase, monospace, paste-friendly; submits `POST /me/attendance/qr-checkin {short_code}`. QR string paste (`{token}`) is accepted from the QR payload when pasted into the same field.
- **Month calendar**: each day is `VERIFIED` (solid gold/jade marker + legend), `SELF_REPORTED` (hatched marker + legend), empty, or not yet. Keyboard accessible day list or table alternative below.
- **Streak cards**: "Verified streak" in days, "Longest verified streak", "This month: 14 verified · 3 self-reported" — all verified-only metrics explicitly labeled.
- **Leaderboard**: opt-in card; if not opted in, show explanation and display-name form. If opted in, weekly/monthly table of rank, display name, verified days; the member's own row highlighted. Self-reported days are never part of the score.
- Self-report prompt appears here after cutoff if `has_self_report_prompt` and not responded.

## 8. Progress (`/progress`)

- Header: privacy badge ("Private" default, "Summary shared with gym", "Photos shared with gym") + "Manage sharing" control (switch + explanation that the owner can see entries/photos and every access is logged).
- **Measurements**: latest values row (weight, waist, etc.), line chart for selected metric across entries, accessible table toggle, "Add entry" dialog with date (default today, not future), fields and units.
  - Duplicate date → server `409`; show "You already have an entry for this date — edit it instead."
- **Photos**: grid grouped by month, pose labels, signed thumbnail URLs (5-minute TTL; on expiry, refetch automatically), upload flow: choose file → `POST /files/upload-intents {purpose: PROGRESS_PHOTO}` → upload to storage → `POST /files/{id}/complete` → poll READY → `POST /me/progress/photos`. Show processing state; delete requests confirmation and explains it is immediate and private.
- Empty: "No entries yet. Add your first measurement or photo." CTA. If only measurements or only photos exist, the other section shows its own empty state.
- Do not show medical claims, ideal-weight judgments, or diagnosis.

## 9. Workouts (`/workouts`)

- **This week** strip (Mon–Sun) with today highlighted; each day shows session state (`PLANNED`, `COMPLETED`, `MISSED`, `RESCHEDULED`, rest).
- **Today's session** card: split day focus, exercise list (sets × reps, rest), Complete / Miss buttons.
  - Miss opens a small dialog: mark missed with optional reschedule date (future/today) → `POST /me/workouts/sessions/{id}/miss`. Rescheduled shows new date and keeps original as `RESCHEDULED`.
- **Splits**: list of saved splits; create manually or "Plan a split for me" dialog: pick available days (checkboxes Mon–Sun), days per week, "avoid same muscle group on consecutive days" toggle → `POST /me/workouts/splits/generate` → shows applied rules and disclaimer "Planning aid. Not medical or fitness advice."
- Edit/delete split with confirmation; inactive splits retained in history.

## 10. Merchandise (`/merchandise`)

- Product catalogue from `GET /public/merchandise/products`.
- **Layout**: editorial showroom masthead ("Worn with intent.") with My orders action, live 3D study alongside product facts and reserve panel, then derived reference photography (front, back rotated upright, crest detail, back-print detail) explicitly labelled as crops of the supplied source photos. Raw source photos (floor, shadows, upside-down back print) are never shown directly.
- **3D state**: lazy-loaded React Three Fiber / Drei viewer (`MerchandiseModelViewer`) loads the bundled optimized `/merchandise/royal-gym-tee.glb` via `useGLTF` when `slug` is `royal-gym-tee` and the API reports `model_3d_status` unavailable. An approved owner-managed model uses its `model_url`; pending/rejected replacements are never exposed. WebGL absence or a load error shows an honest unavailable state with the reference photography, never a flat plane or primitive. Controls: Front / Back / −45° / +45° buttons with pressed state, drag orbit, scroll/pinch zoom, rotation and zoom sliders, reset, auto-rotate toggle, full keyboard support; reduced motion stops auto-rotation and continuous motion.
- **Variants**: size buttons S–XXL; show availability from server (`available > 0`). Out-of-stock sizes are disabled with label "Out of stock", not hidden. After a successful reservation the catalogue reloads and any previous selection that is still available is preserved.
- **Price and total**: display server variant price and server-computed total after selection; quantity stepper 1–3 (server validates 1–10).
- **Reserve**: `POST /me/merchandise/orders {items}` with `Idempotency-Key`. Success shows pickup code, reservation expiry, status, and "Pay at pickup — the gym will record your payment when you collect it."
- **Orders** (`/merchandise/orders`): list with order number, status badge, total, pickup code for active orders, payment state. Cancel only while `RESERVED`.
- Errors: `INSUFFICIENT_STOCK` ("Size M was just reserved by someone else. Choose another size."), provider/network failure, empty catalog state.

## 11. Support (`/support`)

- **List**: own reports with status badge, category, created date, last update. Empty: "No reports yet" + "Report a problem".
- **New** (`/support/new`): category select, subject, description, optional photo upload (`REPORT_ATTACHMENT`, private), submit. Show file upload errors clearly (type/size/network).
- **Detail** (`/support/[id]`): description, photo with signed URL, timeline of events (created, status changes, owner response), owner response highlighted. If `RESOLVED`, member can confirm/close.
- Copy: no promise of resolution time unless the gym publishes one in knowledge articles.

## 12. Assistant (`/assistant`)

- Persistent label: "Automated assistant — answers from information the gym has published."
- Empty state: explains scope (timings, plans, policies, facilities, equipment, FAQs) and shows starter prompts only if knowledge articles exist. If none are published: "The gym hasn't added answers yet. Ask the front desk for help."
- Thread: user and assistant bubbles; assistant messages show citations (article titles) and a disclaimer for prices/policies ("Check your membership page for your exact dates and price.").
- Unknown question: assistant says it doesn't have that information and suggests asking the gym team (link to support), never invents an answer.
- Input: multiline, Enter sends, Shift+Enter newline, disabled while pending, rate-limit message at 429.
- History sidebar with conversation titles (derived from first message).

## 13. Notifications and preferences (`/notifications`)

- Notifications list with unread indicator (dot + sr-only "Unread"), type label, time, link to the related record. Mark read on open or via "Mark all read".
- Preferences: Push, WhatsApp, SMS, Email toggles with plain explanations (WhatsApp requires opt-in consent; SMS only for transactional messages), quiet hours start/end, language select (English, हिंदी, मराठी, Hinglish).
- Push permission: if browser permission is "default", show "Enable browser notifications" button that registers the service worker and calls `POST /me/devices`. If denied, explain how to re-enable in browser settings and keep in-app notifications working.

## 14. Profile (`/profile`)

- Identity: name, phone (read-only; "To change your phone, contact the gym" for now), email, photo upload (`MEMBER_PHOTO`), date of birth, gender, address, city, emergency contact.
- Sessions: list with created/last seen/IP masked? show device and time, revoke buttons, "Sign out everywhere".
- Leaderboard: opt-in switch and display name (validation: 2–24 chars, not a phone number or email).
- Privacy: progress sharing control; account data request link ("Request my data / delete my account") → `POST` data request endpoint (to be added to API spec if surfaced: `POST /me/data-requests`). Until implemented, show the gym contact instructions honestly rather than a dead button.
- Sign out.

## 15. Cross-cutting member rules

- All dates are formatted in IST (`Asia/Kolkata`) and labeled when ambiguous ("7:12 am IST").
- Status is always label + icon, never colour alone.
- Any 401 → redirect to login preserving `next`.
- Any 403 `MEMBERSHIP_INACTIVE` near check-in → explain membership state and link to `/membership`.
- No screen shows a price, expiry date, or eligibility computed in the browser from incomplete data; use server-provided summaries.
- Reduced motion, keyboard navigation, visible focus, and 200% zoom must work on every screen.
