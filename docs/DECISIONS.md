# DECISIONS - ROYAL GYM

## Frontend Development CSP and Session Recovery (2026-12-25)

- Browser evidence showed Next.js development refresh code failing under the app CSP's `script-src` (`unsafe-eval` violation), preventing hydration. Keep production CSP intact and omit the Next CSP header only in `next dev`; do not add `unsafe-eval`.
- Keep the API request deadline active through response-body consumption so a stalled body cannot bypass the timeout.
- A member session with `must_change_password` must navigate to `/set-password` and provide a visible fallback link rather than remain on a permanent skeleton.

## Phase 1: Database Unavailable Login Fix (2026-12-25)

- Root cause was an incomplete SQLite workaround: `.env` pointed at an empty 0-byte `royal_gym.db`, a root-level `rg_db/` shim shadowed the real database package (`packages/database/rg_db`), and local PostgreSQL/Redis were stopped (rate limiting fails closed with 503).
- Chose the smallest safe fix: prepend repo package paths in `backend/api/app/__init__.py`, restore PostgreSQL URLs in ignored `.env`, clear local `COOKIE_DOMAIN`, start local services, and add the missing `response: Response` parameter to `owner_login`.
- Did not delete the root shim or helper scripts yet; deletions require user approval per operating rules.

## Critical Bug Fix: crowd.py Import Path

### Decision Date: 2026-12-25

### Problem
The `backend/ml/crowd.py` module used `from app.timeutil import ist_today, to_ist, utcnow` which failed because `app` is not a top-level module - it's `backend.api.app`. This prevented the FastAPI server from starting entirely.

### Root Cause
The project has a non-standard layout where `from app.timeutil import ...` works only when pytest runs with its configured `pythonpath` (which adds `backend/api` to `sys.path`). When running the server with uvicorn, this pythonpath is not available, causing an `ImportError` that crashes the server before it can start.

### Solution
Added path resolution logic at the top of `crowd.py` that:
1. Computes the project root from `__file__` location (`backend/`)
2. Checks if `backend/api/app/` exists as a directory
3. If yes, adds `backend/api` to `sys.path` and imports from `app.timeutil`
4. If no, falls back to the default import

This makes the import work in both environments:
- **Pytest**: The existing pythonpath configuration still works
- **Uvicorn/Development**: The dynamically computed path works without any setup

### Files Modified
- `backend/ml/crowd.py` - Added path resolution import logic (critical fix)

### Rationale
The fix is minimal and non-invasive. It doesn't restructure the project or change any other imports. It simply makes the existing import pattern work in more environments by resolving the path at runtime based on the file's location.

### Alternative Considered
Could have changed all `from app.timeutil import ...` imports across the codebase to use absolute imports like `from api.app.timeutil import ...`, but this would require the `api` package to always be on `sys.path`, which isn't guaranteed when running uvicorn without the pytest pythonpath configuration. The dynamic approach is more robust.
