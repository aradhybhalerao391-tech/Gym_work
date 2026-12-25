# Handoff Document

## Current State
- **Backend tests**: 139 tests (pre-existing import errors from OTP removal work; OTP-dependent tests fail as expected)
- **Frontend**: Both Next dev apps hydrate; 5xx session failures show an error state and sign-in link. Restricted member sessions route to `/set-password`.
- **API**: FastAPI is unavailable on `127.0.0.1:8000`; proxied session requests return HTTP 500. PostgreSQL accepts connections on `127.0.0.1:5433`, and Redis responds on `127.0.0.1:6379`.
- **Login**: Real sign-in could not be verified because FastAPI is unavailable.
- **OTP/TOTP**: Removed from auth system; keeping email/username + password only

## Current Incident — Initial Loading Skeleton (2026-12-25)

- Live owner browser evidence showed Next.js dev refresh code blocked by the unconditional CSP `script-src 'self' 'unsafe-inline'`. The client bundle failed before hydration, leaving the initial server-rendered skeleton visible.
- A member-only permanent skeleton also existed for `must_change_password`: `MemberShell` displayed a skeleton without navigating, and login ignored the successful response flag. Both now route to `/set-password`, with a visible status/link fallback.
- `apiFetch` cleared its five-second timeout after response headers but before `response.text()`. The timeout now covers body reads. Existing session-hook hard timeouts and 401/403 login redirects remain; 5xx session errors now show an actionable message.
- The CSP is omitted only for `next dev`; production CSP stays strict and no `unsafe-eval` was added.
- Verification: both browser apps showed the 5xx fallback and redirected 401s to login; a restricted-session browser check navigated to `/set-password`; `npm.cmd run typecheck` passed. Member lint and targeted owner-hook lint passed. Full lint remains blocked by the existing `any` error in `apps/owner/src/app/login/page.tsx:34`.
- Runtime blocker: FastAPI and its health routes were unavailable; no backend process/log was available. PostgreSQL and Redis listeners were reachable, but their connectivity through FastAPI is unverified.

## Historical Fix — Member Dashboard Data Loader

**Root Cause**: `apps/member/src/app/page.tsx` `load()` function missing `setLoading(false)` in success path.

**Fix**: Added `finally { setLoading(false) }` block to ensure loading state always clears.

**File**: `apps/member/src/app/page.tsx`, lines 131-155

**Before**:
```javascript
const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    const timeout = setTimeout(() => { ... }, 5000);
    try {
      const [dash, planList] = await Promise.all([...]);
      clearTimeout(timeout);
      setData(dash);
      setPlans(planList);
    } catch (err) {
      clearTimeout(timeout);
      setError(...);
    }
  }, []);
```

**After**:
```javascript
const load = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    const timeout = setTimeout(() => { ... }, 5000);
    try {
      const [dash, planList] = await Promise.all([...]);
      clearTimeout(timeout);
      setData(dash);
      setPlans(planList);
    } catch (err) {
      clearTimeout(timeout);
      setError(...);
    } finally {
      setLoading(false);
    }
  }, []);
```

## Known Issues / Blockers

1. **Backend test import errors**: `security.py` missing `password_needs_rehash` function (from OTP removal work). Tests need security.py restored to full state.
2. **OTP-dependent tests**: 21 tests (`test_auth01`-`test_auth13`, `test_att01`-`test_att18`) fail because they expect OTP code "135790" but the system was partially modified. These tests were designed for the OTP system.
3. **FastAPI unavailable locally**: Port 8000 is closed, so auth/readiness requests return 500 and backend integration behavior remains unverified. PostgreSQL (5433) and Redis (6379) are reachable.

## Next Steps

1. Restore FastAPI on port 8000 and verify `/api/v1/health/ready` plus real member/owner session endpoints.
2. Verify `npm.cmd run build` for both frontend apps
3. Run `ruff check .` for Python linting and reconcile the documented test/import drift separately.
4. Document any remaining OTP test failures as expected (tests designed for OTP system)