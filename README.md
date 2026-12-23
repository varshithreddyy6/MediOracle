# MediOracle

> **The operating system for healthcare workforce.** A full-stack platform that helps hospitals, clinics and care facilities orchestrate staffing — from the first open shift to the final payment.

MediOracle is a complete, deploy-ready web application: a **NEUCONOMI-inspired marketing site** at the entry route, secure **multi-hospital authentication**, and a **workspace dashboard** from which staff run twelve operational modules (shifts, scheduling, candidate matching, compliance, timesheets, billing, payments and more). Every account belongs to a hospital, every piece of data is isolated per hospital, and every number in the UI comes from a real API backed by a real database.

---

## Table of contents

1. [What MediOracle does](#1-what-medioracle-does)
2. [Technologies used](#2-technologies-used)
3. [How to run the project](#3-how-to-run-the-project)
4. [What was worked on](#4-what-was-worked-on)
5. [Features](#5-features)
6. [Project folder structure](#6-project-folder-structure)
7. [API reference & usage examples](#7-api-reference--usage-examples)
8. [Configuration details](#8-configuration-details)
9. [Verification & testing](#9-verification--testing)
10. [Production deployment & audit hardening](#10-production-deployment--audit-hardening)
11. [Contributing](#11-contributing)
12. [License](#12-license)

---

## 1. What MediOracle does

Healthcare facilities constantly juggle open shifts, agency costs, credential compliance and workforce payments across disconnected tools (spreadsheets, phone calls, agency portals). MediOracle consolidates that chaos into **one platform with three connected layers**:

| Layer | What it gives you |
|---|---|
| **Public landing site** (`/`) | A NEUCONOMI-styled marketing page that explains the product: hero, ecosystem diagram, who-we-are, solutions, numbers and footer. Sign-in / Get-started buttons lead into the app. |
| **Accounts for hospitals** (`/signup`, `/signin`) | New users register **with their hospital name first**, then their personal details. Every hospital gets its own sealed workspace — multiple hospitals coexist on the same deployment with strict data isolation. |
| **Operations workspace** (`/dashboard`) | A hub with a hospital-branded top bar and **12 feature modules**: floor staffing, shifts, schedule, candidate matching, compliance, timesheets, billing, payments, integrations, professionals, analytics and support. |

The core workflow it supports end-to-end:

```
Post an open shift → see AI-ranked candidates → a professional is placed
→ the shift is worked → the timesheet is approved → an invoice is raised
→ the professional is paid.
```

Everything in that chain is backed by the FastAPI + SQLite backend — creating a shift in the UI performs a real `POST /api/shifts`, persists the row, and it is still there after a refresh.

---

## 2. Technologies used

**Backend**
- [FastAPI](https://fastapi.tiangolo.com/) (Python) — REST API, request validation, OpenAPI docs
- [SQLite](https://www.sqlite.org/) — zero-config relational database (file: `backend/medioracle.db`)
- [Uvicorn](https://www.uvicorn.org/) — ASGI server
- Auth: **PBKDF2-SHA256** password hashing (120k iterations, per-user salt) + server-side session tokens sent as `Bearer` tokens

**Frontend**
- [React 19](https://react.dev/) + [TypeScript](https://www.typescriptlang.org/)
- [Vite](https://vite.dev/) — dev server & production bundler
- [React Router](https://reactrouter.com/) — client-side routing with protected routes
- [lucide-react](https://lucide.dev/) — icon set · [Recharts](https://recharts.org/) — charts
- **Hand-rolled CSS** (no Tailwind, no UI kit) — one design-token system shared by the landing page and the app

**Design system (NEUCONOMI-inspired identity, used everywhere)**
- Ivory `#fcf8f3` surfaces, single accent red `#c60000`, ink `#0b0b0b`
- **Montserrat** (logotype, body) + **Spinnaker** (display headings)
- No sidebars anywhere: feature switching happens only via the dashboard hub

---

## 3. How to run the project

### Prerequisites

| Tool | Version | Check with |
|---|---|---|
| Python | 3.11+ | `python3 --version` |
| Node.js | 20.19+ or 22.12+ | `node --version` |
| npm | 10+ (ships with Node) | `npm --version` |

No external database or services are required — SQLite ships with Python.

### Option A — one command (recommended)

```bash
git clone https://github.com/varshithreddyy6/MEDIORACLE.git
cd MEDIORACLE
./dev.sh
```

`dev.sh` does three things:
1. Installs the Python dependencies (`backend/requirements.txt`).
2. Builds the frontend **if `frontend/dist/` does not exist yet** (`npm install && npm run build`).
3. Starts **one process** that serves the whole product — the built frontend **and** the API — on the same origin.

➡ Open **http://localhost:5175** — you land on the marketing site. The API answers on the same port under `/api/*`.

### Option B — development mode with hot reload (2 terminals)

```bash
# Terminal 1 — backend API on :8000
cd backend
pip install -r requirements.txt
./run.sh                      # or: uvicorn app.main:app --host 0.0.0.0 --port 8000

# Terminal 2 — Vite dev server on :5173 (proxies /api → :8000, already configured)
cd frontend
npm install
npm run dev
```

In this mode Vite serves the frontend with instant hot module replacement and forwards every `/api` request to the backend — no CORS setup needed.

### Option C — production build

```bash
cd frontend && npm install && npm run build   # outputs frontend/dist/
cd ../backend
uvicorn app.main:app --host 0.0.0.0 --port 5175
```

The FastAPI app **automatically detects `frontend/dist/`** and serves it: `/assets/*` from the static bundle, every other path as the SPA `index.html` (so deep links like `/dashboard` survive a refresh), while `/api/*` always keeps priority. To deploy behind a different host (nginx, caddy, cloud), serve the same two things from one origin, or point your reverse proxy's `/api` route at uvicorn.

> **Rebuilding after frontend changes:** `cd frontend && npm run build`, then restart the server (or just re-run `./dev.sh`).

### Demo accounts

Two hospitals are pre-seeded so you can see multi-hospital isolation immediately:

| Hospital | Email | Password |
|---|---|---|
| AVT Hospitals | `anna@avthospitals.demo` | `Demo@2026` |
| Sunrise Multispecialty | `ravi@sunrise.demo` | `Sunrise@2026` |

Or click **Get started** and register a brand-new hospital — it starts **EMPTY**. The signup form offers an explicit *"Start with sample data"* checkbox if you want a demo dataset (see [“Sample data is opt-in”](#sample-data-is-opt-in-audit-m2) for lifecycle and honesty notes).

---

## 4. What was worked on

The project was developed as a full vertical slice — design system, public site, real backend, and a data-driven workspace:

1. **UI analysis & design system** — reverse-engineered the target visual language (neuconomi.com): ivory/red/black palette, Montserrat + Spinnaker typography, overline logotype mark, ecosystem diagram, section patterns. Encoded it as CSS custom properties so the *same tokens* drive the landing page and every app screen.
2. **NEUCONOMI-style landing page** — hero ("Healthcare Staffing / Orchestrated.") with the staffing-ecosystem diagram (Professionals ↔ MediOracle ↔ Facilities, flanked by Agencies and Insurers), Who-we-are / What-we-do sections, platform numbers, solutions grid and CTA footer.
3. **Backend from scratch** — FastAPI app with 12 SQLite tables, PBKDF2-hashed credentials, server-side session tokens, hospital-scoped queries on every data endpoint, per-hospital demo seeding on signup, and computed analytics (fill rates and coverage derived from real rows, not hard-coded).
4. **Authentication & multi-hospital model** — signup collects the hospital name first, then the user; a dedicated `hospitals` table roots the ownership of every record; sessions survive refresh; sign-out is honoured everywhere via route guards.
5. **Workspace dashboard + 12 modules** — a hub page (no sidebars by design) with KPI tiles fed by `/api/analytics/workforce`, and module pages for shifts (create + persist), schedule, candidates, compliance, timesheets, billing, payments, integrations, professionals and analytics.
6. **Single-origin serving** — the backend serves the compiled frontend, so one port exposes the whole product; SPA fallback keeps deep links working.
7. **End-to-end verification** — scripted browser test runs (Playwright) covering the complete journey: landing → sign-up → dashboard → create shift (row persists) → hospital-scoped invoices → session survives refresh → sign-out → back to landing → second hospital signs up with its own isolated data.

---

## 5. Features

### Public site
- **NEUCONOMI-inspired landing** at `/` — top bar with red logotype (overline mark on "MEDI"), caps navigation, hero + ecosystem diagram, capability sections, numbers band and footer.
- **Sign in / Get started** buttons route to the auth pages — the app itself is never shown on the public site.

### Accounts & hospitals
- **Hospital-first sign-up** — register your hospital, then yourself; the hospital name is displayed prominently afterwards (top-bar pill, greeting).
- **Secure auth** — PBKDF2-SHA256 hashed passwords, opaque session tokens, `Authorization: Bearer` on every call, server-side logout.
- **True multi-hospital isolation** — every API query filters by the signed-in user's `hospital_id`; two hospitals on the same deployment never see each other's shifts, staff or invoices (verified by tests).

### Operations workspace (12 modules, hub navigation only)
| Module | Route | What it does |
|---|---|---|
| Overview | `/dashboard` | Coverage KPIs, open-shift alerts, quick stats — all computed from your hospital's real rows |
| Floor staffing | `/floor-staffing` | Ward-by-ward filled/required coverage |
| **Shifts** | `/shifts` | Live open-shift board; **create a shift and it persists to the database** (auto-reference `MS-2054…`) |
| Schedule | `/schedule` | The week at a glance for your wards |
| Candidates | `/candidates` | AI-style ranked professionals with match score, confidence, distance and matching factors |
| Compliance | `/compliance` | Credential status with expiry watch |
| Timesheets | `/timesheets` | Worked hours with approve / dispute states |
| Billing | `/billing` | Invoices and receivables, scoped to your hospital |
| Payments | `/payments` | Payouts to professionals against approved timesheets |
| Integrations | `/integrations` | HR, payroll, credential-registry and billing connectors |
| Professionals | `/professional` | Your talent directory with roles, specialties and availability |
| Analytics | `/analytics` | Workforce performance metrics |

### Platform behaviours
- **Protected routes** — unauthenticated visitors are redirected to sign-in; signed-in users hitting `/` go straight to their dashboard.
- **Session persistence** — the token lives in `localStorage` (`mo_token`); a refresh keeps you signed in.
- **SPA deep links** — `/dashboard`, `/shifts`, … are directly linkable; the server falls back to `index.html`.
- **Consistent identity** — one palette, one type system, one logo treatment across landing and app.

---

## 6. Project folder structure

```
MEDIORACLE/
├── README.md                  ← this file
├── dev.sh                     ← one-command start: install → build → serve everything on :5175
├── .gitignore                 ← node_modules, dist, __pycache__, *.db, .env
│
├── backend/                   ← FastAPI + SQLite API
│   ├── requirements.txt       ← fastapi, uvicorn[standard], pydantic[email]
│   ├── run.sh                 ← backend-only convenience script (API on :8000)
│   ├── medioracle.db          ← SQLite database (created on first run; git-ignored)
│   └── app/
│       ├── main.py            ← the API: auth (signup/login/logout/me), hospital-scoped
│       │                        data endpoints, workforce analytics, static/SPA serving
│       ├── db.py              ← SQLite connection helper + full schema (12 tables)
│       ├── seed.py            ← per-hospital demo dataset (wards, shifts, candidates,
│       │                        timesheets, invoices personalised with the hospital name)
│       └── __init__.py        ← makes `app` an importable package
│
└── frontend/                  ← React 19 + Vite + TypeScript SPA
    ├── index.html             ← shell (fonts, theme-color, root div)
    ├── package.json           ← scripts: dev / build; deps: react, router, lucide, recharts
    ├── tsconfig.json          ← TypeScript config (strict)
    ├── vite.config.ts         ← React plugin + `/api` → :8000 proxy (dev mode)
    ├── dist/                  ← production build output (git-ignored; created by `npm run build`)
    └── src/
        ├── main.tsx           ← entry: router, route table, auth guard wiring
        ├── styles.css         ← the entire design system: tokens, app components,
        │                        and the NEUCONOMI landing classes (neo*)
        ├── components/
        │   └── ui.tsx         ← shared app chrome: topbar (hospital pill), tables,
        │                        page headers, badges, tiles
        ├── lib/
        │   ├── api.ts         ← `api()` fetch wrapper (adds Bearer token, unwraps {data})
        │   │                    and `useApi()` hook (loading / error / refetch)
        │   ├── auth.tsx       ← AuthProvider: session state, login/signup/logout
        │   └── data.ts        ← feature registry (routes, names, icons) + module datasets
        └── pages/
            ├── Landing.tsx    ← NEUCONOMI-style public landing page
            ├── SignIn.tsx     ← sign-in (reached by click from the landing)
            ├── SignUp.tsx     ← hospital-first registration
            ├── Dashboard.tsx  ← the hub: KPIs + the 12 module tiles
            └── features/
                ├── ops.tsx        ← floor staffing, shifts, schedule, candidates, compliance
                ├── clinical.tsx   ← timesheets, professionals
                └── finance.tsx    ← billing, payments, integrations, analytics
```

**Key ideas behind the layout**
- `backend/app/main.py` is deliberately a single readable module — auth, scoping, endpoints and static serving in one place, ideal for review and extension.
- All feature pages live under `pages/features/` and receive their datasets through `lib/data.ts` + `lib/api.ts`, so adding a module means adding a route entry and a page — nothing else changes.
- `frontend/src/styles.css` is the single source of truth for the brand (see [Configuration](#8-configuration-details)).

---

## 7. API reference & usage examples

Base URL: `http://localhost:5175/api` (single-origin mode) — authenticated calls need `Authorization: Bearer <token>`.

| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| `POST` | `/api/auth/signup` | — | Create hospital + owner, seed demo data → `{ token, user }` |
| `POST` | `/api/auth/login` | — | Email + password → `{ token, user }` (user includes `hospital_name`) |
| `POST` | `/api/auth/logout` | ✔ | Invalidate the session token |
| `GET` | `/api/auth/me` | ✔ | Current user + hospital |
| `GET` | `/api/analytics/workforce` | ✔ | Fill rate, coverage, open gaps (computed from rows) |
| `GET` | `/api/shifts` | ✔ | Your hospital's shift board |
| `POST` | `/api/shifts` | ✔ | Create a shift (auto-reference `MS-{n}`, defaults `gap=1`) |
| `GET` | `/api/wards` | ✔ | Ward coverage (filled / required) |
| `GET` | `/api/candidates` | ✔ | Ranked candidate pool |
| `GET` | `/api/timesheets` | ✔ | Timesheets with approval states |
| `GET` | `/api/invoices` | ✔ | Hospital-scoped invoices |
| `GET` | `/api/payments` | ✔ | Professional payouts |
| `GET` | `/api/professionals` | ✔ | Talent directory |
| `GET` | `/api/compliance` | ✔ | Credential / expiry status |
| `GET` | `/api/integrations` | ✔ | Connector states |
| `GET` | `/api/schedule` | ✔ | Weekly schedule view |
| `GET` | `/api/health` | — | Liveness probe |

**Try it with curl:**

```bash
# 1) Sign up a new hospital
curl -s -X POST http://localhost:5175/api/auth/signup \
  -H "Content-Type: application/json" \
  -d '{"hospitalName":"Lakeside Medical Center","name":"Ravi Kumar",
       "email":"ravi@lakeside.demo","password":"Lakeside@2026"}'

# 2) Log in and keep the token
TOKEN=$(curl -s -X POST http://localhost:5175/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"anna@avthospitals.demo","password":"Demo@2026"}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['data']['token'])")

# 3) Everything you read from here on is scoped to AVT Hospitals only
curl -s http://localhost:5175/api/shifts -H "Authorization: Bearer $TOKEN"

# 4) Create a shift — it is persisted and shows up in the UI
curl -s -X POST http://localhost:5175/api/shifts \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"role":"Registered Nurse","ward":"ICU · Ward 3","when_text":"Fri, 19:00–07:00"}'
```

Error contract: `401` without/with a bad token, `409` on duplicate signup email, `404` on unknown API paths. Responses are wrapped as `{"data": …}` (the frontend helper unwraps this automatically).

Interactive OpenAPI docs: **`/docs`** on the API port.

---

## 8. Configuration details

**Ports**
| Mode | Frontend | API |
|---|---|---|
| `./dev.sh` (single process, production build) | `:5175` | `:5175` (`/api/*`) |
| Dev mode (2 terminals) | `:5173` (Vite, hot reload) | `:8000` (proxied via `/api`) |

**Environment & data**
- No environment variables are required. Everything works out of the box.
- The database file `backend/medioracle.db` is created and seeded automatically on first request (AVT Hospitals + Sunrise Multispecialty demo accounts). Delete the file to reset to a fresh state.
- Session tokens live in the `sessions` table; the browser keeps its token in `localStorage` under `mo_token`.

**Rebranding (one place, one minute)**
All colours and fonts are CSS custom properties at the top of `frontend/src/styles.css`:

```css
:root {
  --surface: #fcf8f3;   /* ivory  */
  --ink:     #0b0b0b;   /* text   */
  --accent:  #c60000;   /* THE red — the only accent */
  ...
  --neo-red: #c60000;   /* landing tokens share the same value */
  --neo-red-dark: #a30000;
}
```

Change `--accent` + `--neo-red` and the whole product (landing, auth, app) rebrands instantly; the logotype lives in the `neoLogo` markup (`MEDI` overline + `ORACLE`).

**Vite config note** — `frontend/vite.config.ts` keeps the `/api → http://localhost:8000` proxy for dev mode and `allowedHosts: true` for network/preview hosting. In single-process mode the proxy is unused (the API is same-origin).

---

## 9. Verification & testing

The full journey has been verified with scripted browser (Playwright) end-to-end runs against the real backend, plus 40 backend pytest tests and a local smoke suite. Historical note: earlier revisions reported smaller suites (e.g. 7/7) as features grew; see `MEDIORACLE-review/logs/` for timestamped, per-commit outputs:

- `/` renders the styled NEUCONOMI landing (accent computed as `rgb(198,0,0)`), ecosystem diagram present
- Landing → **Sign in** (by click, never auto-redirect) → dashboard with the hospital pill
- **Create shift** in the UI → new row appears and **persists in the database**
- Deep-link refresh on `/dashboard` keeps the session and re-renders data
- **Sign out** → returns to the landing page
- **New hospital sign-up** → its own **empty, fully isolated workspace** (samples strictly opt-in)
- API-level checks: `401` without token, `409` on duplicate email, invoices scoped per hospital

Backend smoke checks (curl) cover every endpoint in the table above, including the negative cases.

---

## 10. Production deployment & audit hardening

> The project passed an external end-to-end audit (Dec 2026) with one critical finding — the frontend-only Vercel deployment served the SPA shell for `/api/*` paths, silently breaking auth. Everything below exists to prevent and fix exactly that.

### Deployment topologies

**A — Single process (demo/self-host; what `./dev.sh` does)**
FastAPI serves both the built frontend and the API on one origin. No CORS, no proxy, no split-brain risk. Recommended for local demos and internal pilots.

**B — Split deployment (e.g. Vercel frontend + Render backend)**
1. Deploy the backend: `deploy/render.yaml` is a ready blueprint (Render → *New → Blueprint*). It sets `SEED_DEMO_DATA=false`, locks `ALLOWED_ORIGINS` to your frontend URL, mounts a persistent disk for SQLite, and health-checks `/api/health`.
2. Wire the frontend: copy `deploy/vercel.json.proxy.example.json` to `frontend/vercel.json` and replace `YOUR-BACKEND-HOST` with the backend URL — `/api/*` is then proxied to the real API and everything else falls back to the SPA. (Alternatively set `VITE_API_BASE_URL` to the backend URL; the API client supports it natively.)
3. **Never deploy a frontend-only `vercel.json` with a catch-all rewrite** — the shipped `frontend/vercel.json` explicitly excludes `/api/*` from the SPA fallback so a missing backend fails loudly (plain 404) instead of silently breaking auth.

### Deployment gate — run the smoke test

```bash
python3 scripts/smoke.py https://your-deployment.example     # exit 0 = deployable
```
It asserts: `/api/health` is JSON with a DB check · protected endpoints answer **401 JSON** (never HTML-as-200) · bad login is a JSON 401 · the app shell is served.

### Environment variables

| Variable | Where | Default | Purpose |
|---|---|---|---|
| `MEDIORACLE_DB` | backend | `backend/medioracle.db` | SQLite file path (point at a persistent volume in production) |
| `SEED_DEMO_DATA` | backend | `true` | Seeds the AVT demo account; **set `false` in production** |
| `SESSION_TTL_HOURS` | backend | `168` | Session lifetime (tokens expire server-side) |
| `ALLOWED_ORIGINS` | backend | `*` | CORS allowlist (comma-separated); lock it to your frontend origin |
| `VITE_API_BASE_URL` | frontend | *(same origin)* | Cross-origin API base, if you skip the proxy |
| `VITE_DEMO_HINTS` | frontend | `1` | Set `0` to hide demo credentials on the sign-in page |

### CI

`.github/workflows/ci.yml` runs the backend test suite (16 tests: auth, tenant isolation, RBAC, transactional signup, ref allocation, session expiry, workflow endpoints) and the frontend type-check + production build on every push/PR.

### Known limitations (stated honestly)

- **SQLite** is single-node storage — fine for demos/pilots; move to managed Postgres before multi-instance scale-out.
- **Candidate "Offer" placement** is not implemented — the button is disabled and honestly labelled *soon*.
- **Payment batch is a status simulation** — no money moves; real payouts need an integrated payment provider (idempotency, approval, reconciliation).
- **Email** requires SMTP configuration for self-service reset/verification; without it, admin recovery via `scripts/admin_reset.py` and `/api/health` reports `email.mode = "unconfigured"`.
- **Rate limiting** is in-process (single instance); scale-out needs a shared store (Redis).
  Current limits per client IP: **login 10/min, signup 5/5 min, forgot 3/10 min, reset 5/10 min, verify 30/5 min**.
  These are deliberately strict; teams behind a shared office/NAT address should use the admin
  recovery script (`scripts/admin_reset.py`) if they hit the forgot/reset caps, or self-host with
  `RATE_LIMITS` tuned in `backend/app/main.py` (env-var overrides are on the roadmap). Ops: watch
  for `rate_limited` events in the JSON log drain.
- **Scheduling dates**: new shifts store ISO-8601 `starts_at`/`ends_at`; legacy free-form labels are kept readable but are not a calendar model. A per-hospital timezone model is on the roadmap.
- **No PHI:** the platform handles workforce data only — do not enter patient health information.

### Feature status matrix

| Capability | Status | Notes |
|---|---|---|
| Landing, signup, signin, dashboard | **Implemented** | 45 pytest + browser E2E |
| Multi-hospital isolation | **Implemented** | every query hospital-scoped; dedicated two-tenant test |
| Sample data (opt-in load / ledger-scoped clear) | **Implemented** | clear deletes only ledger-tracked rows; refuses on unidentifiable legacy data |
| CSV exports (Compliance, Floor staffing) | **Implemented** | RFC-4180 escaping, UTF-8 BOM |
| Invoices in hospital currency | **Implemented** | per-invoice override removed; totals never mixed |
| Payments batch | **Simulation** | status change only; provider integration required for real payouts |
| Candidate "Offer" | **Not implemented** | honestly disabled (*soon*) |
| Password reset / email verification | **Implemented, SMTP-gated** | self-service requires SMTP; admin break-glass script shipped |
| Rate limiting | **Implemented, single-instance** | in-process; Redis for scale; XFF topology verify-at-deploy |
| ISO-8601 shift scheduling | **Implemented for new shifts** | legacy labels unsupported as calendar data |
| Mobile / accessibility | **CSS + keyboard pass done** | real-device/screen-reader audit still pending |
| Live deployment | **Not deployed / unverified** | medioracle.vercel.app serves SPA shell only |

---

### Sample data is opt-in (audit M2)

New signups start with an **empty workspace** — no fictional staff, shifts or invoices that could be mistaken for another hospital's data. The signup form offers an explicit *"Start with sample data"* checkbox; sample rows are unmistakably fictional (every person is prefixed **“Sample”**), the dashboard shows a dismissible banner while they are present, and two endpoints manage the lifecycle (`POST /api/sample-data/load`, `POST /api/sample-data/clear`, both role-gated). The demo tenant (AVT Hospitals) is seeded at startup for evaluation only — disable with `SEED_DEMO_DATA=false`.

### Currency (audit M5)

Each hospital picks a **display currency at signup** (INR, EUR, USD, GBP, AED, CAD, AUD). Amounts are stored as **integer minor units** (paise/cents) plus an ISO-4217 code in the database; the frontend formats them with `Intl.NumberFormat`. Totals are computed exactly on minor units — no float drift. Important honesty note: the display currency is a *presentation preference* — **no FX conversion is applied** to stored values (stated on the Billing page). Legacy databases are migrated in place by `db.init_db()`.

### Honest 404

Unknown routes render a real 404 page (MEDIORACLE-branded, with a link home) instead of silently redirecting to the landing page.

---

### Release-hardening (December 2026)

- **Privacy Policy & Terms** — `/privacy` and `/terms` render real, factual pages (no-PHI stance, localStorage session token, retention/deletion); linked from the landing footer and every auth card. The terms page carries an explicit "have counsel review" note.
- **Auth rate limiting** — per-IP sliding-window limits: login 10/min, signup 5/5min, password-reset email 3/10min, reset submissions 5/10min. Returns `429` + `Retry-After`. In-process by design (single-instance); move to Redis for multi-instance.
- **Password reset & email verification** — hashed, single-purpose, expiring tokens (`email_tokens` table). `/forgot` → emailed link → `/reset` (revokes ALL sessions) · signup → emailed verification link → `/verify`; unverified users can still work (advisory banner on the dashboard). **Email delivery requires an SMTP provider** (`SMTP_HOST/PORT/USER/PASS/FROM`, `PUBLIC_APP_URL` for links) — any provider works (Resend, SendGrid, SES, Postmark); without SMTP_HOST the link is printed to the API log (dev fallback).
- **Observability** — JSON-line request logging with `X-Request-ID` response header, unhandled-exception logging, DB-checked `/api/health` reporting `version` + `uptime_s` (503 when the DB is down). Log drain: pipe stdout to Better Stack/CloudWatch/Loki; wire Sentry via the request-log error events.
- **Mobile & accessibility** — 320/375/768px: no horizontal overflow, stacked form rows, scrollable tables; keyboard: visible `:focus-visible` outline, tab order logo→email→password→submit, Enter submits; labels wired, `role=alert` error boxes, `<main>` landmark.

---

## 11. Contributing

Contributions are welcome — the codebase is intentionally small and readable.

1. **Fork & branch** — `git checkout -b feature/your-feature`
2. **Set up** — follow [How to run the project](#3-how-to-run-the-project) (Option B gives you hot reload).
3. **Keep the conventions:**
   - TypeScript strict; components stay functional; data flows through `lib/api.ts` (`useApi`) — no ad-hoc `fetch` in pages.
   - **No CSS frameworks** — extend `styles.css` with the existing token system.
   - **No sidebars** — new features are a tile on the dashboard hub plus a route entry in `lib/data.ts`.
   - Every new data endpoint must filter by the signed-in user's `hospital_id` (multi-hospital isolation is non-negotiable).
4. **Verify before opening a PR** — `cd frontend && npm run build` must be clean (type-check included); exercise your flow in the browser end-to-end.
5. **Commits** — short imperative subjects (`Add X`, `Fix Y`).

Good first issues: form validation polish, pagination on the shift board, export-to-CSV on billing, dark-mode exploration on the app shell.

---

## 12. License

Copyright © 2026 MediOracle. All rights reserved.

If you plan to fork or reuse the project, add your preferred license file (e.g. `LICENSE` with MIT/Apache-2.0) and update this section accordingly.

---

<div align="center">

**MediOracle** — Healthcare Staffing, Orchestrated. ⚕️

</div>
