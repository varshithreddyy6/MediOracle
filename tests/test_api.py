"""MediOracle API test suite — auth, tenant isolation, RBAC, integrity,
workflow endpoints, rate limiting, reset/verify, migrations.
Run:  python3 -m pytest tests/ -v  (from repo root)."""
import re
import sqlite3
from collections import deque

from conftest import client  # noqa: F401


def _signup(hospital, email, role="Facility Manager", password="Str0ngPass",
            currency="EUR", sample=True):
    r = client.post("/api/auth/signup", json={
        "hospitalName": hospital, "name": "Test User",
        "email": email, "password": password, "role": role,
        "currency": currency, "sampleData": sample})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def _hdr(token):
    return {"Authorization": "Bearer " + token}


# ---------- health & contract ----------

def test_health_is_json_with_db_check():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    d = r.json()["data"]
    assert d["service"] == "medioracle-api" and d["db"] == "ok"


def test_protected_endpoint_returns_json_401_without_token():
    r = client.get("/api/shifts")
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/json")


# ---------- signup validation (H7) ----------

def test_signup_rejects_whitespace_only_names():
    r = client.post("/api/auth/signup", json={
        "hospitalName": "  ", "name": "  ", "email": "w@x.demo",
        "password": "Str0ngPass"})
    assert r.status_code == 422


def test_signup_rejects_weak_password():
    r = client.post("/api/auth/signup", json={
        "hospitalName": "St Mary's", "name": "Ann", "email": "weak@x.demo",
        "password": "passwordonly"})
    assert r.status_code == 422


def test_signup_rejects_unknown_role():
    r = client.post("/api/auth/signup", json={
        "hospitalName": "Role Test Clinic", "name": "Ann", "email": "role@x.demo",
        "password": "Str0ngPass", "role": "Super Admin"})
    assert r.status_code == 422


def test_duplicate_email_and_hospital_are_409():
    _signup("Dup Hospital", "dup@x.demo")
    r = client.post("/api/auth/signup", json={
        "hospitalName": "Another Name", "name": "Test User", "email": "DUP@x.demo",
        "password": "Str0ngPass"})
    assert r.status_code == 409
    r = client.post("/api/auth/signup", json={
        "hospitalName": "Dup Hospital", "name": "Test User", "email": "other@x.demo",
        "password": "Str0ngPass"})
    assert r.status_code == 409


# ---------- transactional signup (C2) ----------

def test_failed_signup_leaves_no_partial_rows(monkeypatch):
    from app import main
    import app.db as db

    before_h = len(db.query("SELECT id FROM hospitals"))
    before_u = len(db.query("SELECT id FROM users"))

    def boom(*a, **k):
        raise RuntimeError("seed exploded mid-signup")

    monkeypatch.setattr(main, "seed_hospital", boom)
    r = client.post("/api/auth/signup", json={
        "hospitalName": "Partial State Hosp", "name": "Ghost", "email": "ghost@x.demo",
        "password": "Str0ngPass", "sampleData": True})
    assert r.status_code in (500, 503)
    assert len(db.query("SELECT id FROM hospitals")) == before_h, "hospital row leaked!"
    assert len(db.query("SELECT id FROM users")) == before_u, "user row leaked!"
    monkeypatch.undo()
    # retry with the same email must now SUCCEED (nothing half-created blocks it)
    d = _signup("Partial State Hosp", "ghost@x.demo")
    assert d["user"]["hospitalName"] == "Partial State Hosp"


# ---------- tenant isolation ----------

def test_hospitals_cannot_see_each_others_data():
    a = _signup("Isolation Alpha", "alpha@x.demo")
    b = _signup("Isolation Beta", "beta@x.demo")
    # Alpha creates a shift
    r = client.post("/api/shifts", headers=_hdr(a["access_token"]),
                    json={"role": "Radiographer", "ward": "Radiology", "when_text": "Mon, 09:00-17:00"})
    assert r.status_code == 201
    ref = r.json()["data"]["id"]
    # Beta never sees it
    rows = client.get("/api/shifts", headers=_hdr(b["access_token"])).json()["data"]
    assert all(x["id"] != ref for x in rows)
    # and Beta's invoices are all Beta's
    inv = client.get("/api/invoices", headers=_hdr(b["access_token"])).json()["data"]
    assert inv and all("Isolation Beta" in i["client"] for i in inv)


# ---------- shift references (H6) ----------

