#!/usr/bin/env python3
"""MediOracle deployment smoke test (audit C1 remediation).

Asserts that a deployment is genuinely full-stack:
  1. GET  /api/health    → 200, application/json, service marker present
  2. GET  /api/shifts    → 401, application/json (a JSON error, not HTML)
  3. POST /api/auth/login (bad creds) → 401, application/json
  4. GET  /              → 200, text/html (the app itself)

Usage:
  python3 scripts/smoke.py                          # against localhost:5175
  python3 scripts/smoke.py https://medioracle.vercel.app
Exit code 0 = deployment is serving the real API. Non-zero = broken.
"""
import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5175").rstrip("/")
failures = []


def probe(name: str, path: str, expect_status: int, expect_ctype: str, expect_marker: str = None, method: str = "GET", body: bytes = None):
    url = BASE + path
    req = urllib.request.Request(url, data=body, method=method,
                                 headers={"Content-Type": "application/json"} if body else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            status, ctype, payload = r.status, r.headers.get("content-type", ""), r.read()
    except urllib.error.HTTPError as e:
        status, ctype, payload = e.code, e.headers.get("content-type", ""), e.read()
    ok = status == expect_status and ctype.startswith(expect_ctype)
    detail = f"{method} {path} → {status} {ctype.split(';')[0]}"
    if expect_marker:
        ok = ok and expect_marker.encode() in payload
    (print if ok else failures.append)(None) if False else None
    print(("✅" if ok else "❌"), detail, f"[{name}]")
    if not ok:
        failures.append(f"{name}: got {status} {ctype}, wanted {expect_status} {expect_ctype}"
                        + (f" containing {expect_marker!r}" if expect_marker else ""))
    return payload


# 1 — health must be REAL JSON from the API
payload = probe("health is JSON from the API", "/api/health", 200, "application/json", '"service":"medioracle-api"')
try:
    data = json.loads(payload).get("data", {})
    if data.get("db") != "ok":
        failures.append("health: db not ok")
    print("   health payload:", json.loads(payload)["data"])
except Exception as e:
    failures.append(f"health: payload not parseable JSON ({e})")

# 2 — an authenticated endpoint must answer with a JSON 401, not HTML 200
probe("unauthorized API call → JSON 401", "/api/shifts", 401, "application/json")

# 3 — a bad login must be a JSON 401, never the SPA shell
probe("bad login → JSON 401", "/api/auth/login", 401, "application/json",
      method="POST", body=json.dumps({"email": "no-such-user@smokecheck.demo", "password": "wrong-pass-1"}).encode())

# 4 — the app itself is HTML
probe("app shell served", "/", 200, "text/html")

print()
if failures:
    print("SMOKE TEST FAILED — this deployment is not serving the real API:")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("SMOKE TEST PASSED — API is live, JSON-typed, and DB-backed at", BASE)
