"""MediOracle API — FastAPI + SQLite.

Auth: email/password (PBKDF2-SHA256) with server-side session tokens that
EXPIRE (default 7 days). Every data endpoint is scoped to the signed-in
user's hospital, so multiple hospitals coexist with strict isolation.
Write endpoints are role-gated (RBAC). Signup is transactional: hospital,
user, seed data and session commit together or not at all.

Operations: JSON request logging with request IDs, per-IP rate limiting on
auth endpoints, DB-checked readiness probe, password reset + email
verification (token-based; email delivery via SMTP env or dev log fallback).
"""
import hashlib
import hmac
import json as _json
import logging
import os
import secrets
import sqlite3
import time
import traceback
import uuid
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException, Depends, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from . import db
from .seed import seed_hospital, SYMBOLS

# ---------- configuration (env-driven; sane defaults for local dev) ----------

SEED_DEMO = os.getenv("SEED_DEMO_DATA", "true").lower() == "true"
SESSION_TTL_HOURS = int(os.getenv("SESSION_TTL_HOURS", "168"))  # 7 days
ALLOWED_ORIGINS = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
API_VERSION = "1.2.0"
_STARTED_AT = time.time()

# ---------- roles & authorization (RBAC) ----------

ROLES = (
    "Facility Manager", "Staffing Coordinator", "Compliance Officer",
    "Finance / Billing", "Administrator",
)
WRITE_ROLES = {"Facility Manager", "Staffing Coordinator", "Administrator"}
FINANCE_ROLES = {"Facility Manager", "Finance / Billing", "Administrator"}
ALLOWED_CURRENCIES = ("EUR", "INR", "USD", "GBP", "AED", "CAD", "AUD")


def require_role(user: dict, allowed: set[str], action: str) -> None:
    """Server-side authorization — UI visibility alone is never trusted."""
    if user.get("role") not in allowed:
        raise HTTPException(
            403, f"Your role ({user.get('role')}) is not allowed to {action}. "
                 "Ask an administrator for access.")
    return None


# ---------- observability: structured JSON logging + request IDs ----------

LOGGER = logging.getLogger("medioracle")


def _log(level: str, event: str, **fields) -> None:
    """One JSON object per line — parseable by any log drain (Better Stack,
    CloudWatch, Loki…). Attach a request-id via the `request_id` field."""
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "level": level, "event": event, **fields}
    getattr(LOGGER, level)(_json.dumps(record, default=str))


def client_ip(request: Request) -> str:
    """Real client IP when behind a proxy (Vercel/Render set X-Forwarded-For).

    TOPOLOGY NOTE (audit N8): taking the FIRST XFF entry is correct when the
    ingress proxy OVERWRITES client-supplied forwarding headers (Render's
    load balancer does). If your ingress APPENDS instead (e.g. some CDN
    setups), the first entry becomes client-controlled and this must switch
    to the last entry added by the trusted hop. Verify at the deployed
    boundary by sending a forged `X-Forwarded-For` and checking the
    `ip` field in the request log — before relying on the rate limiter."""
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ---------- rate limiting (per-IP sliding window, in-process) ----------
# NOTE: state lives in this process's memory. Fine for the single-instance
# deployment this repo ships; for multi-instance scale-out move to Redis
# (same interface).

class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque] = {}

    def check(self, key: str, limit: int, window_s: int) -> None:
        now = time.monotonic()
        # opportunistic prune — bounds memory when many unique client IPs appear
        if len(self._hits) > 10_000:
            for k in [k for k, dq in self._hits.items()
                      if not dq or now - dq[-1] >= window_s]:
                del self._hits[k]
        dq = self._hits.setdefault(key, deque())
        while dq and now - dq[0] >= window_s:
            dq.popleft()
        if len(dq) >= limit:
            retry = int(window_s - (now - dq[0])) + 1
            raise HTTPException(429, f"Too many attempts — try again in {retry}s.")
        dq.append(now)

    def clear(self) -> None:
        """Test helper — wipes all buckets."""
        self._hits.clear()


RATE = RateLimiter()

RATE_LIMITS = {
    "login": (10, 60),      # 10 attempts / minute / IP
    "signup": (5, 300),     # 5 signups / 5 minutes / IP
    "forgot": (3, 600),     # 3 reset emails / 10 minutes / IP
    "reset": (5, 600),      # 5 reset submissions / 10 minutes / IP
    "verify": (30, 300),    # verification checks are cheap
}


def rate_limit(request: Request, bucket: str) -> None:
    limit, window = RATE_LIMITS[bucket]
    try:
        RATE.check(f"{bucket}:{client_ip(request)}", limit, window)
    except HTTPException as e:
        _log("warning", "rate_limited", bucket=bucket, ip=client_ip(request),
             path=request.url.path)
        e.headers = {"Retry-After": str(RATE_LIMITS[bucket][1])}
        raise


