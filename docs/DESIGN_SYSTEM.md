# ROYAL GYM — Design System

Status: Updated 25 December 2026 — **Imperial Noir** redesign implemented across `packages/ui`, `apps/member` and `apps/owner`. This is the authoritative visual and interaction language for both apps. Tokens live in `packages/ui/src/tokens.css`; apps consume tokens and primitives, never hard-coded brand values.

The eight requested design skills (`frontend-design`, `ui-ux-pro-max`, `design-taste-frontend`, `unslop`, `emil-design-eng`, `web-design-guidelines`, `vercel-react-best-practices`, `impeccable`) are **not installed** in the OpenCode environment. No skill-based design process is claimed. The `frontend-design` project agent was also unavailable during the redesign (provider free-usage limit), so the redesign was executed directly by the primary agent. This system builds on the prior ROYAL GYM research in the separate `royal-gym-v2` repository and the supplied brand originals.

## 1. Design idea

**Imperial Noir.** Midnight black (`#08090B`) as the room, metallic gold (`#E5B94F`) as the only light, warm ivory (`#F5F0E6`) as the editorial voice, graphite (`#25272B`) for structure. The mood is a private members' club after hours: disciplined, confident, expensive through restraint rather than ornament.

Two personalities:

- **Member app — "your gym, privately."** Editorial and spacious. Cormorant Garamond display serif with italic gold emphasis on key phrases, Manrope for UI and body, Bebas Neue for monumental numerals. One focal idea per screen, numbered/eyebrow section markers, generous vertical rhythm, photography presented in disciplined frames. Motion is intentional: GSAP entrances and scroll reveals, subtle image drift, restrained hover states.
- **Owner app — "the floor at a glance."** Dense, fast, keyboard-first Command Center. Grouped sidebar, `Ctrl K` jump palette, `G`-then-letter section shortcuts, live IST clock, tabular numerals, count-up statistics and short reveal/entrance motion via `motion`. Gold marks active navigation, primary action and focus only.

They share tokens and primitives. They do **not** share page layouts.

### What we avoid

- Generic AI-dashboard patterns: grids of identical cards, purple/blue gradients, glassmorphism, glowing borders, floating blobs, emoji navigation, fake charts.
- Decorative pills everywhere; pills are reserved for statuses and filters.
- Invented photography, fake trainers, fake testimonials, invented facilities, generated logos.
- Animation that delays work, scroll-jacking, parallax on data screens, motion without meaning.
- Mobile-first decorative hero layouts at desktop sizes. Initial target is desktop (1280–1440 px). Layouts must remain usable at narrower widths but mobile polish is deferred.

## 2. Colour

Imperial Noir palette (implemented in `packages/ui/src/tokens.css`):

| Token | Hex | Role |
| --- | --- | --- |
| `--rg-midnight` / `--rg-obsidian` | `#08090B` | Page background, darkest surface |
| `--rg-ink` | `#0B0C0F` | Inset surface, deepest wells |
| `--rg-charcoal` | `#141518` | Raised surfaces, inputs, table headers |
| `--rg-graphite` | `#25272B` | Dividers, quiet ornament, scrollbar thumb |
| `--rg-gold` | `#E5B94F` | Primary actions, selection, focus, key emphasis |
| `--rg-gold-hover` | `#F2CC70` | Hover state for gold actions |
| `--rg-royal-gold` | `#B8862B` | Secondary gold, eyebrows, ornamental marks |
| `--rg-ivory` | `#F5F0E6` | Primary text on dark |
| `--rg-ivory-dim` | `#D8D2C5` | Secondary headings and softened text |
| `--rg-stone` | `#A19B8E` | Secondary text, metadata, labels |
| `--rg-stone-dim` | `#726E64` | Quiet labels and disabled metadata (never body copy) |
| `--rg-bronze` | `#7C5A22` | Decorative rules, dividers, quiet ornament only |

Legacy token names (`--rg-obsidian`, `--rg-charcoal`, `--rg-gold`, `--rg-ivory`, `--rg-stone`, `--rg-bronze`) remain as aliases in `tokens.css` so older components inherit the palette; new code uses the Imperial Noir names.

Contrast ratios (measured, WCAG 2.x):

| Pair | Ratio | Use |
| --- | --- | --- |
| Ivory on Midnight | 17.54:1 | Body text |
| Ivory on Raised (`#0F1013`) | 16.75:1 | Text on panels |
| Ivory on Elevated (`#15161A`) | 15.92:1 | Text on dialogs, menus |
| Stone on Midnight | 7.20:1 | Secondary text, AA normal |
| Stone on Raised | 6.88:1 | Secondary text on panels, AA normal |
| Gold on Midnight | 10.80:1 | Links, emphasized labels |
| Gold on Raised | 10.31:1 | Emphasis on panels |
| Midnight on Gold | 10.80:1 | Primary button label |
| Royal Gold on Midnight | 6.15:1 | Eyebrows, section markers |
| Stone-dim on Midnight | 3.92:1 | Metadata/large text only — not body copy |
| Bronze on Midnight | 3.17:1 | Decorative rules only — **never text** |
| Ivory on Crimson | 8.98:1 | Emergency banner text |

