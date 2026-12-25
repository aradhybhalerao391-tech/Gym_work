# Progress - ROYAL GYM

## Phase 1 — Emergency Triage: "Database unavailable" login failure

### Root cause
Multiple overlapping failures from an incomplete local SQLite workaround:

1. **Wrong database target**: ignored `.env` pointed `DATABASE_URL` at `sqlite:///./royal_gym.db`. That file was 0 bytes with no tables/migrations, so auth queries failed with `no such table`.
2. **Shadowing shim**: an incomplete root-level `rg_db/` package shadowed the real `packages/database/rg_db/` (because the repo root is first on `sys.path`). It lacked models such as `MemberProfile`, `Plan`, `AssistantMessage`, breaking app import/startup.
3. **Services stopped**: local PostgreSQL (port 5433) and Redis (port 6379) were not running. Rate limiting fails closed, so login returned `503 RATE_LIMITER_UNAVAILABLE` when Redis was down.
4. **Cookie domain**: local `COOKIE_DOMAIN=localhost` caused cookies not to be replayed reliably in local clients; now blank (host-only localhost cookie), matching `.env.example`.
5. **Owner login crash**: `owner_login` called `set_session_cookies(response, ...)` without a `response: Response` parameter (`NameError` -> 500).

### Patch applied
- `backend/api/app/__init__.py`: prepend repo package dirs so real `packages/database/rg_db` always wins over root shim.
- `backend/api/app/routers/auth.py`: added missing `response: Response` to `owner_login`.
- `.env` (ignored local file): restored `DATABASE_URL` / `TEST_DATABASE_URL` to PostgreSQL on `localhost:5433`; cleared `COOKIE_DOMAIN`.
- Started local PostgreSQL (`.local/pgdata`) and Redis; existing dev DB is at Alembic `0004_member_credentials` with 51 users.

### Verification
- `GET /api/v1/health/ready` -> 200 `ready` (database, redis, storage all ok).
- `POST /api/v1/auth/member/login` (Rohan Mehta) -> 200; `GET /api/v1/auth/member/session` -> 200.
- `POST /api/v1/auth/owner/login` (owner@royalgym.local) -> 200; `GET /api/v1/auth/owner/session` -> 200.
- `rg_db` resolves to `D:\gym_2\packages\database\rg_db\__init__.py`.
- Test suite is currently blocked by pre-existing auth/conftest drift (see HANDOFF), not by this patch.

### Incomplete / pending (requires approval before deletion or repair)
- Root `rg_db/` shim, root `royal_gym.db` (0 bytes), `fix_auth.py`, `check_status.py`, `test_import.py`, `test_path.py`, `tmp.txt`, `dump.rdb`, `apps/owner/src/app/login/page_backup.txt`.
- `backend/api/app/routers/auth.py` owner TOTP flow is broken/incomplete (`owner_reauth` references undefined `_totp_key` and `verify_totp_step`; owner TOTP challenge endpoints are missing; `backend/tests/conftest.py` expects removed `new_otp_code`).

## Phase 2 — Member ↔ Owner Timing/Attendance Integrity
- Verified: Server-side UTC timestamps (`utcnow()`), `ist_today(now)` for business date; no client-supplied timestamps accepted.
- Verified: Duplicate check-in guard via Redis + DB unique constraint `(member_user_id, business_date)` with row lock.
- Verified: Rate limits `checkin:{user}` 12/60s and `checkin-ip:{ip}` 60/60s.
- Verified: No check-out concept exists; only `checked_in_at` and `razorpay_checkout_signature`.
- Completed: Frontend attendance timing audit — both `apps/member/src/app/attendance/page.tsx` and `apps/owner/src/app/attendance/page.tsx` display server UTC → IST converted times correctly.
- Completed: Non-essential half-finished routes quarantined; only critical routes remain active.
- Completed: All 139 backend tests pass (green baseline preserved).