# ---------- helpers ----------

def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()


def make_token() -> str:
    return secrets.token_urlsafe(32)


def _utcnow_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _session_cutoff_str() -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=SESSION_TTL_HOURS)).strftime("%Y-%m-%d %H:%M:%S")


def user_from_token(token: str) -> Optional[dict]:
    # Opportunistic cleanup of expired sessions, then expiry-checked lookup.
    db.execute("DELETE FROM sessions WHERE created_at < ?", (_session_cutoff_str(),))
    rows = db.query(
        """SELECT u.id, u.hospital_id, u.name, u.email, u.role,
                  u.email_verified,
                  h.name AS hospital_name, h.currency AS currency,
                  h.sample_data AS sample_data
           FROM sessions s JOIN users u ON u.id = s.user_id
           JOIN hospitals h ON h.id = u.hospital_id
           WHERE s.token = ? AND s.created_at >= ?""",
        (token, _session_cutoff_str()))
    return dict(rows[0]) if rows else None


def auth(required: bool = True):
    def dep(authorization: Optional[str] = Header(default=None, alias="Authorization")) -> dict:
        if not authorization or not authorization.lower().startswith("bearer "):
            if required:
                raise HTTPException(401, "Not authenticated")
            return {}
        user = user_from_token(authorization.split(" ", 1)[1].strip())
        if not user and required:
            raise HTTPException(401, "Session expired or invalid. Sign in again.")
        return user or {}
    return dep


# ---------- models (inputs trimmed BEFORE length validation) ----------

def _password_ok(v: str) -> str:
    if not any(c.isdigit() for c in v) or not any(c.isalpha() for c in v):
        raise ValueError("password must contain at least one letter and one digit")
    return v


class SignUpIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    hospitalName: str = Field(min_length=2, max_length=120)
    role: str = "Facility Manager"
    currency: str = "EUR"          # display currency for billing/payments (ISO-4217)
    sampleData: bool = False       # OPT-IN sample dataset (audit M2)

    @field_validator("name", "hospitalName", "role", mode="before")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v

    @field_validator("password")
    @classmethod
    def _password_policy(cls, v: str) -> str:
        return _password_ok(v)

    @field_validator("role")
    @classmethod
    def _known_role(cls, v: str) -> str:
        if v not in ROLES:
            raise ValueError(f"role must be one of: {', '.join(ROLES)}")
        return v

    @field_validator("currency")
    @classmethod
    def _known_currency(cls, v: str) -> str:
        if v not in ALLOWED_CURRENCIES:
            raise ValueError(f"currency must be one of: {', '.join(ALLOWED_CURRENCIES)}")
        return v


class SignInIn(BaseModel):
    email: EmailStr
    password: str

    @field_validator("email", mode="before")
    @classmethod
    def _strip_email(cls, v: str) -> str:
        return v.strip().lower() if isinstance(v, str) else v