### Functional status colours

Status colours are separate from brand gold and always pair with a text label and icon/shape. Never colour alone.

| Token | Hex | On Midnight | Meaning |
| --- | --- | --- | --- |
| `--rg-success` | `#8CB89A` | 8.95:1 | Verified attendance, active, paid, resolved, published |
| `--rg-warning` | `#E4A857` | 9.52:1 | Expiring, pending review, self-reported, scheduled attention |
| `--rg-danger` | `#E27C7C` | 7.03:1 | Rejected, failed, suspended, destructive, open complaint |
| `--rg-info` | `#93B3D4` | 9.14:1 | Scheduled, in-review, informational |
| `--rg-crimson` | `#7A1F2B` | — | Emergency banner surface with Ivory text |

Gold is **not** used for success or warning; it is brand and action. Crimson is a surface, not a text colour.

### Usage ratios

- ~72% Midnight/Ink/Charcoal surfaces.
- ~18% Ivory/Stone text.
- ~8% Gold accents (one primary action per region, active nav, key numeral, focus ring).
- ~2% status colours, only where status exists.
- Hairline borders are 1 px at low opacity; no gold outlines around every card, no glow effects, no glassmorphism.

### Surfaces and borders

| Token | Value |
| --- | --- |
| `--rg-surface` | Midnight `#08090B` |
| `--rg-surface-raised` | `#0F1013` |
| `--rg-surface-elevated` | `#15161A` |
| `--rg-surface-inset` | `#0A0B0D` |
| `--rg-surface-hover` | `#18191D` |
| `--rg-border` | `rgba(245, 240, 230, 0.085)` |
| `--rg-border-strong` | `rgba(245, 240, 230, 0.17)` |
| `--rg-border-gold` | `rgba(229, 185, 79, 0.38)` |
| `--rg-gold-wash` | `rgba(229, 185, 79, 0.075)` |
| `--rg-overlay` | `rgba(3, 4, 5, 0.80)` |
| `--rg-focus` | Gold `#E5B94F`, 2 px ring, 2 px offset |

## 3. Typography

All fonts are **self-hosted** in `apps/member/public/fonts/` and `apps/owner/public/fonts/` and loaded through local `@font-face` rules in each app's `globals.css` (`display: swap`). There is no `next/font/google` network dependency at build time.

| Role | Family | Utility / Notes |
| --- | --- | --- |
| Display / editorial headlines | **Cormorant Garamond** (500–700 + 500 italic) | `.rg-display` for page titles and hero statements; `.rg-serif-italic` for the italic gold emphasis phrase. Never body copy. |
| UI and body | **Manrope** (400–800) | Default sans. Labels, tables, forms, navigation, prose. |
| Athletic condensed numerals / wordmark strips | **Bebas Neue** | `.rg-numeric` for monumental numerals and condensed statements; never sentences. |
| Codes, receipts, tokens, shortcuts, metadata | System monospace stack | `.rg-mono`: `ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace`. |

### Scale (desktop)

| Role | Size / line-height | Use |
| --- | --- | --- |
| `display-xl` | clamp 48–72 / 1.0 | Member hero statements, dashboard greeting |
| `display-lg` | clamp 40–56 / 1.02 | Page titles (`h1` on member and owner pages) |
| `display-md` | 28–36 / 1.1 | Section headings inside panels |
| `eyebrow` | 11 / 16, 700, tracking 0.2em, uppercase, Royal Gold | Section markers with leading rule |
| `title` | 18–20 / 28, 600 | Card and panel titles |
| `body` | 14–15 / 24, 400 | Default UI text |
| `body-strong` | 15 / 24, 700 | Emphasis |
| `label` | 11–13 / 18, 600 | Field labels, nav, table headers |
| `caption` | 12 / 16, 500 | Metadata, helper text (Stone) |
| `numeric` | Bebas Neue `.rg-numeric` + `.rg-tnum` | KPI figures, streaks, days remaining |
| `mono` | 12–13 / 20 | Codes, IDs, usernames |

Rules: max line length 68ch for prose; owner tables 13 px; member body 15–16 px; never below 11 px for meaningful text. Tabular numerals (`.rg-tnum`) on all figures.

## 4. Space, shape, depth

- Spacing base 4 px: `2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96`.
- Radii: `--rg-radius-xs: 2px` (editorial images), `--rg-radius-sm: 4px` (inputs, badges), `--rg-radius-md: 8px` (buttons, small panels), `--rg-radius-lg: 14px` (dialogs, large panels). Pills (`999px`) only for filter chips/status tags where needed, not for layout.
- Borders over shadows. Elevation is expressed by border + surface step.
- Shadows only for overlays: `0 24px 64px rgba(0, 0, 0, 0.55)`.
- Member layout: max content width 1120 px centered, 12-column grid, 32 px gutters, section rhythm 48–96 px. Owner layout: fluid, 248 px sidebar, 24 px content padding, 12 px table row density.
- Breakpoints: `>=1440` wide desktop, `1280` primary desktop, `1024` compact desktop, `768` tablet (sidebar collapses to drawer), `<768` functional single column without mobile-specific features.