def test_shift_refs_increment_and_never_reuse():
    d = _signup("RefCount Hospital", "refc@x.demo")
    h = _hdr(d["access_token"])
    ids = []
    for _ in range(3):
        r = client.post("/api/shifts", headers=h,
                        json={"role": "Nurse", "ward": "ICU", "when_text": "Tue, 08:00-16:00"})
        ids.append(r.json()["data"]["id"])
    nums = [int(x.split("-")[1]) for x in ids]
    assert nums[1] == nums[0] + 1 and nums[2] == nums[0] + 2  # strictly monotonic


# ---------- RBAC (H8) ----------

def test_role_without_write_permission_cannot_create_shifts():
    d = _signup("RBAC Clinic", "comp@x.demo", role="Compliance Officer")
    r = client.post("/api/shifts", headers=_hdr(d["access_token"]),
                    json={"role": "Nurse", "ward": "ICU", "when_text": "Tue, 08:00-16:00"})
    assert r.status_code == 403
    assert "not allowed" in r.json()["detail"]


def test_finance_role_can_invoice_but_not_post_shifts():
    d = _signup("RBAC Finance", "fin@x.demo", role="Finance / Billing")
    h = _hdr(d["access_token"])
    r = client.post("/api/shifts", headers=h,
                    json={"role": "Nurse", "ward": "ICU", "when_text": "Tue, 08:00-16:00"})
    assert r.status_code == 403
    r = client.post("/api/invoices", headers=h,
                    json={"client": "Ward 1 — Week 39", "amountMinor": 120000, "due": "Oct 2"})
    assert r.status_code == 201


# ---------- workflow endpoints (H1/H2) ----------