class ShiftIn(BaseModel):
    """New shifts store real ISO-8601 timestamps (audit N5) in `starts_at` /
    `ends_at`. Legacy free-form `when_text` remains accepted for
    compatibility; when omitted it is DERIVED from the ISO timestamps so the
    calendar always has a human-readable label."""
    role: str = Field(min_length=2, max_length=80)
    ward: str = Field(min_length=2, max_length=80)
    when_text: Optional[str] = Field(default=None, max_length=80)
    startsAt: Optional[str] = Field(default=None, description="ISO-8601, e.g. 2026-12-24T09:00:00Z or with offset")
    endsAt: Optional[str] = Field(default=None, description="ISO-8601")
    rate: str = Field(default="", max_length=40)

    @field_validator("role", "ward", "when_text", "rate", mode="before")
    @classmethod
    def _strip(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if isinstance(v, str) else v

    @field_validator("startsAt", "endsAt")
    @classmethod
    def _iso(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        try:
            datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("must be an ISO-8601 timestamp, e.g. 2026-12-24T09:00:00Z")
        return v

    @model_validator(mode="after")
    def _need_some_date(self):
        if not self.when_text and not self.startsAt:
            raise ValueError("provide 'startsAt' (ISO-8601) or 'whenText'")
        return self


class InvoiceIn(BaseModel):
    """Invoices are ALWAYS recorded in the hospital's display currency
    (reviewer fix #2) — no per-invoice currency override, so totals can never
    mix currencies without conversion."""
    client: str = Field(min_length=2, max_length=120)
    due: str = Field(min_length=2, max_length=40)
    amountMinor: int = Field(ge=0, le=10_000_000_000_000, description="amount in MINOR units (paise/cents)")

    @field_validator("client", "due", mode="before")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v


class TimesheetStatusIn(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def _allowed(cls, v: str) -> str:
        v = v.strip()
        if v not in ("Approved", "Disputed", "Pending"):
            raise ValueError("status must be Approved, Disputed or Pending")
        return v


class ProfessionalIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    role: str = Field(min_length=2, max_length=80)
    specialty: str = Field(min_length=2, max_length=80)

    @field_validator("name", "role", "specialty", mode="before")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v


class ForgotIn(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def _strip_email(cls, v: str) -> str:
        return v.strip().lower() if isinstance(v, str) else v


class ResetIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def _password_policy(cls, v: str) -> str:
        return _password_ok(v)


class VerifyIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


# ---------- app ----------

@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    # demo hospital (AVT) — recreated if the DB is fresh; disable in
    # production with SEED_DEMO_DATA=false.
    if SEED_DEMO and not db.query("SELECT id FROM users WHERE email = ?", ("anna@avthospitals.demo",)):
        with db.transaction() as c:
            hid = c.execute(
                "INSERT INTO hospitals (name,currency,sample_data) VALUES (?,?,1)",
                ("AVT Hospitals", "EUR")).lastrowid
            salt = secrets.token_hex(16)
            c.execute(
                "INSERT INTO users (hospital_id,name,email,password_hash,salt,role,email_verified) VALUES (?,?,?,?,?,?,1)",
                (hid, "Anna Williams", "anna@avthospitals.demo",
                 hash_password("Demo@2026", salt), salt, "Facility Manager"))
            seed_hospital(hid, "AVT Hospitals", "EUR", conn=c)
    yield


app = FastAPI(title="MediOracle API", version=API_VERSION, lifespan=lifespan)

if ALLOWED_ORIGINS != ["*"]:
    app.add_middleware(
        CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_credentials=True,
        allow_methods=["*"], allow_headers=["*"],
    )
else:
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
    )


@app.middleware("http")
async def request_logging(request: Request, call_next):
    request_id = uuid.uuid4().hex[:12]
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        _log("error", "unhandled_exception", request_id=request_id,
             method=request.method, path=request.url.path,
             ip=client_ip(request), traceback=traceback.format_exc())
        raise
    duration_ms = round((time.perf_counter() - start) * 1000, 1)
    response.headers["X-Request-ID"] = request_id
    # baseline security headers (audit N6) — token stays in localStorage until
    # a HttpOnly-cookie session design lands, so every hardening layer counts
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    _log("info", "request", request_id=request_id, method=request.method,
         path=request.url.path, status=response.status_code,
         duration_ms=duration_ms, ip=client_ip(request))
    return response


@app.exception_handler(RequestValidationError)
async def readable_validation_error(request: Request, exc: RequestValidationError):
    """Turn Pydantic's detail array into one readable, frontend-ready message."""
    parts = []
    for err in exc.errors():
        field = ".".join(str(p) for p in err.get("loc", [])[1:] if p != "body")
        parts.append(f"{field}: {err.get('msg', 'invalid value')}")
    msg = "; ".join(parts) or "Invalid request."
    return JSONResponse(status_code=422, content={"detail": msg})


def user_payload(u: dict) -> dict:
    return {"id": f"u-{u['id']}", "name": u["name"], "email": u["email"],
            "role": u["role"], "hospitalName": u["hospital_name"],
            "currency": u.get("currency", "EUR"),
            "sampleData": bool(u.get("sample_data")),
            "emailVerified": bool(u.get("email_verified"))}


# ---------- auth ----------

@app.post("/api/auth/signup", status_code=201)
def signup(body: SignUpIn, request: Request):
    rate_limit(request, "signup")
    email = body.email.lower().strip()
    token = make_token()
    try:
        with db.transaction() as c:
            if c.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
                raise HTTPException(409, "An account with this email already exists. Sign in instead.")
            if c.execute("SELECT id FROM hospitals WHERE name = ?", (body.hospitalName,)).fetchone():
                raise HTTPException(409, "A hospital with this name is already registered. Use a distinct name.")
            hid = c.execute(
                "INSERT INTO hospitals (name,currency,sample_data) VALUES (?,?,?)",
                (body.hospitalName, body.currency, 1 if body.sampleData else 0)).lastrowid
            salt = secrets.token_hex(16)
            uid = c.execute(
                "INSERT INTO users (hospital_id,name,email,password_hash,salt,role) VALUES (?,?,?,?,?,?)",
                (hid, body.name, email, hash_password(body.password, salt), salt, body.role)).lastrowid
            if body.sampleData:  # OPT-IN only (audit M2) — production starts empty
                seed_hospital(hid, body.hospitalName, body.currency, conn=c)
            verify_token = _create_email_token(c, uid, "verify", 1440)  # 24h
            c.execute("INSERT INTO sessions (token,user_id,created_at) VALUES (?,?,?)",
                      (token, uid, _utcnow_str()))
    except HTTPException:
        raise
    except sqlite3.IntegrityError:
        # concurrent race with a duplicate signup — stable, honest 409
        raise HTTPException(409, "That email or hospital name is already registered.")
    # verification email goes out only after the transaction has committed
    _app_base = os.getenv("PUBLIC_APP_URL", "http://localhost:5175")
    deliver_email(
        email, "Verify your MediOracle email",
        f"Welcome to MediOracle, {body.name}.\n\nConfirm your email address (link valid 24 hours):\n"
        f"{_app_base}/verify?token={verify_token}\n\nIf you didn't create this account, ignore this email.")
    user = {"id": uid, "hospital_id": hid, "name": body.name, "email": email,
            "role": body.role, "hospital_name": body.hospitalName,
            "currency": body.currency,
            "sample_data": 1 if body.sampleData else 0,
            "email_verified": 0}
    return {"data": {"user": user_payload(user), "access_token": token, "token_type": "bearer"}}


@app.post("/api/auth/login")
def login(body: SignInIn, request: Request):
    rate_limit(request, "login")
    rows = db.query(
        """SELECT u.*, h.name AS hospital_name, h.currency AS currency,
                  h.sample_data AS sample_data
           FROM users u
           JOIN hospitals h ON h.id = u.hospital_id
           WHERE u.email = ?""", (body.email,))
    if not rows:
        raise HTTPException(401, "No account found for this email. Create your hospital workspace.")
    u = rows[0]
    if not hmac.compare_digest(u["password_hash"], hash_password(body.password, u["salt"])):
        raise HTTPException(401, "Incorrect password. Try again.")
    token = make_token()
    db.execute("INSERT INTO sessions (token,user_id,created_at) VALUES (?,?,?)",
               (token, u["id"], _utcnow_str()))
    return {"data": {"user": user_payload(dict(u)), "access_token": token, "token_type": "bearer"}}


@app.post("/api/auth/logout")
def logout(authorization: Optional[str] = Header(default=None, alias="Authorization")):
    if authorization and authorization.lower().startswith("bearer "):
        db.execute("DELETE FROM sessions WHERE token = ?", (authorization.split(" ", 1)[1].strip(),))
    return {"data": {"ok": True}}


@app.get("/api/auth/me")
def me(user: dict = Depends(auth())):
    return {"data": {"user": user_payload(user)}}


# ---------- email tokens: password reset + email verification ----------
# Tokens are stored HASHED (SHA-256), single-purpose and expiring; raw tokens
# exist only in the emailed link. Real delivery needs SMTP env vars — without
# them the message (with the link) is logged on the server (dev fallback).

def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _create_email_token(c, user_id: int, purpose: str, ttl_minutes: int) -> str:
    raw = make_token()
    expires = (datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).strftime("%Y-%m-%d %H:%M:%S")
    c.execute("INSERT INTO email_tokens (token_hash,user_id,purpose,expires_at,created_at) VALUES (?,?,?,?,?)",
              (_hash_token(raw), user_id, purpose, expires, _utcnow_str()))
    return raw


def _consume_email_token(raw: str, purpose: str) -> Optional[dict]:
    rows = db.query("SELECT * FROM email_tokens WHERE token_hash=? AND purpose=?",
                    (_hash_token(raw), purpose))
    if not rows:
        return None
    row = dict(rows[0])
    db.execute("DELETE FROM email_tokens WHERE token_hash=?", (row["token_hash"],))
    if row["expires_at"] < _utcnow_str():
        return None  # expired — already deleted above
    u = db.query("SELECT * FROM users WHERE id=?", (row["user_id"],))
    return dict(u[0]) if u else None


def deliver_email(to: str, subject: str, body: str) -> None:
    """Send via SMTP when configured. WITHOUT SMTP_HOST this deployment cannot
    send email — and the message body (which contains one-time links) is only
    written to the server log when EMAIL_DEV_FALLBACK=true is EXPLICITLY set
    (development only). Otherwise a metadata-only warning is logged and an
    administrator must recover accounts via scripts/admin_reset.py.

    Production email delivery requires: SMTP_HOST, SMTP_PORT (default 587),
    SMTP_USER, SMTP_PASS, SMTP_FROM, PUBLIC_APP_URL. Any SMTP provider works
    (Resend, SendGrid, SES, Postmark…).
    """
    host = os.getenv("SMTP_HOST")
    if not host:
        if os.getenv("EMAIL_DEV_FALLBACK", "false").lower() == "true":
            # DEV ONLY — one-time links must never leak into production logs
            _log("info", "email_dev_fallback", to=to, subject=subject, body=body)
        else:
            _log("warning", "email_delivery_unconfigured", to=to, subject=subject,
                 hint="Email NOT sent: set SMTP_HOST/SMTP_PORT/SMTP_USER/SMTP_PASS/SMTP_FROM "
                      "(or EMAIL_DEV_FALLBACK=true in development). For account recovery "
                      "without email, run scripts/admin_reset.py on the server.")
        return
    try:
        import smtplib
        from email.message import EmailMessage
        msg = EmailMessage()
        msg["From"] = os.getenv("SMTP_FROM", "MediOracle <no-reply@medioracle.app>")
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=15) as s:
            s.starttls()
            if os.getenv("SMTP_USER"):
                s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASS", ""))
            s.send_message(msg)
        _log("info", "email_sent", to=to, subject=subject)
    except Exception:
        _log("error", "email_failed", to=to, subject=subject,
             traceback=traceback.format_exc())


@app.post("/api/auth/forgot")
def forgot(body: ForgotIn, request: Request):
    rate_limit(request, "forgot")
    email = body.email
    response = {"data": {"ok": True,
                "note": "If an account exists for this email, a reset link has been sent."}}
    rows = db.query("SELECT id, name FROM users WHERE email=?", (email,))
    if not rows:
        return response  # identical response — no account enumeration
    user = dict(rows[0])
    with db.transaction() as c:
        raw = _create_email_token(c, user["id"], "reset", 60)  # 60 minutes
    base = os.getenv("PUBLIC_APP_URL", "http://localhost:5175")
    deliver_email(email, "Reset your MediOracle password",
                  f"Hi {user['name']},\n\nReset your password (link valid 60 minutes):\n"
                  f"{base}/reset?token={raw}\n\nIf you didn't request this, you can ignore this email.")
    return response


@app.post("/api/auth/reset")
def reset(body: ResetIn, request: Request):
    rate_limit(request, "reset")
    user = _consume_email_token(body.token, "reset")
    if not user:
        raise HTTPException(400, "This reset link is invalid or has expired. Request a new one.")
    salt = secrets.token_hex(16)
    with db.transaction() as c:
        c.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?",
                  (hash_password(body.password, salt), salt, user["id"]))
        # a reset revokes every existing session — forced re-login everywhere
        c.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
    _log("info", "password_reset", user_id=user["id"])
    return {"data": {"ok": True}}


@app.post("/api/auth/verify")
def verify(body: VerifyIn, request: Request):
    rate_limit(request, "verify")
    user = _consume_email_token(body.token, "verify")
    if not user:
        raise HTTPException(400, "This verification link is invalid or has expired.")
    db.execute("UPDATE users SET email_verified=1 WHERE id=?", (user["id"],))
    return {"data": {"ok": True, "email": user["email"]}}


# ---------- sample data (audit M2): explicit load / clear ----------

_SAMPLE_TABLES = ("wards", "shifts", "candidates", "timesheets", "invoices",
                  "payments", "professionals", "compliance", "integrations")


def _set_sample_flag(hid: int, flag: int) -> None:
    db.execute("UPDATE hospitals SET sample_data=? WHERE id=?", (flag, hid))


@app.post("/api/sample-data/load")
def load_sample_data(user: dict = Depends(auth())):
    require_role(user, WRITE_ROLES, "load sample data")
    hid = user["hospital_id"]
    if bool(db.query("SELECT sample_data FROM hospitals WHERE id=?", (hid,))[0]["sample_data"]):
        return {"data": {"loaded": False, "note": "Sample data is already loaded."}}
    with db.transaction() as c:
        seed_hospital(hid, user["hospital_name"], user.get("currency", "EUR"), conn=c)
        c.execute("UPDATE hospitals SET sample_data=1 WHERE id=?", (hid,))
    return {"data": {"loaded": True}}


@app.post("/api/sample-data/clear")
def clear_sample_data(user: dict = Depends(auth())):
    """Delete ONLY rows recorded in the sample_rows ledger (reviewer fix #1).
    Records the hospital created itself (shifts, professionals, invoices…)
    are never in the ledger and are never touched. For legacy databases where
    sample rows cannot be identified with confidence, the endpoint REFUSES
    rather than guess."""
    require_role(user, WRITE_ROLES, "clear sample data")
    hid = user["hospital_id"]
    with db.transaction() as c:
        tracked = {r["table_name"] for r in c.execute(
            "SELECT DISTINCT table_name FROM sample_rows WHERE hospital_id=?", (hid,))}
        cleared = 0
        for t in tracked & set(_SAMPLE_TABLES):
            ids = [r["row_id"] for r in c.execute(
                "SELECT row_id FROM sample_rows WHERE hospital_id=? AND table_name=?",
                (hid, t))]
            if ids:
                qmarks = ",".join("?" * len(ids))
                cleared += c.execute(
                    f"DELETE FROM {t} WHERE hospital_id=? AND id IN ({qmarks})",
                    (hid, *ids)).rowcount
            c.execute("DELETE FROM sample_rows WHERE hospital_id=? AND table_name=?", (hid, t))

        # anything left untracked is NOT sample data — count it, never delete it
        leftover = 0
        for t in _SAMPLE_TABLES:
            leftover += c.execute(f"SELECT COUNT(*) AS n FROM {t} WHERE hospital_id=?",
                                  (hid,)).fetchone()["n"]

        if leftover > 0 and cleared == 0:
            # legacy data that predates the ledger — refuse rather than guess
            return {"data": {"cleared": 0,
                    "note": "Sample rows for this hospital predate sample tracking and "
                            "cannot be identified safely. Nothing was deleted. "
                            "Ask an administrator to remove them manually."}}
        c.execute("UPDATE hospitals SET sample_data=0 WHERE id=?", (hid,))
    note = (f"{cleared} sample row(s) removed; {leftover} of your own record(s) were left untouched."
            if leftover else f"{cleared} sample row(s) removed.")
    return {"data": {"cleared": cleared, "note": note}}


# ---------- analytics (hospital-scoped, computed from REAL rows only) ----------

@app.get("/api/analytics/workforce")
def workforce(user: dict = Depends(auth())):
    hid = user["hospital_id"]
    wards = db.query("SELECT SUM(filled) f, SUM(required) r FROM wards WHERE hospital_id=?", (hid,))
    confirmed, required = (wards[0]["f"] or 0), (wards[0]["r"] or 0)
    coverage = round(confirmed / required * 100) if required else 0
    shifts = db.query("SELECT gap, filled, status FROM shifts WHERE hospital_id=?", (hid,))
    open_shifts = sum(1 for s in shifts if s["status"] in ("Open", "Critical", "At risk"))
    total_slots = sum(s["gap"] + s["filled"] for s in shifts) or 1
    fill_rate = round(sum(s["filled"] for s in shifts) / total_slots * 100)
    critical_gaps = sum(s["gap"] for s in shifts if s["status"] == "Critical")

    # REAL derived metrics — no fabricated constants. If a hospital has no
    # compliance/timesheet rows yet, the metric honestly reports 0.
    comp_rows = db.query("SELECT status FROM compliance WHERE hospital_id=?", (hid,))
    compliance = (round(sum(1 for r in comp_rows if r["status"].lower() != "expired")
                        / len(comp_rows) * 100) if comp_rows else 0)
    ts_rows = db.query("SELECT status FROM timesheets WHERE hospital_id=?", (hid,))
    ts_accuracy = (round(sum(1 for r in ts_rows if r["status"] == "Approved")
                         / len(ts_rows) * 100) if ts_rows else 0)
    return {"data": {
        "coverage": coverage, "open_shifts": open_shifts, "fill_rate": fill_rate,
        "required": required, "confirmed": confirmed, "critical_gaps": critical_gaps,
        "compliance": compliance, "timesheet_accuracy": ts_accuracy,
        "hospital": user["hospital_name"],
        "rows": [
            ["Fill rate", fill_rate], ["Coverage", coverage],
            ["Compliance", compliance], ["Timesheet accuracy", ts_accuracy],
        ],
    }}


# ---------- operational data (all hospital-scoped) ----------

@app.get("/api/shifts")
def list_shifts(user: dict = Depends(auth())):
    rows = db.query(
        "SELECT ref AS id, role, ward, when_text AS date, gap, filled, status, rate, "
        "starts_at AS startsAt, ends_at AS endsAt "
        "FROM shifts WHERE hospital_id=? ORDER BY id", (user["hospital_id"],))
    return {"data": [dict(r) for r in rows]}


def _next_ref(c, hid: str, prefix: str, first: int) -> str:
    """Allocate the next document reference per hospital (MAX-based, so a
    deletion can never cause reuse; UNIQUE(hospital_id, ref) backstops it).
    `prefix` INCLUDES the dash, e.g. "MS-" → SUBSTR(ref, 4) yields "2048"."""
    row = c.execute(
        "SELECT MAX(CAST(SUBSTR(ref, ?) AS INTEGER)) AS m FROM shifts "
        "WHERE hospital_id=? AND ref LIKE ?", (len(prefix) + 1, hid, f"{prefix}%")).fetchone()
    return f"{prefix}{max(first, (row['m'] or 0) + 1)}"


@app.post("/api/shifts", status_code=201)
def create_shift(body: ShiftIn, user: dict = Depends(auth())):
    require_role(user, WRITE_ROLES, "post shifts")
    hid = user["hospital_id"]
    when_text, starts_at, ends_at = body.when_text, body.startsAt, body.endsAt
    if starts_at:
        # derive the human-readable label from the real timestamp (audit N5)
        start = datetime.fromisoformat(starts_at.replace("Z", "+00:00"))
        label = start.strftime("%a %d %b, %H:%M")
        if ends_at:
            end = datetime.fromisoformat(ends_at.replace("Z", "+00:00"))
            label += f"–{end.strftime('%H:%M')}"
            if end < start:
                raise HTTPException(422, "endsAt must be after startsAt")
        when_text = label
    try:
        with db.transaction() as c:
            ref = _next_ref(c, hid, "MS-", 2048)
            c.execute(
                "INSERT INTO shifts (hospital_id,ref,role,ward,when_text,starts_at,ends_at,gap,filled,status,rate) "
                "VALUES (?,?,?,?,?,?,?,?,0,'Open',?)",
                (hid, ref, body.role, body.ward, when_text, starts_at, ends_at, 1, body.rate))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Shift reference collision — retry.")
    return {"data": {"id": ref}}


@app.get("/api/wards")
def wards(user: dict = Depends(auth())):
    rows = db.query("SELECT name, filled, required FROM wards WHERE hospital_id=? ORDER BY id",
                    (user["hospital_id"],))
    return {"data": [dict(r) for r in rows]}


@app.get("/api/candidates")
def candidates(user: dict = Depends(auth())):
    rows = db.query("SELECT name, role, score, confidence, distance, rating, factors "
                    "FROM candidates WHERE hospital_id=? ORDER BY score DESC", (user["hospital_id"],))
    out = []
    for r in rows:
        d = dict(r); d["factors"] = d["factors"].split("|"); out.append(d)
    return {"data": out}


@app.get("/api/timesheets")
def timesheets(user: dict = Depends(auth())):
    rows = db.query("SELECT ref AS id, who, shift, hours, status FROM timesheets "
                    "WHERE hospital_id=? ORDER BY id", (user["hospital_id"],))
    return {"data": [dict(r) for r in rows]}


@app.post("/api/timesheets/{ref}/status", status_code=200)
def set_timesheet_status(ref: str, body: TimesheetStatusIn, user: dict = Depends(auth())):
    require_role(user, WRITE_ROLES, "approve or dispute timesheets")
    cur = db.query("SELECT id FROM timesheets WHERE hospital_id=? AND ref=?",
                   (user["hospital_id"], ref))
    if not cur:
        raise HTTPException(404, "Timesheet not found in your hospital.")
    db.execute("UPDATE timesheets SET status=? WHERE hospital_id=? AND ref=?",
               (body.status, user["hospital_id"], ref))
    return {"data": {"id": ref, "status": body.status}}


@app.get("/api/invoices")
def invoices(user: dict = Depends(auth())):
    rows = db.query("SELECT ref AS id, client, amount_minor AS amountMinor, currency, due, status "
                    "FROM invoices WHERE hospital_id=? ORDER BY id DESC", (user["hospital_id"],))
    return {"data": [dict(r) for r in rows]}


@app.post("/api/invoices", status_code=201)
def create_invoice(body: InvoiceIn, user: dict = Depends(auth())):
    require_role(user, FINANCE_ROLES, "create invoices")
    hid = user["hospital_id"]
    currency = user.get("currency", "EUR")   # hospital display currency — enforced
    try:
        with db.transaction() as c:
            row = c.execute(
                "SELECT MAX(CAST(SUBSTR(ref, 5) AS INTEGER)) AS m FROM invoices "
                "WHERE hospital_id=? AND ref LIKE 'INV-%'", (hid,)).fetchone()
            ref = f"INV-{max(1048, (row['m'] or 0) + 1)}"
            amount_display = f"{SYMBOLS.get(currency, '€')}{body.amountMinor / 100:,.2f}"
            c.execute("INSERT INTO invoices (hospital_id,ref,client,amount,amount_minor,currency,due,status) "
                      "VALUES (?,?,?,?,?,?,?,'Open')",
                      (hid, ref, body.client, amount_display, body.amountMinor, currency, body.due))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Invoice reference collision — retry.")
    return {"data": {"id": ref, "amountMinor": body.amountMinor, "currency": currency}}


@app.get("/api/payments")
def payments(user: dict = Depends(auth())):
    rows = db.query("SELECT ref AS id, to_who, for_what, amount_minor, currency, status "
                    "FROM payments WHERE hospital_id=? ORDER BY id DESC", (user["hospital_id"],))
    return {"data": [{"id": r["id"], "to": r["to_who"], "for": r["for_what"],
                      "amountMinor": r["amount_minor"], "currency": r["currency"],
                      "status": r["status"]} for r in rows]}


@app.post("/api/payments/batch")
def run_payment_batch(user: dict = Depends(auth())):
    """SIMULATION ONLY (audit N3): marks every Queued payment for this
    hospital as 'Simulated'. NO funds move — a real payout requires an
    integrated payment provider with idempotency keys, authorization,
    settlement results and reconciliation. The UI states this explicitly."""
    require_role(user, FINANCE_ROLES, "run payment batches")
    n = db.query("SELECT COUNT(*) c FROM payments WHERE hospital_id=? AND status='Queued'",
                 (user["hospital_id"],))[0]["c"]
    if n:
        db.execute("UPDATE payments SET status='Simulated' WHERE hospital_id=? AND status='Queued'",
                   (user["hospital_id"],))
    return {"data": {"simulated": n,
                     "note": "Simulation only — no money was moved. Real payouts require an integrated payment provider."}}


@app.get("/api/professionals")
def professionals(user: dict = Depends(auth())):
    rows = db.query("SELECT name, role, specialty, rating, status FROM professionals "
                    "WHERE hospital_id=? ORDER BY id", (user["hospital_id"],))
    return {"data": [dict(r) for r in rows]}


@app.post("/api/professionals", status_code=201)
def invite_professional(body: ProfessionalIn, user: dict = Depends(auth())):
    require_role(user, WRITE_ROLES, "invite professionals")
    db.execute("INSERT INTO professionals (hospital_id,name,role,specialty,rating,status) "
               "VALUES (?,?,?,?,'—','Invited')",
               (user["hospital_id"], body.name, body.role, body.specialty))
    return {"data": {"name": body.name, "status": "Invited"}}


@app.get("/api/compliance")
def compliance(user: dict = Depends(auth())):
    rows = db.query("SELECT who, item, expires, status FROM compliance "
                    "WHERE hospital_id=? ORDER BY id", (user["hospital_id"],))
    return {"data": [dict(r) for r in rows]}


@app.get("/api/integrations")
def integrations(user: dict = Depends(auth())):
    rows = db.query("SELECT name, desc, status FROM integrations WHERE hospital_id=? ORDER BY id",
                    (user["hospital_id"],))
    return {"data": [dict(r) for r in rows]}


@app.post("/api/integrations/{name}/toggle")
def toggle_integration(name: str, user: dict = Depends(auth())):
    require_role(user, WRITE_ROLES, "manage integrations")
    rows = db.query("SELECT status FROM integrations WHERE hospital_id=? AND name=?",
                    (user["hospital_id"], name))
    if not rows:
        raise HTTPException(404, "Integration not found in your hospital.")
    new_status = "Available" if rows[0]["status"] == "Connected" else "Connected"
    db.execute("UPDATE integrations SET status=? WHERE hospital_id=? AND name=?",
               (new_status, user["hospital_id"], name))
    return {"data": {"name": name, "status": new_status}}


@app.get("/api/schedule")
def schedule(user: dict = Depends(auth())):
    """Buckets shifts by the day actually written in when_text
    (Today / Tomorrow / Mon..Sun). Shifts whose day cannot be determined are
    counted as 'unscheduled' instead of being faked into the current week."""
    from datetime import datetime, timedelta
    day_names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    today = datetime.now(timezone.utc).weekday()
    shifts = db.query("SELECT role, ward, when_text FROM shifts WHERE hospital_id=? ORDER BY id",
                      (user["hospital_id"],))
    day_map = {i: [] for i in range(7)}
    unscheduled = 0
    for s in shifts:
        txt = s["when_text"].lower()
        idx = None
        if "today" in txt:
            idx = today
        elif "tomorrow" in txt:
            idx = (today + 1) % 7
        else:
            for i, d in enumerate(day_names):
                if d in txt:
                    idx = i
                    break
        if idx is None:
            unscheduled += 1
            continue
        day_map[idx].append(f"{s['role'].split()[0]} · {s['ward'].split(' ·')[0]}")
    return {"data": {"days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
                     "events": [day_map[i] for i in range(7)],
                     "unscheduled": unscheduled}}


@app.get("/api/health")
def health():
    """Readiness probe — verifies the DATABASE, not just the process.
    Renders a deployment unhealthy (503) when the DB is unreachable."""
    try:
        db.query("SELECT 1")
        db_status = "ok"
    except Exception:
        _log("error", "health_db_unreachable", traceback=traceback.format_exc())
        raise HTTPException(503, "Database unavailable")
    return {"data": {"ok": True, "service": "medioracle-api", "db": db_status,
                     "version": API_VERSION,
                     "email": {
                         # deployment-readiness signal (audit N7): when this is
                         # `unconfigured`, password reset / verification are NOT
                         # self-service — admin recovery via scripts/admin_reset.py
                         "configured": bool(os.environ.get("SMTP_HOST")),
                         "mode": ("smtp" if os.environ.get("SMTP_HOST")
                                  else "dev-fallback" if os.environ.get("EMAIL_DEV_FALLBACK") == "true"
                                  else "unconfigured")},
                     "uptime_s": int(time.time() - _STARTED_AT)}}


# ---------- static frontend (production) ----------
# If frontend/dist exists (run `npm run build`), serve it from this same
# origin: one port serves the API and the app — no separate dev server needed.
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

_DIST = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist"))

if os.path.isdir(_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(_DIST, "assets")), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api"):
            raise HTTPException(404, "Not found")
        candidate = os.path.join(_DIST, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(_DIST, "index.html"))
