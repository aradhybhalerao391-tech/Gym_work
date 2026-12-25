# ROYAL GYM — Agent Instructions

This file is the shared operating contract for every coding agent working in this repository. Read it before changing anything.

## 1. Product boundaries

- Two independent web apps: `apps/member` and `apps/owner`.
- One backend deployable: `backend/api` plus workers from the same codebase.
- One PostgreSQL database, Redis for cache/queue, private object storage.
- The backend is the authoritative source of business logic and data.
- The frontend may validate for user experience, but it never authorizes, computes prices, activates memberships, or declares payments successful.
- Modular monolith. Do not add microservices, Kubernetes, or event buses without a measured requirement.
- Initial target is desktop. Do not break the architecture for a future mobile/PWA phase, but do not spend this phase on mobile polish.

## 2. Non-negotiables

1. No dead buttons, fake payment flows, fabricated data, or placeholder success states.
2. No secrets, tokens, real OTPs, or production credentials in the repository or logs.
3. Every sensitive action is authorized on the server and audited.
4. Payments, membership activation, attendance, stock, and extensions use explicit transactions.
5. A member cannot read another member's private information. A trainer has only explicitly assigned scope. A member cannot use owner routes.
6. Self-reported attendance is never presented as verified attendance.
7. Expired QR tokens and duplicate attendance are rejected by the backend.
8. Duplicate payment webhooks cannot extend a membership twice.
9. Progress photos and report attachments are private; access is authorized and short-lived.
10. Time is stored in UTC. Membership and attendance business dates use `Asia/Kolkata`.
11. A feature is complete only when its real workflow, validation, failure paths, authorization, and tests pass.
12. Update `docs/PROGRESS.md` and `docs/HANDOFF.md` after every phase.

## 3. Read order

Before implementation:

1. `docs/PROJECT_OVERVIEW.md`
2. `docs/PRODUCT_REQUIREMENTS.md`
3. `docs/SYSTEM_ARCHITECTURE.md`
4. `docs/DATABASE_SCHEMA.md`
5. `docs/API_SPECIFICATION.md`
6. `docs/SECURITY_MODEL.md`
7. `docs/DESIGN_SYSTEM.md`
8. `docs/TESTING_STRATEGY.md`
9. `docs/DECISIONS.md`
10. The existing code and migrations for the area you are changing.

Do not rely on this conversation as documentation. If it is not written down, it is not available to the next agent.

## 4. Specialist agent routing

Project-local agents live in `.opencode/agents/`. Use them through the `subagent` tool. The primary agent reconciles conflicting recommendations and owns the final edit.

| Agent | Responsibility | Model | Verified |
| --- | --- | --- | --- |
| `architect` | Architecture, database, integrations, tradeoffs | `google/gemini-helium#high` | Live smoke test passed after provider retries; high-demand risk. Read-only. |
| `frontend-design` | Member/owner UI, shared UI, accessibility, motion | `opencode/muse-ember-1.1-free#high` | Live smoke test passed. |
| `backend-engineer` | FastAPI, PostgreSQL, payments, auth, business logic | `opencode/deepseek-v4.1-flash-free#high` | Live smoke test passed. |
| `security-auditor` | Threat modelling and security review | `opencode/subq-savant-1.4-free#high` | Live smoke test passed; model is beta. Read-only. |
| `machine-learning` | Crowd data, features, models, evaluation | `opencode/hy4-flash-free#high` | Live smoke test passed. |
| `qa-engineer` | Unit, integration, E2E, authorization, payment tests | `opencode/nemotron-3.5-super-vl-free#high` | Live smoke test passed. Vision-capable for UI evidence. |
| `code-reviewer` | Correctness, complexity, acceptance, regressions | `opencode/subq-savant-1.4-free#high` | Live smoke test passed; model is beta. Read-only. |

### Routing rules

- Do not launch multiple agents to edit the same files concurrently.
- Architecture, security, and review agents are read-only.
- Frontend and backend agents have disjoint edit scopes.
- QA may edit tests only; it must not change production code to make a test pass.
- If a specialist model fails or is unavailable, report it and use the verified fallback: `opencode/muse-ember-1.1-free#high` for general work, `opencode/subq-savant-1.4-free#high` for reasoning-heavy work. Do not silently switch to an unverified model.
- The primary agent reconciles disagreements and is responsible for the final implementation and evidence.
- Do not assign a model merely because its name is familiar. Verify the exact provider/model/variant against the live registry and a smoke test before use.