## 5. Motion

| Token | Value | Use |
| --- | --- | --- |
| `--rg-dur-fast` | 140 ms | Hover, focus, press feedback |
| `--rg-dur-base` | 200 ms | Dropdowns, tooltips, toggles |
| `--rg-dur-moderate` | 320 ms | Dialogs, drawers, toasts |
| `--rg-dur-slow` | 520 ms | Section reveals, hero entrances |
| `--rg-ease` | `cubic-bezier(0.22, 1, 0.36, 1)` | Default deceleration |
| `--rg-ease-in-out` | `cubic-bezier(0.65, 0, 0.35, 1)` | Symmetric transitions |

- Motion must clarify state or hierarchy. No parallax on data tables, no looping decorative animation on data screens, no confetti, no scroll-jacking. Reveals run once when content enters the viewport.
- `prefers-reduced-motion: reduce` is handled by the shared wrappers (`Reveal`, `CountUp`, member GSAP setup) and the CSS reset: transforms, page reveals, image drift, count-up interpolation and auto-rotation stop; content is shown immediately and the numeric countdown remains primary. Nothing becomes unusable.
- **Member app** uses `gsap` + `ScrollTrigger` for editorial entrances: hero/greeting reveal, section eyebrow/rule draw, staggered scroll reveals and subtle image drift in the merchandise showroom. `motion` (React `motion/react`) handles state transitions and toast/overlay presence. All animations are disposed on unmount and scoped with `gsap.context` / `matchMedia`.
- **Owner app** uses `motion` only: `Reveal` for short section entrances, `CountUp` for KPI figures (animating from 0 on mount, never masking the server value for assistive tech — the final value is rendered in the DOM), sidebar active-indicator transition, dialog/toast presence. Data tables never animate rows. No animation runtime on critical tables.
- The rotating QR countdown shows a numeric seconds label in addition to any ring; the ring is never the only signal.

## 6. Brand assets

Source originals (never overwrite) live in `assets/brand/source/`:

| Asset | Use | Constraint |
| --- | --- | --- |
| `logo.jpeg` | Full brand moment, login, sidebar brand mark, empty states | Circular gold lion on dark disc. Use as supplied; no re-drawing, recolouring or recreation. |
| `tshirt-front.jpeg` | Merchandise reference photography | Raw photo: visible floor, shadows, camera stamp. Never shown raw publicly; public pages use cropped derivatives. |
| `tshirt-back.jpeg` | Merchandise reference photography | Garment is upside down in the source. Rotate/rectify only in an approved derivative. |

Derivatives (generated with Pillow, originals preserved byte-for-byte):

- `apps/member/public/brand/derived/` and `apps/owner/public/brand/derived/`: `tshirt-front.jpg`, `tshirt-back.jpg` (back print rotated upright), `crest-detail.jpg`, `back-print-detail.jpg`. The generator lives outside tracked code at `.local/make_derivatives.py`; originals remain in `assets/brand/source/`.
- The supplied UV-mapped T-shirt GLB is bundled as an optimized derivative at `apps/member/public/merchandise/royal-gym-tee.glb` (3.14 MB, WebP textures, meshopt compression, no animations); the original 65.24 MB source bytes remain unchanged.
- The bundled T-shirt GLB powers a lazy-loaded Three.js / React Three Fiber / Drei viewer (`apps/member/src/components/MerchandiseModelViewer.tsx`) on the member merchandise page. It renders the real mesh with its actual front/back UV-mapped designs and supports front/back/45° buttons, drag-to-orbit, scroll/pinch zoom, rotation and zoom sliders, reset, slow auto-rotate, keyboard controls and reduced-motion behaviour. A WebGL check and error boundary show an honest unavailable state; a flat photo, plane or primitive is never presented as the 3D garment.
- The backend reports `model_3d_status` (`UNAVAILABLE` unless an `APPROVED` product model record exists) and never exposes unapproved uploads. Owner-uploaded replacements remain unavailable until explicitly approved by the backend.
- Favicon/app icons may use a tight crop of the lion disc once reviewed at 16/32/48 px.
- Do **not** run image generation for logos, apparel, facilities, trainers, or product renders. The brand is the supplied artwork only.

## 7. Components (`packages/ui`)

Every component has states for default, hover, focus-visible, active, disabled, loading, error, and where relevant empty/unavailable. Primitives are unstyled-logic + token-based classes; no component library with a conflicting design language.

### Foundations

