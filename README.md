# ROYAL GYM — Platform Monorepo

ROYAL GYM is a gym management platform for one premium gym, designed for approximately 1,000 members. It consists of two independent, desktop-first web applications sharing one FastAPI backend and one PostgreSQL database:

- **ROYAL GYM Member** — membership, attendance, payments, progress, merchandise, workouts, and the gym assistant.
- **ROYAL GYM Command Center** — operations, members, attendance, revenue, complaints, merchandise, analytics, ML forecasts, and emergency alerts.

The backend is the single source of truth. The frontend never computes prices, membership eligibility, payment success, or authorization.

## Current status

**The implementation baseline exists, but the product is not production-ready.** Both Next.js applications, the FastAPI backend, SQLAlchemy models/migrations, development scripts, and workflow pages are present. Core unit/API tests and both production frontend builds currently pass; broader acceptance coverage, lint setup, CI, and provider/staging verification remain incomplete. See [PROGRESS.md](docs/PROGRESS.md) and [HANDOFF.md](docs/HANDOFF.md) for exact evidence and next steps.

Read:

- [PROGRESS.md](docs/PROGRESS.md) — what is done, blocked, and next.
- [HANDOFF.md](docs/HANDOFF.md) — current state for the next engineer/agent.
- [SYSTEM_ARCHITECTURE.md](docs/SYSTEM_ARCHITECTURE.md) — architecture and boundaries.
- [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) — complete data model.
- [API_SPECIFICATION.md](docs/API_SPECIFICATION.md) — API boundaries and workflows.
- [SECURITY_MODEL.md](docs/SECURITY_MODEL.md) — threat model and controls.
- [DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) — brand, tokens, interaction patterns.
- [TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) — how completion is proven.

## Repository layout

```text
apps/
  member/                 Next.js member portal
  owner/                  Next.js Command Center
backend/
  api/                    FastAPI modular monolith
  workers/                Celery workers and schedules
  ml/                     scikit-learn crowd forecasting
packages/
  database/               SQLAlchemy models, enums, Alembic migrations
  shared-types/           Generated OpenAPI TypeScript types
  validation/             Client-side Zod form schemas
  ui/                     Shared design system and primitives
infrastructure/            Planned; Compose and deployment assets are not yet present
docs/                     Architecture, API, database, security, design, operations
assets/
  brand/source/           Original supplied logo and T-shirt photographs
.opencode/agents/         Project-local specialist agents
```

## Technology choices

| Layer | Choice |
| --- | --- |
| Member app | Next.js App Router, React, TypeScript, Tailwind CSS |
| Owner app | Next.js App Router, React, TypeScript, Tailwind CSS |
| API | Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2 |
| Database | PostgreSQL 16, Alembic migrations |
| Cache / queue | Redis 7, Celery workers |
| ML | scikit-learn, pandas, joblib |
| Payments | Razorpay (server-authoritative) |
| Push | Firebase Cloud Messaging |
| WhatsApp | Official WhatsApp Business Platform |
| Object storage | Private S3-compatible storage (MinIO locally) |
| 3D | Three.js, React Three Fiber, Drei |
| Charts | Recharts |
| Animation | Motion and GSAP where justified |

## Local prerequisites

The current Windows machine has Node 24, Python 3.11/3.13, `uv`, and Git. Docker is not installed. This workspace has local PostgreSQL and Redis binaries/data under the ignored `.local` directory; they are not installed system-wide and may be stopped between sessions. See [DEPLOYMENT.md](docs/DEPLOYMENT.md) for setup and [PROGRESS.md](docs/PROGRESS.md) for the latest verification.

PowerShell execution policy blocks the `npm` and `opencode` `.ps1` shims on this machine. Use `npm.cmd` and the desktop CLI executable explicitly, or enable a process-scoped execution policy. Do not treat that workaround as part of the application architecture.

## Ground rules

1. No dead buttons, fake payments, fabricated data, or UI-only security.
2. No secrets in source control.
3. Server-side authorization on every object.
4. Transactions for payments, memberships, attendance, stock, and extensions.
5. UTC in storage; `Asia/Kolkata` for business dates.
6. Tests before completion. A rendered page is not a finished workflow.
7. Update `docs/PROGRESS.md` and `docs/HANDOFF.md` at the end of every phase.
8. Preserve the supplied ROYAL GYM identity. Do not substitute generated branding.

## License / ownership

Private project. The supplied logo and T-shirt photographs are original brand assets. Do not publish source photographs until derivatives are approved.