### Known model limitations

- `deepseek/deepseek-v4-pro` is listed but the account has insufficient balance.
- Google models are listed; `gemini-helium#high` works but can spend minutes retrying under high demand; `gemini-3.8-flash#high` failed the smoke test with high-demand errors.
- No requested design skill (`frontend-design`, `ui-ux-pro-max`, `design-taste-frontend`, `unslop`, `emil-design-eng`, `web-design-guidelines`, `vercel-react-best-practices`, `impeccable`) is installed. Do not claim to have used one. Use the documented design system and engineering judgment.
- Installed skills: `opencode`, `report`, `browser`, `reverse-engineer-anything`. Load them only when relevant.

## 5. Environment commands

Use the Windows-safe commands on this machine:

```powershell
npm.cmd install
npm.cmd run dev:member
npm.cmd run dev:owner
npm.cmd run test
uv sync
uv run pytest
uv run ruff check .
```

OpenCode CLI (desktop install):

```powershell
& 'C:\Users\Asus\AppData\Roaming\ai.opencode.desktop\cli\2.4.6-x64\opencode-cli.exe' api get /api/info
```

The `npm.ps1` and `opencode.ps1` shims are blocked by execution policy. Use `.cmd` or the explicit executable. Do not change the machine-wide execution policy as part of the project.

## 6. Local dependency status

| Dependency | Status | Impact |
| --- | --- | --- |
| Node 24 | Installed | Frontend can run |
| npm 12 | Installed (`npm.cmd`) | Use `.cmd` |
| Python 3.13 | Installed via `py`/Store | Use `uv` to pin |
| `uv` 0.12.2 | Installed | Python workspace |
| Git | Installed | Version control |
| Docker | Not installed | No local containers |
| PostgreSQL | Not installed | Integration tests blocked |
| Redis | Not installed | Workers/rate-limit integration blocked |
| WSL | Service present, no distro | Not usable yet |

Do not claim PostgreSQL/Redis integration tests passed until they actually run. Unit tests that do not need them may run.

## 7. Definition of done

A feature is complete only when:

- Requirements and acceptance criteria are documented.
- Data model and migration exist.
- Backend service and API contract exist.
- Authorization is enforced server-side.
- Input validation and error handling exist.
- Frontend uses the real API and handles loading/empty/error/unavailable states.
- Sensitive actions produce audit records.
- Unit, integration, authorization, and relevant E2E tests pass.
- The workflow has been exercised, not just rendered.
- Documentation and progress/handoff are updated.

## 8. Code and design conventions

- TypeScript strict mode. No `any` without a documented reason.
- Python type hints everywhere; Pydantic v2 for boundaries; SQLAlchemy 2 typed models.
- Prefer small, explicit modules over generic frameworks.
- Do not add a dependency without a concrete use case and a note in `docs/DECISIONS.md`.
- Reuse tokens and primitives from `packages/ui`; do not duplicate brand values.
- Member UI: premium, personal, editorial, restrained. Owner UI: dense, analytical, keyboard-efficient.
- Accessibility is required: semantic HTML, labels, focus, contrast, reduced motion, no color-only status.
- Motion must clarify state or hierarchy; never block work.
- No generated logo, fake product photography, invented facilities, trainers, testimonials, or quotes.

## 9. Brand and asset constraints

- Use `assets/brand/source/logo.jpeg`, `tshirt-front.jpeg`, and `tshirt-back.jpeg`.
- The shirt photographs are raw: floor, feet, shadows, and an upside-down back print are present. They are source material, not finished product renders.
- The supplied T-shirt GLB is bundled for the `royal-gym-tee` member preview as an optimized derivative at `apps/member/public/merchandise/royal-gym-tee.glb`; preserve the supplied source bytes. Do not present a flat image or primitive as a realistic 3D garment. Owner-uploaded model replacements remain unavailable until explicitly approved by the backend.
- Preserve the original bytes. Derivatives belong in a generated/public location and must be reviewed.

## 10. Handoff discipline

At the end of each phase:

1. Run the available checks and record exact commands/results.
2. Update `docs/PROGRESS.md` with completed, incomplete, and blocked work.
3. Update `docs/HANDOFF.md` with the current state and next action.
4. Update `docs/DECISIONS.md` for any non-obvious decision.
5. Do not mark a phase complete if its acceptance tests did not run.