- `BrandMark` (full logo, compact crop, wordmark text)
- `Button` variants: `primary` (gold fill, obsidian text), `secondary` (transparent, gold border/text), `ghost` (text only), `danger` (rose text/border; crimson fill only in confirmation), `quiet` (Stone text). Sizes `sm/md/lg`. Loading state keeps width and shows a spinner with accessible label.
- `IconButton` (label required, 36–40 px target; 44 px in member app)
- `Link`, `Field`, `Input`, `Textarea`, `Select`, `Checkbox`, `Radio`, `Switch`, `NumberStepper`, `OTPInput` (6 cells, paste-friendly, numeric keyboard hints), `PhoneInput` (+91 default), `SearchInput`, `DatePicker` (IST display), `FileDropzone` (type/size hints, progress, error), `TagInput`.
- `StatusBadge` — icon + label + tone; never colour-only. Canonical map:

| Domain value | Tone | Icon/label |
| --- | --- | --- |
| `VERIFIED` | success | check, "Verified" |
| `SELF_REPORTED` | warning | pencil, "Self-reported" |
| `PENDING` | info | clock, "Pending" |
| `REJECTED` | danger | x, "Rejected" |
| `ACTIVE` | success | check, "Active" |
| `SCHEDULED` | info | calendar, "Scheduled" |
| `SUSPENDED` | danger | pause, "Suspended" |
| `EXPIRED` | stone | minus-circle, "Expired" |
| `CANCELLED` | stone | slash, "Cancelled" |
| `CAPTURED` | success | check, "Captured" |
| `FAILED` | danger | x, "Failed" |
| `CREATED`/`PENDING` payment | info | clock |
| `REFUNDED`/`PARTIALLY_REFUNDED` | stone/warning | rotate-left |
| `OFFLINE` | neutral gold outline + label "Offline · recorded by owner" | |

- `Panel` (Charcoal, 1 px border, optional header/footer), `SectionHeader` (eyebrow, title, description, actions), `Divider`, `Rule` (Bronze 1 px), `KeyValueList`, `Stat` (label, value, delta, context; value tabular), `Numeral` (display-font large number with unit), `Kbd`, `Avatar` (photo or initials; no generated portraits), `Tooltip`.
- `Tabs` (underline, keyboard arrows), `SegmentedControl`, `Pagination` (cursor-based "Load more" with count/context; no page numbers if cursor), `FilterBar` (URL-synced filters, clear-all), `DataTable` (sticky header, sortable columns with aria-sort, row selection only when actions exist, empty/loading/error states, keyboard row focus), `DefinitionList`, `Timeline`, `Accordion` (native `<details>` where possible).
- `Dialog` (focus trap, Escape closes, returns focus, aria-labelledby/describedby), `ConfirmDialog`, `SensitiveActionDialog` (reason field, re-auth prompt when required, explicit consequence text, typed confirmation only for destructive plan changes/cancellation), `Drawer`, `Popover`, `CommandMenu` (owner keyboard palette), `Toast` (aria-live polite; errors assertive; never the only way to see an error).
- `EmptyState` (icon, honest explanation, one action where available), `ErrorState` (what failed, request ID, retry), `UnavailableState` (e.g. provider not configured, 3D mesh missing), `Skeleton` (layout-preserving), `InlineAlert` (info/success/warning/danger with icon + text), `Banner` (emergency).
- `ChartFrame` (title, unit, range control, accessible table toggle, empty state), with Recharts wrappers: `LineChart`, `BarChart`, `AreaChart`, `Heatmap`, `Sparkline`. No dual y-axes. Colour series: gold primary, sky secondary, jade positive/verified, rose negative/failed, stone grid `rgba(242,239,231,0.08)`. Lines distinguishable by dash pattern as well as colour. Never rely on colour alone; legends and direct labels.
- `ProgressBar`, `CountdownRing` (numeric seconds always shown), `QRCanvas` (renders QR locally from payload; the raw token is never logged or persisted client-side), `Stepper`, `CopyButton` (copies short code; feedback via aria-live).
- `AssistantMessage` (automated label, citations list), `QuoteCard` (text, author/source, language selector), `PhotoGrid` (private signed URLs, skeleton, error placeholders), `ReceiptCard`.

### Rules for every component

- Minimum target 36×36 px (44×44 in member app where practical).
- Focus-visible always visible: 2 px gold ring + 2 px offset, never removed.
- Labels are real `<label>`s; helper/error text connected with `aria-describedby`; errors with `role="alert"` or `aria-live`.
- Disabled buttons explain why via helper text or tooltip; never a silent disabled action. If an action is unavailable because the backend would refuse it, hide or replace with the honest explanation instead of a dead control.
- Dialogs trap focus and restore it. Menus support arrow keys, Home/End, Escape.
- Tables use real `<table>` semantics for tabular data; cards are not used for rows in the owner app.
- Charts always have an accessible table alternative and a text summary.

## 8. Member application

### Shell