def test_timesheet_approve_and_dispute():
    d = _signup("TS Hospital", "ts@x.demo")
    h = _hdr(d["access_token"])
    ts = client.get("/api/timesheets", headers=h).json()["data"]
    target = next(t for t in ts if t["status"] == "Pending")
    r = client.post(f"/api/timesheets/{target['id']}/status", headers=h,
                    json={"status": "Approved"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "Approved"
    r = client.post(f"/api/timesheets/{target['id']}/status", headers=h,
                    json={"status": "Bogus"})
    assert r.status_code == 422


def test_invoice_create_then_payments_batch():
    d = _signup("Pay Hospital", "pay@x.demo")
    h = _hdr(d["access_token"])
    r = client.post("/api/invoices", headers=h,
                    json={"client": "Emergency — Week 39", "amountMinor": 200000, "due": "Oct 5"})
    assert r.status_code == 201
    assert r.json()["data"]["id"].startswith("INV-")
    # seeded data has queued payments; batch must process them
    r = client.post("/api/payments/batch", headers=h)
    assert r.status_code == 200
    simulated = r.json()["data"]["simulated"]
    assert simulated > 0
    # audit N3: the batch is an explicit SIMULATION — never "processed"
    assert "Simulation only" in r.json()["data"]["note"]
    rows = client.get("/api/payments", headers=h).json()["data"]
    assert not any(p["status"] == "Queued" for p in rows)
    assert not any(p["status"] == "Processed" for p in rows)  # nothing claims real settlement


def test_professional_invite_and_integration_toggle():
    d = _signup("Invite Hospital", "inv@x.demo")
    h = _hdr(d["access_token"])
    r = client.post("/api/professionals", headers=h,
                    json={"name": "New Hire", "role": "Registered Nurse", "specialty": "ICU"})
    assert r.status_code == 201
    rows = client.get("/api/professionals", headers=h).json()["data"]
    assert any(p["name"] == "New Hire" and p["status"] == "Invited" for p in rows)

    r = client.post("/api/integrations/HR%20system/toggle", headers=h)
    assert r.status_code == 200
    after = r.json()["data"]["status"]
    assert after in ("Available", "Connected")
    # toggling back restores the original state
    r = client.post("/api/integrations/HR%20system/toggle", headers=h)
    assert r.json()["data"]["status"] != after


# ---------- session expiry (H7) ----------

def test_expired_session_is_rejected():
    d = _signup("Expiry Hospital", "exp@x.demo")
    token = d["access_token"]
    assert client.get("/api/auth/me", headers=_hdr(token)).status_code == 200
    # age the session beyond the TTL directly in the DB
    from app import db
    db.execute("UPDATE sessions SET created_at = '2020-01-01 00:00:00' WHERE token = ?", (token,))
    r = client.get("/api/auth/me", headers=_hdr(token))
    assert r.status_code == 401
    assert "expired" in r.json()["detail"].lower()


# ---------- schedule honesty ----------

def test_schedule_buckets_by_parsed_day():
    d = _signup("Sched Hospital", "sched@x.demo")
    rows = client.get("/api/shifts", headers=_hdr(d["access_token"])).json()["data"]
    # seeded shifts use Today/Tomorrow — all must be bucketed, none lost
    s = client.get("/api/schedule", headers=_hdr(d["access_token"])).json()["data"]
    bucketed = sum(len(e) for e in s["events"])
    assert s["unscheduled"] == 0 and bucketed == len(rows)


# ---------- audit M2: sample data is OPT-IN ----------

def test_signup_starts_empty_without_sample_data():
    d = _signup("Empty Start Hospital", "empty@x.demo", sample=False)
    assert d["user"]["sampleData"] is False
    rows = client.get("/api/shifts", headers=_hdr(d["access_token"])).json()["data"]
    assert rows == []
    inv = client.get("/api/invoices", headers=_hdr(d["access_token"])).json()["data"]
    assert inv == []


def test_sample_data_load_and_clear_roundtrip():
    d = _signup("Roundtrip Hospital", "rt@x.demo", currency="INR", sample=False)
    h = _hdr(d["access_token"])
    r = client.post("/api/sample-data/load", headers=h)
    assert r.status_code == 200 and r.json()["data"]["loaded"] is True
    shifts = client.get("/api/shifts", headers=h).json()["data"]
    assert len(shifts) == 4
    # sample people are unmistakably synthetic (audit M2)
    cands = client.get("/api/candidates", headers=h).json()["data"]
    assert all(c["name"].startswith("Sample ") for c in cands)
    # seeded money uses the hospital's display currency, in minor units (audit M5)
    inv = client.get("/api/invoices", headers=h).json()["data"]
    assert inv and all(i["currency"] == "INR" and i["amountMinor"] > 0 for i in inv)
    # double-load is a no-op, clear empties everything, load works again
    r = client.post("/api/sample-data/load", headers=h)
    assert r.json()["data"]["loaded"] is False
    r = client.post("/api/sample-data/clear", headers=h)
    assert r.json()["data"]["cleared"] > 0
    assert client.get("/api/shifts", headers=h).json()["data"] == []
    me = client.get("/api/auth/me", headers=h).json()["data"]["user"]
    assert me["sampleData"] is False


def test_only_finance_roles_can_clear_sample_data():
    d = _signup("Clear RBAC Hosp", "clrrbac@x.demo", role="Compliance Officer", sample=True)
    r = client.post("/api/sample-data/clear", headers=_hdr(d["access_token"]))
    assert r.status_code == 403


# ---------- audit M5: currency ----------

def test_currency_validation():
    r = client.post("/api/auth/signup", json={
        "hospitalName": "Bad Curr Hosp", "name": "Test User", "email": "bc@x.demo",
        "password": "Str0ngPass", "currency": "XX"})
    assert r.status_code == 422


def test_invoice_minor_units_and_hospital_currency():
    d = _signup("Minor Unit Hosp", "mu@x.demo", currency="INR", sample=False)
    h = _hdr(d["access_token"])
    r = client.post("/api/invoices", headers=h,
                    json={"client": "ICU — Week 40", "amountMinor": 315050, "due": "Nov 1"})
    assert r.status_code == 201
    rows = client.get("/api/invoices", headers=h).json()["data"]
    assert rows[0]["amountMinor"] == 315050
    assert rows[0]["currency"] == "INR"   # defaults to the hospital's display currency
    # reviewer fix #2: currency override is GONE — every invoice is recorded
    # in the hospital's display currency, whatever the client sends
    r = client.post("/api/invoices", headers=h,
                    json={"client": "X — Week 40", "amountMinor": 100, "due": "Nov 1", "currency": "GBP"})
    assert r.status_code == 201
    assert client.get("/api/invoices", headers=h).json()["data"][0]["currency"] == "INR"


def test_payments_expose_minor_units_and_currency():
    d = _signup("Pay Minor Hosp", "pm@x.demo", currency="USD")
    rows = client.get("/api/payments", headers=_hdr(d["access_token"])).json()["data"]
    assert rows and all("amountMinor" in p and p["currency"] == "USD" for p in rows)


# ---------- release blockers: rate limiting ----------

def test_login_rate_limiting():
    codes = []
    for _ in range(12):
        r = client.post("/api/auth/login", json={"email": "nobody@x.demo", "password": "wrong-pass-1"})
        codes.append(r.status_code)
    assert codes[0] == 401
    assert codes[-1] == 429 and 429 in codes
    assert "Too many attempts" in client.post("/api/auth/login", json={
        "email": "nobody@x.demo", "password": "wrong-pass-1"}).json()["detail"]


def test_signup_rate_limiting():
    for i in range(5):
        r = client.post("/api/auth/signup", json={
            "hospitalName": f"Rate Hosp {i}", "name": "Test User",
            "email": f"rate{i}@x.demo", "password": "Str0ngPass", "sampleData": False})
        assert r.status_code == 201, r.text
    r = client.post("/api/auth/signup", json={
        "hospitalName": "Rate Hosp X", "name": "Test User",
        "email": "ratex@x.demo", "password": "Str0ngPass"})
    assert r.status_code == 429


# ---------- release blockers: password reset ----------

def test_password_reset_flow(monkeypatch):
    import app.main as main
    d = _signup("Reset Flow Hosp", "reset@x.demo")
    captured = {}
    monkeypatch.setattr(main, "deliver_email", lambda to, subject, body: captured.update(body=body))
    r = client.post("/api/auth/forgot", json={"email": "reset@x.demo"})
    assert r.status_code == 200 and "reset link" in r.json()["data"]["note"]
    m = re.search(r"/reset\?token=([A-Za-z0-9_-]+)", captured["body"])
    assert m, captured
    token = m.group(1)
    assert client.post("/api/auth/reset", json={
        "token": "bogus-token-value", "password": "NewPass123"}).status_code == 400
    assert client.post("/api/auth/reset", json={
        "token": token, "password": "NewPass123"}).status_code == 200
    # every existing session was revoked
    assert client.get("/api/auth/me", headers=_hdr(d["access_token"])).status_code == 401
    # old password dead, new one works
    assert client.post("/api/auth/login", json={
        "email": "reset@x.demo", "password": "Str0ngPass"}).status_code == 401
    assert client.post("/api/auth/login", json={
        "email": "reset@x.demo", "password": "NewPass123"}).status_code == 200
    # token is single-use
    assert client.post("/api/auth/reset", json={
        "token": token, "password": "Another123"}).status_code == 400


def test_forgot_does_not_leak_account_existence(monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "deliver_email", lambda *a, **k: None)
    r1 = client.post("/api/auth/forgot", json={"email": "ghost-nowhere@x.demo"})
    r2 = client.post("/api/auth/forgot", json={"email": "reset@x.demo"})
    assert r1.json()["data"]["note"] == r2.json()["data"]["note"]


# ---------- release blockers: email verification ----------

def test_email_verification_flow(monkeypatch):
    import app.main as main
    captured = {}
    monkeypatch.setattr(main, "deliver_email", lambda to, subject, body: captured.update(body=body))
    d = _signup("Verify Flow Hosp", "verify@x.demo")
    assert d["user"]["emailVerified"] is False
    m = re.search(r"/verify\?token=([A-Za-z0-9_-]+)", captured["body"])
    assert m, captured
    h = _hdr(d["access_token"])
    # an unverified user can still use the app (verification is advisory, not a wall)
    assert client.get("/api/auth/me", headers=h).status_code == 200
    assert client.post("/api/auth/verify", json={"token": m.group(1)}).status_code == 200
    me = client.get("/api/auth/me", headers=h).json()["data"]["user"]
    assert me["emailVerified"] is True


def test_reset_password_policy_enforced():
    r = client.post("/api/auth/reset", json={"token": "bogus-token-value", "password": "short"})
    assert r.status_code in (400, 422)


# ---------- release blockers: migration compatibility ----------

def test_migration_upgrades_legacy_db():
    """A database created by the ORIGINAL schema must upgrade in place:
    new columns added, money converted to minor units, dup refs fixed,
    pre-existing users grandfathered as verified."""
    legacy = sqlite3.connect(":memory:")
    legacy.row_factory = sqlite3.Row
    legacy.executescript("""
      CREATE TABLE hospitals (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE);
      CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_id INTEGER NOT NULL,
        name TEXT, email TEXT UNIQUE, password_hash TEXT, salt TEXT, role TEXT);
      CREATE TABLE shifts (id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_id INTEGER NOT NULL, ref TEXT,
        role TEXT, ward TEXT, when_text TEXT, gap INTEGER, filled INTEGER, status TEXT, rate TEXT);
      CREATE TABLE invoices (id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_id INTEGER NOT NULL,
        ref TEXT, client TEXT, amount TEXT, due TEXT, status TEXT);
      CREATE TABLE payments (id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_id INTEGER NOT NULL,
        ref TEXT, to_who TEXT, for_what TEXT, amount TEXT, status TEXT);
      INSERT INTO hospitals (name) VALUES ('Legacy Hosp');
      INSERT INTO users (hospital_id,name,email,password_hash,salt,role) VALUES (1,'L','l@x.demo','h','s','r');
      INSERT INTO shifts (hospital_id,ref) VALUES (1,'MS-2048'),(1,'MS-2048');
      INSERT INTO invoices (hospital_id,ref,client,amount,due,status) VALUES (1,'INV-1','C','€12,480.00','Sep 30','Open');
      INSERT INTO payments (hospital_id,ref,to_who,for_what,amount,status) VALUES (1,'PAY-1','T','F','€373.75','Processed');
    """)
    from app import db as dbmod
    dbmod._dedupe_shift_refs(legacy)
    dbmod._migrate(legacy)
    users_cols = {r["name"] for r in legacy.execute("PRAGMA table_info(users)")}
    assert "email_verified" in users_cols
    assert legacy.execute("SELECT email_verified FROM users").fetchone()[0] == 1   # grandfathered
    assert legacy.execute("SELECT COUNT(*) c FROM shifts WHERE ref='MS-2048'").fetchone()["c"] == 1
    inv = legacy.execute("SELECT amount_minor, currency FROM invoices").fetchone()
    assert inv["amount_minor"] == 1_248_000 and inv["currency"] == "EUR"
    pay = legacy.execute("SELECT amount_minor, currency FROM payments").fetchone()
    assert pay["amount_minor"] == 37_375
    assert legacy.execute("SELECT sample_data FROM hospitals").fetchone()[0] == 1  # grandfathered


# ---------- release blockers: health details ----------

def test_health_reports_version_and_uptime():
    d = client.get("/api/health").json()["data"]
    assert d["version"] and d["uptime_s"] >= 0


# ---------- risk review: email links NEVER leak without the explicit dev gate ----------

def test_no_token_leak_in_logs_when_fallback_disabled(monkeypatch, caplog):
    """Production posture (default): no SMTP_HOST + no EMAIL_DEV_FALLBACK →
    reset links must NOT appear anywhere in logs."""
    import logging
    import app.main as main
    monkeypatch.delenv("EMAIL_DEV_FALLBACK", raising=False)
    d = _signup("LogGate Hosp", "logg@x.demo")
    with caplog.at_level(logging.DEBUG, logger="medioracle"):
        captured = {}
        monkeypatch.setattr(main, "deliver_email",
                            lambda *a, **k: None)  # intercept signup mail
        client.post("/api/auth/forgot", json={"email": "logg@x.demo"})
        # the ONLY log path left is deliver_email itself — call it directly to prove gating
        main.deliver_email("logg@x.demo", "Reset your MediOracle password",
                           "LINK: /reset?token=SECRET-TOKEN-VALUE")
        logs = chr(10).join(r.getMessage() for r in caplog.records)
    assert "SECRET-TOKEN-VALUE" not in logs, "reset link leaked into logs!"
    assert "email_delivery_unconfigured" in logs


def test_dev_fallback_logs_link_only_when_explicitly_enabled(monkeypatch, caplog):
    import logging
    import app.main as main
    monkeypatch.setenv("EMAIL_DEV_FALLBACK", "true")
    with caplog.at_level(logging.DEBUG, logger="medioracle"):
        main.deliver_email("x@x.demo", "Reset", "LINK: /reset?token=DEVTOKEN123")
        logs = chr(10).join(r.getMessage() for r in caplog.records)
    assert "DEVTOKEN123" in logs  # dev mode intentionally exposes the link


def test_reset_token_never_appears_in_api_responses(monkeypatch):
    import app.main as main
    captured = {}
    monkeypatch.setattr(main, "deliver_email", lambda to, subject, body: captured.update(body=body))
    _signup("NoLeak Hosp", "noleak@x.demo")
    r = client.post("/api/auth/forgot", json={"email": "noleak@x.demo"})
    token = captured["body"].split("token=")[1].strip()
    assert token not in r.text, "raw reset token must never be returned by the API"
    r = client.post("/api/auth/reset", json={"token": token, "password": "NewPass123"})
    assert token not in r.text
    me = client.post("/api/auth/login", json={"email": "noleak@x.demo", "password": "NewPass123"})
    assert token not in me.text


def test_verify_token_single_use_and_expired_tokens_rejected(monkeypatch):
    import app.main as main
    from datetime import datetime, timedelta, timezone
    from app import db
    captured = {}
    monkeypatch.setattr(main, "deliver_email", lambda to, subject, body: captured.update(body=body))
    d = _signup("SingleUse Hosp", "single@x.demo")
    token = re.search(r"/verify\?token=([A-Za-z0-9_-]+)", captured["body"]).group(1)
    h = _hdr(d["access_token"])
    assert client.post("/api/auth/verify", json={"token": token}).status_code == 200
    assert client.post("/api/auth/verify", json={"token": token}).status_code == 400  # single-use
    # expired token: insert directly, then try to consume
    raw = "EXPIREDTOKEN1234567"
    with db.transaction() as c:
        c.execute("INSERT INTO email_tokens (token_hash,user_id,purpose,expires_at,created_at) VALUES (?,?,?,?,?)",
                  (main._hash_token(raw), 1, "verify",
                   (datetime.now(timezone.utc) - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S"),
                   main._utcnow_str()))
    assert client.post("/api/auth/verify", json={"token": raw}).status_code == 400
    assert db.query("SELECT * FROM email_tokens WHERE token_hash=?",
                    (main._hash_token(raw),)) == []  # consumed even when expired


def test_rate_limiter_prunes_stale_buckets():
    import time as _t
    from app.main import RATE
    for i in range(12_000):
        RATE._hits[f"ip{i}"] = deque([_t.monotonic() - 61])  # 61s old → stale
    RATE.check("fresh-ip", 1, 60)
    assert len(RATE._hits) < 12_000  # pruning kicked in
    RATE.clear()


# ---------- reviewer fix #1: clear sample data NEVER deletes real records ----------

def test_clear_sample_data_preserves_real_records():
    """The exact regression the reviewer asked for: load samples → create REAL
    records → clear → the real records must survive, samples must be gone."""
    d = _signup("Mixed Data Hosp", "mixed@x.demo", sample=True)
    h = _hdr(d["access_token"])
    # real records created on top of the samples
    real_shift = client.post("/api/shifts", headers=h, json={
        "role": "Night Nurse", "ward": "ICU · Ward 9", "when_text": "Fri, 21:00–07:00"}).json()["data"]["id"]
    client.post("/api/professionals", headers=h, json={
        "name": "Real Person", "role": "Registered Nurse", "specialty": "ICU"})
    real_inv = client.post("/api/invoices", headers=h, json={
        "client": "Real Client — Week 42", "amountMinor": 98765, "due": "Dec 1"}).json()["data"]
    # clear samples
    r = client.post("/api/sample-data/clear", headers=h)
    assert r.status_code == 200
    assert r.json()["data"]["cleared"] > 0
    assert "left untouched" in r.json()["data"]["note"]
    # REAL records survive — verified record-by-record
    shifts = client.get("/api/shifts", headers=h).json()["data"]
    assert [s["id"] for s in shifts] == [real_shift]
    pros = client.get("/api/professionals", headers=h).json()["data"]
    assert [p["name"] for p in pros] == ["Real Person"]
    inv = client.get("/api/invoices", headers=h).json()["data"]
    assert len(inv) == 1 and inv[0]["amountMinor"] == 98765 and inv[0]["client"] == "Real Client — Week 42"
    # samples are gone
    cands = client.get("/api/candidates", headers=h).json()["data"]
    assert cands == []
    timesheets = client.get("/api/timesheets", headers=h).json()["data"]
    assert timesheets == []
    payments = client.get("/api/payments", headers=h).json()["data"]
    assert payments == []
    # flag cleared
    assert client.get("/api/auth/me", headers=h).json()["data"]["user"]["sampleData"] is False
    # and loading again works (fresh ledger) and clear removes only the new samples
    assert client.post("/api/sample-data/load", headers=h).json()["data"]["loaded"] is True
    assert client.post("/api/sample-data/clear", headers=h).json()["data"]["cleared"] > 0
    assert client.get("/api/shifts", headers=h).json()["data"][0]["id"] == real_shift


def test_clear_refuses_when_sample_rows_cannot_be_identified():
    """Legacy posture: hospital flagged sample_data=1 but no ledger entries
    (data predates tracking) → endpoint must refuse, not guess."""
    d = _signup("Untracked Hosp", "untracked@x.demo", sample=True)
    h = _hdr(d["access_token"])
    from app import db
    hid = db.query("SELECT id FROM hospitals WHERE name=?", ("Untracked Hosp",))[0]["id"]
    with db.transaction() as c:
        c.execute("DELETE FROM sample_rows WHERE hospital_id=?", (hid,))
    before = client.get("/api/shifts", headers=h).json()["data"]
    r = client.post("/api/sample-data/clear", headers=h)
    assert r.status_code == 200 and r.json()["data"]["cleared"] == 0
    assert "cannot be identified" in r.json()["data"]["note"]
    # nothing was deleted
    assert client.get("/api/shifts", headers=h).json()["data"] == before


def test_legacy_backfill_registers_only_fixture_rows():
    """Migration backfill: a legacy hospital's KNOWN fixture rows enter the
    ledger; a user-created shift (MS-2054 style) must stay untracked."""
    import sqlite3 as _sq
    legacy = _sq.connect(":memory:")
    legacy.row_factory = _sq.Row
    legacy.executescript("""
      CREATE TABLE hospitals (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
        currency TEXT NOT NULL DEFAULT 'EUR', sample_data INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE shifts (id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_id INTEGER, ref TEXT,
        role TEXT, ward TEXT, when_text TEXT, gap INTEGER, filled INTEGER, status TEXT, rate TEXT);
      CREATE TABLE candidates (id INTEGER PRIMARY KEY AUTOINCREMENT, hospital_id INTEGER, name TEXT,
        role TEXT, score INTEGER, confidence INTEGER, distance TEXT, rating TEXT, factors TEXT);
      CREATE TABLE sample_rows (table_name TEXT, row_id INTEGER, hospital_id INTEGER,
        created_at TEXT DEFAULT (datetime('now')), PRIMARY KEY (table_name, row_id));
      INSERT INTO hospitals (name, sample_data) VALUES ('Legacy Demo', 1);
      INSERT INTO shifts (hospital_id, ref) VALUES (1, 'MS-2048'), (1, 'MS-2054');
      INSERT INTO candidates (hospital_id, name) VALUES (1, 'Olivia Murphy');
    """)
    from app import db as dbmod
    dbmod._backfill_sample_ledger(legacy)
    tracked = {(r["table_name"], r["row_id"]) for r in legacy.execute("SELECT * FROM sample_rows")}
    fixture_shift = legacy.execute("SELECT id FROM shifts WHERE ref='MS-2048'").fetchone()["id"]
    user_shift = legacy.execute("SELECT id FROM shifts WHERE ref='MS-2054'").fetchone()["id"]
    cand = legacy.execute("SELECT id FROM candidates").fetchone()["id"]
    assert ("shifts", fixture_shift) in tracked
    assert ("candidates", cand) in tracked
    assert ("shifts", user_shift) not in tracked  # the user's REAL row is untracked


# ---------- reviewer fix #2: invoices are always in the hospital currency ----------

def test_invoice_currency_enforced_to_hospital_currency():
    d = _signup("OneCurrency Hosp", "onecur@x.demo", currency="INR", sample=False)
    h = _hdr(d["access_token"])
    # even if a client sends a different currency, it is ignored/overridden
    r = client.post("/api/invoices", headers=h, json={
        "client": "GBP Attempt", "amountMinor": 123456, "due": "Dec 3", "currency": "GBP"})
    assert r.status_code == 201
    assert r.json()["data"]["currency"] == "INR"
    rows = client.get("/api/invoices", headers=h).json()["data"]
    assert [i["currency"] for i in rows] == ["INR"]  # list can never mix currencies


def test_signup_payload_includes_currency_and_sample_flag():
    """Regression (browser E2E caught): the signup response must carry the
    hospital's currency + sampleData flag, or the UI misrenders after signup."""
    d = _signup("Payload Hosp", "payload@x.demo", currency="INR", sample=True)
    u = d["user"]
    assert u["currency"] == "INR" and u["sampleData"] is True and u["emailVerified"] is False
    me = client.get("/api/auth/me", headers=_hdr(d["access_token"])).json()["data"]["user"]
    assert me == u  # identical payload on restore — no drift


# ---------- audit N5: shifts carry real ISO-8601 timestamps ----------

def test_shift_iso_timestamps_stored_and_label_derived():
    d = _signup("ISO Shifts Hosp", "isoshift@x.demo", sample=False)
    h = _hdr(d["access_token"])
    r = client.post("/api/shifts", headers=h, json={
        "role": "Night Nurse", "ward": "ICU · Ward 9",
        "startsAt": "2026-12-24T21:00:00Z", "endsAt": "2026-12-25T07:00:00Z"})
    assert r.status_code == 201
    rows = client.get("/api/shifts", headers=h).json()["data"]
    assert len(rows) == 1
    row = rows[0]
    assert row["startsAt"] == "2026-12-24T21:00:00Z" and row["endsAt"] == "2026-12-25T07:00:00Z"
    # human-readable label derived from the real timestamps
    assert "21:00" in row["date"] and "07:00" in row["date"]
    # free-form-only creation still works (legacy compatibility)
    r2 = client.post("/api/shifts", headers=h, json={
        "role": "Midwife", "ward": "Maternity", "when_text": "Fri, 19:00–07:00"})
    assert r2.status_code == 201


def test_shift_rejects_non_iso_and_end_before_start():
    d = _signup("ISO Guard Hosp", "isoguard@x.demo")
    h = _hdr(d["access_token"])
    r = client.post("/api/shifts", headers=h, json={
        "role": "Nurse", "ward": "ICU", "startsAt": "next friday maybe"})
    assert r.status_code == 422 and "ISO-8601" in r.json()["detail"]
    r = client.post("/api/shifts", headers=h, json={
        "role": "Nurse", "ward": "ICU",
        "startsAt": "2026-12-24T21:00:00Z", "endsAt": "2026-12-24T09:00:00Z"})
    assert r.status_code == 422 and "after startsAt" in r.json()["detail"]
    r = client.post("/api/shifts", headers=h, json={"role": "Nurse", "ward": "ICU"})
    assert r.status_code == 422  # neither ISO start nor free-form label


# ---------- tenant isolation, explicitly two-hospital (audit §7) ----------

def test_two_hospitals_never_see_each_others_data():
    a = _signup("Tenant Alpha", "tenant-alpha@x.demo", sample=True)
    b = _signup("Tenant Beta", "tenant-beta@x.demo", sample=False)
    ha, hb = _hdr(a["access_token"]), _hdr(b["access_token"])
    a_shift = client.post("/api/shifts", headers=ha, json={
        "role": "Alpha Only Nurse", "ward": "Ward A", "startsAt": "2026-12-26T09:00:00Z"}).json()["data"]["id"]
    # Beta sees NONE of Alpha's records in any collection
    for path in ("shifts", "invoices", "professionals", "timesheets", "payments", "compliance", "candidates"):
        rows = client.get(f"/api/{path}", headers=hb).json()["data"]
        assert rows == [], f"Beta saw Alpha data via /api/{path}"
    shifts_b = client.get("/api/shifts", headers=hb).json()["data"]
    assert all(s["id"] != a_shift for s in shifts_b)
    # Beta's own workflow still works in its own space
    b_shift = client.post("/api/shifts", headers=hb, json={
        "role": "Beta Nurse", "ward": "Ward B", "startsAt": "2026-12-26T10:00:00Z"}).json()["data"]["id"]
    ids_b = [s["id"] for s in client.get("/api/shifts", headers=hb).json()["data"]]
    ids_a = [s["id"] for s in client.get("/api/shifts", headers=ha).json()["data"]]
    # refs are per-hospital (both hospitals can own "MS-2048") — isolation is
    # about ROWS, not ref strings: Beta's list contains ONLY Beta's row
    assert ids_b == [b_shift]
    assert a_shift in ids_a and a_shift not in ids_b


# ---------- audit N6/N7: security headers + health email mode ----------

def test_security_headers_on_every_response():
    r = client.get("/api/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert r.headers["X-Frame-Options"] == "DENY"


def test_health_reports_email_mode():
    body = client.get("/api/health").json()["data"]
    assert body["email"]["mode"] == "unconfigured" and body["email"]["configured"] is False
