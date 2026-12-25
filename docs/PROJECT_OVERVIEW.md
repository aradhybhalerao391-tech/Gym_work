# ROYAL GYM — Project Overview

## What this is

ROYAL GYM is a single-location premium gym in India. This repository builds the digital operating system for that gym: a member portal and an owner command center backed by one authoritative API.

The product replaces ad-hoc registers, WhatsApp payment screenshots, and spreadsheet attendance with a system that records the real workflow. It is not a marketing site, a demo, or a template.

## Users

| User | What they need |
| --- | --- |
| Member | Join, renew, check in, see remaining days, raise problems, track progress, follow a workout plan, reserve merchandise, receive reminders. |
| Owner | See the gym's state in seconds, manage members and payments, verify attendance honestly, resolve complaints, run merchandise, read analytics and crowd forecasts, send emergency alerts. |
| Trainer (future) | View only explicitly assigned members and their training information. No payments, analytics, or emergency controls. |
| Super admin (rare) | Manage owner accounts, system settings, and full audit access. |

## Product principles

1. **Truth over polish.** A status shown to a member or owner must come from a recorded fact. No placeholder metrics, fake payments, or invented activity.
2. **The backend decides.** Prices, plan duration, membership dates, payment success, attendance validity, and authorization are server-side. The browser is an input and presentation layer.
3. **Two personalities, one system.** The member app is personal, editorial, and calm. The owner app is dense, fast, and keyboard-friendly. They share tokens and primitives, not layouts.
4. **Honest edges.** When a provider, asset, or dependency is unavailable, the UI says so and the workflow stops safely. It does not pretend.
5. **Operable by one gym.** Optimize for 1,000 members and a small staff, not hypothetical scale.

## Core journeys

### Owner

1. Land in the Imperial Noir Command Center, scan live metrics, and create a member with a one-time username and temporary password (or reset credentials / revoke sessions from the member's Security tab).
2. Track members, memberships, attendance, payments, merchandise orders, complaints, analytics, crowd forecasts and announcements.

### Member

1. Register with name and phone, verify an OTP (or sign in with club-issued username and temporary password, then set a personal strong password), and land on a dashboard with no active membership.
2. Choose Monthly (₹700 / 30 days) or Quarterly (₹2,000 / 90 days), pay through Razorpay, and see the membership activate only after server verification.
3. Check in with the rotating gym QR or its short code. See verified attendance and streak.
4. Receive an evening prompt if no verified attendance exists; answer honestly. Self-reported attendance is labeled as such.
5. Renew before expiry; the new period starts after the current one ends.
6. Report a problem with an optional photo and follow its status.
7. Record weight/measurements and private progress photos; choose whether to share progress with the owner.
8. Build a transparent workout split, complete or miss sessions, and reschedule without losing history.
9. Reserve a T-shirt in a size; pay at pickup; the owner records the offline payment.
10. Read the quote of the day, manage notification preferences, and ask the gym assistant about timings, plans, and policies.

### Owner

1. Sign in with email, password, and TOTP.
2. See registered members, active/expired memberships, today's verified and self-reported attendance, captured revenue, expiring memberships, new complaints, and pending orders.
3. Search a member, inspect their history, grant an audited extension, suspend, or record an offline payment.
4. Generate a rotating check-in QR with a countdown and short code.
5. Verify or reject disputed attendance explicitly; self-reports never silently become verified.
6. Reconcile payments, issue refunds through the provider, and review mismatches.
7. Manage plans, prices, stock, orders, quotes, and announcements.
8. Read attendance/revenue/retention analytics and a crowd forecast that states its data sufficiency and error.
9. Send an emergency alert through push and WhatsApp with delivery tracking and retries.
10. Review the audit log for sensitive actions.

## Scope of the first release

In scope:

- Member OTP auth, profile, membership, payments, receipts, attendance, self-report, streaks, leaderboard, reports, merchandise reservation, progress, workout splits, quotes, notifications, assistant.
- Owner auth with TOTP, dashboard, member management, plans, payments, attendance/QR, reports, merchandise/stock, quotes, analytics, crowd forecasting, emergency alerts, audit.
- One gym, INR, `Asia/Kolkata`, private file storage, background jobs, transactional outbox.

Explicitly deferred:

- Public marketing site.
- Native mobile apps, PWA install, mobile camera scanning.
- Multi-branch tenancy.
- Trainer portal UI (schema and authorization prepared).
- Turnstile/biometric hardware.
- Class booking, payroll, accounting.
- Online merchandise payment (pickup payment first).
- Real LLM dependency; the assistant is template/retrieval-based and says so.
- Additional merchandise models beyond the bundled ROYAL GYM T-shirt preview.

## Success criteria

- A member can complete registration → payment → activation → check-in → renewal without staff intervention, with every state verified server-side.
- An owner can answer "how is the gym doing today?" from one screen, and every sensitive action is attributable in the audit log.
- A member cannot read another member's private data, use owner routes, reuse an expired QR, or double-count attendance.
- A duplicate payment webhook cannot extend a membership twice.
- Private progress photos and report attachments cannot be fetched without authorization.
- The system states `INSUFFICIENT_DATA` rather than inventing a crowd prediction.
- All tests that can run locally pass, and blocked integration tests are named with the exact missing dependency.

## Constraints

- Desktop-first (1280–1440 px primary), responsive down to tablet without breaking.
- Windows development machine without Docker, PostgreSQL, or Redis. Integration tests require provisioning or CI; this is recorded, not hidden.
- No live Razorpay/SMS/WhatsApp/FCM/storage credentials. Development uses deterministic fake adapters.
- The supplied brand assets are the only authentic imagery. No generated logo, fake facility photos, trainers, or testimonials.
- The eight requested frontend design skills are not installed. The design system and engineering judgment are the basis; no skill usage is claimed.

## Documentation map

| Document | Purpose |
| --- | --- |
| `PRODUCT_REQUIREMENTS.md` | Scope, acceptance criteria, assumptions |
| `SYSTEM_ARCHITECTURE.md` | Boundaries, modules, transactions, deployment shape |
| `DATABASE_SCHEMA.md` | Tables, constraints, indexes, migration order |
| `API_SPECIFICATION.md` | Endpoints, contracts, errors, idempotency |
| `SECURITY_MODEL.md` | Threat model, authorization matrix, controls |
| `DESIGN_SYSTEM.md` | Brand, tokens, components, interaction patterns |
| `MEMBER_USER_FLOWS.md` | Member screens and state transitions |
| `OWNER_USER_FLOWS.md` | Owner screens and operational flows |
| `TESTING_STRATEGY.md` | Test layers, fixtures, CI gates, evidence |
| `DECISIONS.md` | Architecture decision records |
| `DEPLOYMENT.md` | Local setup, release, backup, runbook |
| `PROGRESS.md` | What is done, blocked, next |
| `HANDOFF.md` | Current state for the next engineer |