- Desktop left rail (232 px) on `>=1024` (`MemberShell`): brand mark (supplied lion logo + `ROYAL GYM / MEMBER PORTAL`), grouped navigation — **The Club** (Overview, Membership, Attendance), **Practice** (Workouts, Progress, Assistant), **Privileges** (Merchandise, Payments), **Concierge** (Support) — then Notifications, the member profile block with `@username`, and Sign out. On `<1024`, a top bar with menu disclosure and drawer.
- Top bar: section crumb, current IST date, "Verify visit" action and notifications bell.
- No emoji icons. One consistent line-icon set (Lucide) at 16–20 px, 1.5 px stroke.
- Background Midnight with warm charcoal panels, thin `--rg-border` hairlines, italic gold serif accents and generous editorial rhythm. Cards are used for real groupings, not for every line of text.
- Shared primitives carry the Imperial Noir look to secondary pages (attendance, workouts, progress, payments, notifications, profile, support, assistant) without per-page forks.

### Screens

| Screen | Layout and emphasis | Key states |
| --- | --- | --- |
| **Auth** (`/login`) | Split editorial composition: supplied lion disc, wordmark and a serif statement on the left; sign-in panel on the right with two tabs — **Password** (username, email or mobile + password, "Sign in to the club") and **Mobile code** (existing OTP path with name hint for new numbers). Copy explains that first-time members use the temporary password from the club desk. | Loading, invalid credentials (generic), restricted-session redirect to `/set-password`, OTP error with attempts remaining, expired code, resend cooldown, PROFILE_REQUIRED transition to name. |
| **Set password** (`/set-password`) | Mandatory step 2 for members holding an owner-issued temporary password: shows the member identity, explains the policy, fields for temporary password, new password and confirmation, live requirement checklist (12–128 chars, upper, lower, number, symbol, not containing username/name) and "Set password and enter the club". | Weak/invalid new password with specific message, wrong current password, expired/revoked session, success redirects to dashboard. |
| **Dashboard** (`/`) | Editorial hero ("Welcome back, {first name}." with italic gold name), date line, quick-action grid (Verify visit, Membership, Workouts, The collection), membership status / plan chooser, today's attendance, practice cards, recent payments and notifications, with GSAP entrance + scroll reveals. One primary action per region. | No membership (plan chooser CTA), expired, suspended, expiring soon, verified today, self-reported today, no data. |
| **Membership** (`/membership`) | Current plan panel with progress line from start to expiry, start/expiry dates, server-quoted renewal options (Monthly ₹700/30 days, Quarterly ₹2,000/90 days), history table, receipts. | Active, scheduled renewal shown as "Next period starts …", expired, suspended (renewal blocked with reason), payment pending. |
| **Payment** (`/membership/pay`) | Plan confirmation with server-provided amount and dates, Razorpay Checkout launch, then verified result screen. Never shows success before the backend confirms. | Creating order, checkout open, verifying, verified + membership active/scheduled, failed with reason and retry, provider unavailable, verification pending with refresh. |
| **Attendance** (`/attendance`) | Today's state, short-code entry field (8 characters, uppercase, monospaced) with "Scan QR" hint for mobile later, monthly calendar heat strip where verified is solid, self-reported is hatched, missed is empty, streak cards (verified only, labelled). | Check-in success, upgrade of self-report, already verified, expired code, inactive membership, cutoff prompt visible after 20:00 IST if unverified. |
| **Progress** (`/progress`) | Measurements timeline chart, table of entries, add-entry form, photo gallery grouped by date/pose, privacy control ("Private" default, share summary/photos with owner), delete with confirm. | Empty with explanatory copy, first entry CTA, uploading, error, photo expired URL retry. |
| **Workouts** (`/workouts`) | Week strip with planned days, today's session with exercise list, complete/miss actions, "Plan a split" rule-based generator (available days, days per week, days per week constraint), disclaimer "planning aid, not medical advice". | No split, generated split with applied rules list, missed session with reschedule, completed history. |
| **Merchandise** (`/merchandise`) | Editorial showroom masthead ("Worn with intent.") with "My orders" action; product section with the live **Interactive 3D garment study** (lazy-loaded R3F viewer with front/back/±45° buttons, drag orbit, zoom, rotation/zoom sliders, reset, auto-rotate, reduced-motion handling, WebGL error boundary), derived front/back reference photography labelled as source-photo crops, size selector sourced from real variants with live stock counts, quantity clamp, pay-at-pickup total, reserve action; orders link. | In stock, low stock, out of stock, reserved, expired reservation, fulfilled; 3D loading skeleton, WebGL unavailable, missing/unapproved model → honest unavailable state linking to reference photography; API error/retry. |
| **Support** (`/support`) | New report form (category, subject, description, optional photo), list of own reports with timeline and owner responses. | Empty, submitting, upload error, resolved with response. |
| **Assistant** (`/assistant`) | Chat-style thread with a persistent "Automated assistant · answers from gym information" label, citations shown as source chips, suggested starter questions only when knowledge exists, input with send. Conversation history list. | Empty state explaining scope, unknown-answer response with "ask the gym team" link, rate limited, offline. |
| **Notifications** (`/notifications`) | List with unread marker (shape + label), mark read, link to related record. Preferences screen with channel toggles, quiet hours, language (English, हिंदी, मराठी, Hinglish). | Empty, permission-denied push state, WhatsApp opt-in consent copy. |
| **Profile** (`/profile`) | Identity, phone (read-only; change requires re-verification), email, photo, emergency contact, sessions/devices list, sign out everywhere, privacy, leaderboard opt-in with display name. | Saving, errors. |