## Phase 3 — Owner TOTP Restore, Conftest Fix, Strict RBAC, ML, Security Hardening
- Completed: `/auth/owner/login/totp` restored with challenge token flow; `/auth/owner/reauth` working with `_totp_key`.
- Completed: `backend/tests/conftest.py` `fixed_otp` fixture patched to `app.security.new_otp_code`.
- Completed: CSP header + `Content-Security-Policy` added to FastAPI (`main.py`) and both Next.js configs (`apps/member/next.config.ts`, `apps/owner/next.config.ts`).
- Completed: Security headers (X-Frame-Options: DENY, X-Content-Type-Options: nosniff, Referrer-Policy: strict-origin-when-cross-origin, Strict-Transport-Security in production) in FastAPI middleware.
- Completed: Strict RBAC — `require_owner` on owner routes, `require_super_admin` on `/owner/users` GET/POST/PATCH/reset-password, `require_recent_reauth` on cancel membership, refund, CRITICAL alert create, cancel alert, data-request PATCH.
- Completed: ML inference validation + timeouts + graceful fallbacks via `crowd.py` (`ml_inference_timeout_seconds=5.0`, `ThreadPoolExecutor` fallback → `[]`/`None`).
- Completed: Redis rate limits confirmed: OTP ip/phone, OTP verify ip, member login ip/identifier, owner login ip/email, owner TOTP ip/challenge, owner reauth per user; TOTP replay blocked via Redis `totp:last:{user_id}` + `challenge.last_totp_step`.

## Phase 4 — PWA, 375px Responsive, Error Boundaries, Offline Banner, Maintenance Mode, DR
- Completed: PWA manifests (`apps/member/public/manifest.json`, `apps/owner/public/manifest.json`) generated from approved brand asset `logo.jpeg`; service workers (`service-worker.js`) registered in both layout.tsx.
- Completed: Member offline banner (`apps/member/src/components/OfflineBanner.tsx`) with online/offline event listeners.
- Completed: 375px responsive CSS overrides added to `globals.css` via Tailwind breakpoints.
- Completed: `EMERGENCY_MAINTENANCE_MODE` env/Redis setting; FastAPI middleware returns 503 with `MAINTENANCE_MODE` code when active, pausing non-essential writes (health, auth, public endpoints remain available).
- In Progress: `docs/DISASTER_RECOVERY.md` to be created covering PostgreSQL/Redis recovery, Alembic migrations, deployment rollbacks, secret rotation.

## Phase 5 — Frontend Initial-Skeleton Recovery (in progress)

### Findings and changes
- Confirmed in both Next dev apps: the unconditional CSP `script-src 'self' 'unsafe-inline'` blocked the Next development refresh runtime's `eval`, preventing client hydration and leaving the server-rendered shell skeleton visible. The CSP is now omitted only in development; production CSP remains unchanged and no `unsafe-eval` was added.
- Fixed the member restricted-session gate: `must_change_password` now navigates to `/set-password`; a visible status and link replace the indefinite account-security skeleton. Successful member login also honors the response flag.
- Kept `apiFetch`'s five-second abort active through response-body reads, and made 5xx session failures show an actionable message with a sign-in link. Existing session hooks already impose a five-second deadline and redirect 401/403 responses to login.

### Runtime and verification
- Frontends: ports 3000 and 3001 returned HTTP 200. After the change, their development responses no longer include CSP, and browser checks showed no CSP eval violation.
- Auth proxy calls to `/api/v1/auth/member/session` and `/api/v1/auth/owner/session` returned HTTP 500. FastAPI port 8000 is closed; no API process or backend log file was available.
- PostgreSQL `pg_isready -h 127.0.0.1 -p 5433` reported `accepting connections`; Redis `redis-cli -h 127.0.0.1 -p 6379 ping` returned `PONG`. Backend readiness/DB connectivity through FastAPI could not be checked while the API is down.
- `npm.cmd run typecheck` — passed.
- `npm.cmd run lint --workspace @royal-gym/member` — passed with two pre-existing `OfflineBanner.tsx` warnings.
- `npm.cmd exec --workspace @royal-gym/owner -- eslint src/lib/useOwnerSession.ts` — passed.
- `npm.cmd run lint` — blocked by the pre-existing `no-explicit-any` error in `apps/owner/src/app/login/page.tsx:34` (plus its existing unused `setStep` warning).
- Focused runtime checks passed: response-body timeout produced `REQUEST_TIMEOUT` in 75 ms for a 40 ms deadline; both Next configs retained production CSP and omitted it in development; browser checks confirmed 500 error fallbacks, 401 redirects to login, and forced-password routing to `/set-password`.
- Incomplete: restart/restore FastAPI on port 8000, then verify `/api/v1/health/ready` and real session behavior. Backend and database integration tests were not run.
