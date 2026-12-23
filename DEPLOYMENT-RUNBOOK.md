# MediOracle — staging-first deployment runbook (v2)
**Prepared for Varshith Reddy · tree under deploy: `c4903cd` (audit-verified chain `…→ eb191ba → c4903cd`)**
**v2 — corrected per round-6 audit finding R1: Render's blueprint is BACKEND-ONLY. The full
UI journey therefore happens AFTER Step 4 (Vercel proxy), not at Step 2 — Step 2 verifies
the API surface only. A full local UI rehearsal is possible any time via the zip's prebuilt
`frontend/dist` (see the rehearsal box).**
This file lives OUTSIDE the repo on purpose — executing it requires no code changes.
Sequence follows the independent audit's §5 checklist in exact order.

---

## Gate 0 — you say go (and how)
- **"push review"** → I run exactly `git push origin review` (non-force; `review` = `c4903cd`; main untouched).
- **"start staging"** → the steps below. Render/Vercel need YOUR accounts; I prepare every command and file, you click/authorise (or hand me a deploy token if you prefer I drive it).
- Nothing happens without one of those words.

## Pre-flight (once, before first deploy)
1. **DB snapshot discipline:** there is no production DB yet. After the FIRST staging deploy (Step 2), download
   `/var/data/medioracle.db` from the Render disk immediately — that file becomes your backup/restore anchor
   (rollback = restore this file; there is deliberately no down-migration).
2. **Secrets to have ready:** an SMTP provider account (only when you make decision C-4), and your Render/Vercel logins.
3. **Ops invariants (already encoded in `deploy/render.yaml`):** `SEED_DEMO_DATA=false`,
   `SESSION_TTL_HOURS=168`, `ALLOWED_ORIGINS=https://medioracle.vercel.app`,
   `MEDIORACLE_DB=/var/data/medioracle.db`, health check `/api/health`, persistent disk `/var/data`.

## Step 1 — Render backend (staging)
- Render → New → Blueprint → point at your repo branch `review` (push it first — see Gate 0).
- SMTP_* stay commented until decision C-4 — `/api/health` will honestly report `email.mode: "unconfigured"`.
- Result: a service URL like `https://medioracle-api-xxxx.onrender.com`.

## Step 2 — staging verification — API LEVEL ONLY (R1: no UI exists on Render)
```sh
BASE=https://medioracle-api-xxxx.onrender.com
curl -s $BASE/api/health | jq .data          # expect ok:true, db:"ok", email.mode:"unconfigured", v1.2.0+
python3 scripts/smoke.py $BASE               # expect exit 0
```
API-level journey (all curl, synthetic data only) — proves the backend end-to-end without a UI:
```sh
TOK=$(curl -s -X POST $BASE/api/auth/signup -H 'Content-Type: application/json' \
  -d '{"hospitalName":"Staging Trial","name":"Trial User","email":"trial@example.com","password":"Str0ngPass!","role":"Administrator","currency":"INR","sampleData":true}' \
  | jq -r .data.access_token)
curl -s $BASE/api/shifts -H "Authorization: Bearer $TOK" | jq '.data | length'        # 4 seeded sample shifts
curl -s -X POST $BASE/api/shifts -H "Authorization: Bearer $TOK" -H 'Content-Type: application/json' \
  -d '{"role":"Real Keeper","ward":"Ward Z","startsAt":"2027-01-05T09:00:00Z"}' | jq .data
curl -s -X POST $BASE/api/sample-data/clear -H "Authorization: Bearer $TOK" | jq -r .data.note
#   expect: "…sample row(s) removed; 1 of your own record(s) were left untouched."
curl -s $BASE/api/shifts -H "Authorization: Bearer $TOK" | jq -r '.data[].role'       # only "Real Keeper"
```
**Then download the DB snapshot** (`/var/data/medioracle.db` from the Render disk) — your backup anchor.

> **Local full-UI rehearsal (optional, any time, no cloud):** the zip ships a prebuilt
> `frontend/dist` — run `uvicorn app.main:app --port 8000` from `backend/`, open
> `http://localhost:8000`, and do the entire manual journey locally (demo login, signup →
> empty workspace → opt-in samples → create a real record → clear → real survives, invoice
> in hospital currency, "Simulate batch", CSV exports). This is exactly the flow that was
> verified in rounds 3–6; the cloud steps only change WHERE it runs, not WHAT runs.

## Step 3 — forged-XFF boundary test (audit N8 — before trusting the rate limiter)
```sh
curl -s -o /dev/null $BASE/api/health -H "X-Forwarded-For: 1.2.3.4, 5.6.7.8"
# then in Render logs → find the request event → the "ip" field:
#   ip == Render's real client IP (NOT 1.2.3.4)  → first-XFF logic is correct, limiter trustworthy
#   ip == 1.2.3.4                                → ingress appends; tell me and I switch client_ip() to the trusted hop
```

## Step 4 — Vercel API proxy, THEN the full UI journey (R1: UI needs the proxy)
- Copy `deploy/vercel.json.proxy.example.json` → `frontend/vercel.json`, inserting the Render URL as the
  destination; commit on `review` (one tiny commit — changes no application code) → **auditor re-verifies
  the tree diff + suite (round-6 item 2) → then deploy Vercel from `review`.**
- Verify the production domain end-to-end:
```sh
curl -s https://medioracle.vercel.app/api/health | jq .data          # expect JSON now, not HTML
python3 scripts/smoke.py https://medioracle.vercel.app               # expect exit 0 — first time ever
```
- **Now the manual journeys on the live URL (synthetic data only):** signup (empty workspace) → opt-in
  samples → create a real record → clear → real survives → invoice in hospital currency → "Simulate batch"
  → export both CSVs → sign out/in. **Two-hospital isolation check:** register a second hospital, confirm
  neither sees the other's data. This flips the standing "live = unverified" label — not before.

## Step 5 — device & accessibility pass (audit gate D)
- Widths 320 / 360 / 375 / 390 px on iOS Safari + Android Chrome; landscape + text-zoom.
- No horizontal overflow on dashboard tiles, tables, auth forms, banners, topbar.
- Keyboard-only: every route, visible focus, logical order; screen-reader pass on tables/status messages.
- Lighthouse a11y + CWV (LCP/CLS/INP) on the production URL.

## Rollback at any point
- Frontend: Vercel instant rollback to the pre-proxy deployment (SPA-only shell — the known, safe state).
- Backend: Render suspend; data = restore the Step-2 DB snapshot.
- The proxy `vercel.json` is a one-file revert.

## Decision C menu (say the word, I build)
1. **Payment provider** — batch stays "Simulated" until you pick (Razorpay fits INR hospitals; Stripe if global-first).
2. **Offer/placement flow** — implement, or keep honestly disabled.
3. **HttpOnly-cookie session redesign** — recommended pre-launch; I'd scope it as: server sets `HttpOnly; Secure; SameSite=Lax` session cookie + CSRF token, drop localStorage, keep Bearer for API compat during migration.
4. **SMTP provider** — you create the account (Resend/SendGrid/SES/Postmark), I wire SMTP_* into Render env + verify sender/domain, then delivery/retry/bounce tests in staging.