### Member copy tone

Calm, direct, second person, no hype. "You have 12 days left." "We couldn't verify that code — it may have expired. Generate a new one at the desk." Not "Oops!", not "Awesome!".

## 9. Owner Command Center

### Shell

- Persistent left sidebar (232 px) (`OwnerShell`) with grouped navigation: **Overview** (Overview, Analytics, Forecast), **Members** (Members, Complaints), **Front Desk** (Attendance, Memberships, Payments, Merchandise), **Club** (Quotes, Knowledge), **Broadcast & audit** (Notifications, Audit log), **System** (Settings). Active item uses gold text + gold left bar. Sidebar footer shows signed-in owner, role badge and Sign out.
- Top bar: member quick-search (`/` focuses it), live IST clock, "Jump" button with `Ctrl K` hint.
- Keyboard: `Ctrl K` / `⌘K` command palette (jump to sections/members, actions such as open QR console, add member); `/` focuses search outside inputs; `G` then section keys (`O` overview, `A` analytics, `F` forecast, `M` members, `R` complaints, `T` attendance, `P` payments, `E` merchandise, `S` settings, etc. as listed in the palette); `Escape` closes overlays; table rows are focusable and open with `Enter`. Shortcuts are documented in the command palette.
- Density: 13 px table text, compact rows, sticky headers, right-aligned numeric columns with tabular numerals, status badges with label+icon, row actions reachable by keyboard.
- Motion (`motion`): short `Reveal` entrances, KPI `CountUp`, sidebar active indicator, dialog/toast presence; `prefers-reduced-motion` disables transforms and count-up interpolation. Data tables never animate rows.
- Every mutation that changes money, membership, stock, attendance, roles, or settings uses a dialog that shows a short consequence sentence, requires a reason where specified, and asks for re-auth when the session's re-authentication is older than 10 minutes.

### Screens

| Screen | Layout and emphasis | Key states |
| --- | --- | --- |
| **Login** (`/login`) | Centered narrow panel: email, password, then TOTP step with a visible step indicator. No public sign-up link. | Password error (generic), TOTP error, lockout/rate-limit, expired challenge, success. |
| **Overview** (`/`) | Page header ("The floor at a glance.") with business date, generated-at line and "Open QR console" / "Refresh" actions; nine KPI stats (total members, active memberships, net revenue this month, today's verified attendance, expired memberships, expiring in 7 days, pending payments, open complaints, merchandise orders); 30-day revenue trend chart and verified-vs-self-reported attendance chart with table toggles; recent activity. | Loading skeletons, partial errors per widget, empty states with "no data yet" not zeros pretending to be facts. |
| **Members** (`/members`) | Directory header ("The house roster"), metric cells (members in view, awaiting first password, credential policy), filters (search, status), table with member identity (phone/email), **Credentials** column (username + `PASSWORD ACTIVE` / `OTP sign-in only`), membership status, plan, expiry, joined. "Add member" dialog provisions name, phone, optional email, optional username (derived from the email handle or name slug when blank) and shows server-generated username + temporary password once with copy buttons. | Empty search, no results, phone/email/username conflicts mapped to field errors, validation errors, credentials-shown-once dialog before closing, loading. |
| **Member detail** (`/members/[id]`) | Header with identity, status badge and actions (Record offline payment, Message). Tabs: Overview, Memberships, Payments, Attendance, Progress, **Security**. Security tab shows username, credential state (temporary vs personal password), Argon2id hash note, last password change, active session count, **Reset credentials** dialog (optional new unique username; issues a new one-time temporary password and revokes every member session; new credentials shown once) and **Revoke all sessions** confirm. | Action dialogs with consequences, errors, blocked renewal while suspended, credential validation conflicts (`USERNAME_TAKEN`, `INVALID_USERNAME`, `MEMBER_ANONYMIZED`), audit confirmation toast. |
| **Attendance** | Two-column: left QR console with generated QR, 8-char short code, numeric countdown, regenerate button, "tokens are single-display; refreshing generates a new code" note; right today's live list polling every 10–15 s, counts by verified/self-reported/pending/rejected. Tabs for History (range, export CSV) and Disputes. Manual entry dialog with member search, date, note. | QR expired (dimmed overlay + Regenerate), generating, revoked, empty today, polling error banner, manual verification/rejection confirmation. |
| **Payments** | Table with status, method (Razorpay/Offline), amount, member, plan, created/captured time, receipt. Filters and search. Detail drawer: provider IDs, timeline, webhook events, refunds, reconcile button, refund dialog. | No payments, pending reconciliation, mismatch flagged, refund in progress, provider unavailable. |
| **Membership / Plans** | Plan cards with price/duration and active toggle, edit dialog showing before/after, history of changes. Below: expiring/expired lists with quick actions. | Editing price (explain snapshots for existing memberships), save errors, empty expired list. |
| **Reports** | Queue with status/category filters, table, detail panel with member, description, private attachment (signed URL, 5-min expiry), response editor, status actions. Category distribution mini-chart with table toggle. | No reports, attachment unavailable, resolve requires response, resolved notification confirmation. |
| **Merchandise** | Product/variant/stock table with availability (on hand − reserved), stock adjust dialog, orders table with status and payment state, order detail with record-payment and fulfill actions, product editor, image upload, 3D model status with explicit approval. | No products (create guide), insufficient stock, order awaiting payment (fulfill disabled with reason), model missing. |
| **Quotes & Knowledge** | Two tabs. Quotes: list with language completeness, schedule, publish state, attribution/license requirement. Knowledge: article list and markdown editor (sanitized), language, publish toggle. | Missing translation fallback note, validation for source/license, empty states. |
| **Analytics** | Range selector (7d/30d/90d/month/custom), KPI row, charts: attendance by day/hour (verified vs self-reported), revenue by day with plan mix, member growth/retention, report resolution, merchandise. Every chart has a table toggle and an empty state. | Empty range, insufficient data notes, partial errors. |
| **Forecast** | State banner. If `OK`: date picker, hourly bar chart predicted with interval bands, actual-vs-predicted history, model card (version, algorithm, training window, samples, MAE, RMSE), train button. If `INSUFFICIENT_DATA`: explain required vs available, show historical patterns only (if any), no prediction. | Insufficient data, training in progress, training failed, no model, stale model warning. |
| **Alerts** | Compose: severity, title, message, audience, channels; explicit confirmation dialog summarizing audience count and channels; CRITICAL requires re-auth. History table with delivery counts; detail shows per-channel sent/delivered/failed/skipped, retry failed, cancel pending. | No recipients for a channel (says why: no opt-in/devices), sending, partial, failed, cancel confirmation. |
| **Audit** | Filterable table: time, actor, action, entity, reason; detail shows before/after JSON diff (redacted). | Empty, restricted security entries for non-super-admin. |
| **Settings** | Two columns: **Operational settings** (labelled threshold inputs with boolean selects: grace days, QR TTL, self-report cutoff/enabled, forecast thresholds, merchandise hold, session timeouts, re-auth window) and **Runtime & provider configuration** (read-only environment, timezone, currency, app URLs, SMS/payment/push/WhatsApp/storage adapters from the server); super-admin only owner accounts table with "Add owner account" dialog. | Save errors, saving state, empty configuration fallback, non-super-admin hides owner accounts. |

## 10. State patterns

Every data view implements:

1. **Loading** — layout-preserving skeletons, no spinners on full pages if skeletons fit; buttons show inline progress.
2. **Empty** — says what is missing and why it matters; offers a real next action only if one exists.
3. **Error** — says what failed in plain language, shows request ID in small mono text, offers Retry when safe.
4. **Unavailable** — when a capability is not configured (live provider missing, 3D mesh missing, push unsupported), say so specifically and keep the rest of the screen working.
5. **Stale/partial** — dashboards show `generated_at` when polling; stale data is labelled rather than silently frozen.
6. **Optimistic updates** are not used for money, membership, attendance, or stock. The UI waits for the server, then reflects it.

## 11. Accessibility standard

Target **WCAG 2.2 AA**.

- Landmarks (`header`, `nav`, `main`, `aside`), one `h1` per page, logical heading order.
- Visible focus on every interactive element; skip-to-content link in both apps.
- Full keyboard operation for navigation, dialogs, menus, tables, command menu, QR generation, payment launch, and forms.
- Form fields have persistent labels (not placeholder-only), inline errors tied via `aria-describedby`, and an error summary at the top of long forms.
- Status is never colour-only: label + icon + text. Charts have labels and an accessible table.
- Moving/blinking content: only the QR countdown; numeric text is primary; respects reduced motion.
- Minimum contrast: body ≥ 4.5:1 (our tokens exceed this), large display ≥ 3:1. Bronze is non-text only.
- Numeric inputs use `inputmode="decimal"`/`numeric` where appropriate; phone uses `tel`.
- Dialogs: labelled, trap focus, close on Escape, return focus on close.
- Zoom to 200% without loss of function on desktop widths; no fixed-height text containers.
- Language attribute: `lang="en"` at root; Hindi/Marathi quote text uses the corresponding `lang` attribute.

## 12. Content and microcopy

- Use the gym's name as "ROYAL GYM" in display moments; "Royal Gym" in sentences.
- Currency: `₹700` in prose, `₹700.00` in records/receipts.
- Dates in `Asia/Kolkata`: e.g. "21 Dec 2026, 8:00 pm IST". Never show UTC to users.
- Attendance labels are unambiguous: **Verified** and **Self-reported** are never abbreviated to "present".
- Payment labels: "Captured", "Pending", "Failed", "Refunded", "Offline payment recorded by gym".
- Empty states avoid jokes and avoid implying data exists.
- Errors are specific and actionable; no stack traces, no blame.
- The assistant is introduced as "Automated assistant — answers from information the gym has published." Never "AI trainer" or "coach".

## 13. Token implementation

`packages/ui/src/tokens.css` defines the Imperial Noir custom properties on `:root` and is imported by both apps through `@royal-gym/ui`. Tailwind CSS 4 consumes the tokens via `@theme inline` mappings in each app's `globals.css`; components reference `var(--rg-*)` or Tailwind utilities backed by those tokens. Shared helpers: `.rg-display`, `.rg-serif-italic`, `.rg-numeric`, `.rg-mono`, `.rg-tnum`, `.rg-eyebrow`, `.rg-rule`.

```css
:root {
  /* Imperial Noir brand */
  --rg-midnight: #08090B;
  --rg-ink: #0B0C0F;
  --rg-charcoal: #141518;
  --rg-graphite: #25272B;
  --rg-gold: #E5B94F;
  --rg-gold-hover: #F2CC70;
  --rg-royal-gold: #B8862B;
  --rg-bronze: #7C5A22;
  --rg-ivory: #F5F0E6;
  --rg-ivory-dim: #D8D2C5;
  --rg-stone: #A19B8E;
  --rg-stone-dim: #726E64;

  /* Surfaces */
  --rg-surface: #08090B;
  --rg-surface-raised: #0F1013;
  --rg-surface-elevated: #15161A;
  --rg-surface-inset: #0A0B0D;
  --rg-surface-hover: #18191D;
  --rg-border: rgba(245, 240, 230, 0.085);
  --rg-border-strong: rgba(245, 240, 230, 0.17);
  --rg-border-gold: rgba(229, 185, 79, 0.38);
  --rg-gold-wash: rgba(229, 185, 79, 0.075);
  --rg-focus: #E5B94F;

  /* Status */
  --rg-success: #8CB89A;
  --rg-warning: #E4A857;
  --rg-danger: #E27C7C;
  --rg-info: #93B3D4;
  --rg-crimson: #7A1F2B;

  /* Type (self-hosted via local @font-face in each app) */
  --rg-font-display: "Cormorant Garamond", Georgia, "Times New Roman", serif;
  --rg-font-sans: "Manrope", system-ui, -apple-system, "Segoe UI", sans-serif;
  --rg-font-numeric: "Bebas Neue", "Oswald", "Arial Narrow", sans-serif;
  --rg-font-mono: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace;

  /* Radius, motion, elevation */
  --rg-radius-xs: 2px;
  --rg-radius-sm: 4px;
  --rg-radius-md: 6px;
  --rg-radius-lg: 10px;
  --rg-dur-fast: 140ms;
  --rg-dur-base: 200ms;
  --rg-dur-moderate: 320ms;
  --rg-dur-slow: 520ms;
  --rg-ease: cubic-bezier(0.22, 1, 0.36, 1);
  --rg-ease-in-out: cubic-bezier(0.65, 0, 0.35, 1);
  --rg-shadow-overlay: 0 32px 80px rgba(0, 0, 0, 0.62);
  --rg-shadow-panel: 0 1px 0 rgba(245, 240, 230, 0.03) inset, 0 18px 40px -28px rgba(0, 0, 0, 0.7);
}
```

Legacy names (`--rg-obsidian`, `--rg-charcoal`, `--rg-gold`, `--rg-ivory`, `--rg-stone`, `--rg-bronze`, `--rg-overline`, `--rg-divider`, etc.) are aliased to the Imperial Noir values so pre-existing components inherit the redesign without per-page rewrites.

No app may introduce a colour, font, or spacing value outside these tokens without updating this document and the tokens file.

## 14. Review checklist (per screen)

- [ ] One clear primary action; no competing gold buttons.
- [ ] Data shown is real or an explicit empty/unavailable state.
- [ ] States covered: loading, empty, error, unavailable, success.
- [ ] Keyboard path works end to end; focus visible; Escape and focus return work.
- [ ] Labels, errors, and status are not colour-only.
- [ ] Contrast meets AA with the tokens above.
- [ ] Reduced motion disables non-essential motion.
- [ ] No horizontal scroll at 1280, 1024, and 768 px for owner data views and member forms.
- [ ] No dead buttons, fake values, placeholder images, or invented content.
- [ ] Money, dates, and statuses come from the API, not computed in the browser.
- [ ] Brand assets are used as documented; the bundled tee model loads honestly and unsupported/unapproved replacement states remain clear.
