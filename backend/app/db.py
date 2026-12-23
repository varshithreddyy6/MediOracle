"""SQLite layer for MediOracle - hospitals, users, sessions, and
per-hospital operational data (shifts, candidates, billing...).

Multi-tenant by design: every operational row carries hospital_id and all
API queries filter on it. Unique indexes below back the concurrency-safe
signup and shift-reference allocation (see app/main.py).
"""
import os
import sqlite3
import threading
from contextlib import contextmanager

# Prefer MEDIORACLE_DB while retaining compatibility with existing deployments.
DB_PATH = (
    os.environ.get("MEDIORACLE_DB")
    or os.environ.get("MEDIORACLE_DB_PATH")
    or os.path.join(os.path.dirname(__file__), "..", "medioracle.db")
)
_local = threading.local()
SCHEMA = """
CREATE TABLE IF NOT EXISTS hospitals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  currency TEXT NOT NULL DEFAULT 'EUR',
  sample_data INTEGER NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL REFERENCES hospitals(id),
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  salt TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'Facility Manager',
  email_verified INTEGER NOT NULL DEFAULT 0,
  created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS email_tokens (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  purpose TEXT NOT NULL,               -- 'reset' | 'verify'
  expires_at TEXT NOT NULL,
  created_at TEXT DEFAULT (datetime('now'))
);
-- Ledger of exactly which rows were inserted as SAMPLE data (audit fix:
-- "clear sample data" may only delete rows listed here â€” never real records
-- created by the hospital afterwards).
CREATE TABLE IF NOT EXISTS sample_rows (
  table_name TEXT NOT NULL,
  row_id INTEGER NOT NULL,
  hospital_id INTEGER NOT NULL,
  created_at TEXT DEFAULT (datetime('now')),
  PRIMARY KEY (table_name, row_id)
);
CREATE TABLE IF NOT EXISTS wards (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL,
  name TEXT NOT NULL, filled INTEGER NOT NULL, required INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shifts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL,
  ref TEXT NOT NULL,
  role TEXT NOT NULL, ward TEXT NOT NULL, when_text TEXT NOT NULL,
  gap INTEGER NOT NULL DEFAULT 0, filled INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'Open', rate TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS candidates (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL,
  name TEXT NOT NULL, role TEXT NOT NULL, score INTEGER NOT NULL,
  confidence INTEGER NOT NULL, distance TEXT NOT NULL, rating TEXT NOT NULL,
  factors TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS timesheets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL,
  ref TEXT NOT NULL, who TEXT NOT NULL, shift TEXT NOT NULL,
  hours TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS invoices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL,
  ref TEXT NOT NULL, client TEXT NOT NULL, amount TEXT NOT NULL DEFAULT '',
  amount_minor INTEGER, currency TEXT,
  due TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL,
  ref TEXT NOT NULL, to_who TEXT NOT NULL, for_what TEXT NOT NULL,
  amount TEXT NOT NULL DEFAULT '',
  amount_minor INTEGER, currency TEXT,
  status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS professionals (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL,
  name TEXT NOT NULL, role TEXT NOT NULL, specialty TEXT NOT NULL,
  rating TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS compliance (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL,
  who TEXT NOT NULL, item TEXT NOT NULL, expires TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS integrations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hospital_id INTEGER NOT NULL,
  name TEXT NOT NULL, desc TEXT NOT NULL, status TEXT NOT NULL
);
"""

# Concurrency-safe guarantees (also applied to pre-existing databases â€”
# CREATE ... IF NOT EXISTS makes init idempotent/migration-friendly).
UNIQUE_INDEXES = """
CREATE UNIQUE INDEX IF NOT EXISTS ux_users_email       ON users(email);
CREATE UNIQUE INDEX IF NOT EXISTS ux_hospitals_name    ON hospitals(name);
CREATE UNIQUE INDEX IF NOT EXISTS ux_shifts_hosp_ref   ON shifts(hospital_id, ref);
CREATE INDEX IF NOT EXISTS ix_sessions_user            ON sessions(user_id);
"""


def conn() -> sqlite3.Connection:
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        _local.c = c
    return c


def _dedupe_shift_refs(c: sqlite3.Connection) -> None:
    """Migration: repair (hospital_id, ref) duplicates created by the old
    COUNT(*)-based allocation before the unique index is built. The first
    row keeps its ref; later duplicates get fresh MS- numbers."""
    dupes = c.execute(
        "SELECT hospital_id, ref FROM shifts GROUP BY hospital_id, ref "
        "HAVING COUNT(*) > 1").fetchall()
    for row in dupes:
        ids = c.execute(
            "SELECT id FROM shifts WHERE hospital_id=? AND ref=? ORDER BY id",
            (row["hospital_id"], row["ref"])).fetchall()
        m = c.execute(
            "SELECT MAX(CAST(SUBSTR(ref, 4) AS INTEGER)) FROM shifts "
            "WHERE hospital_id=? AND ref LIKE 'MS-%'", (row["hospital_id"],)).fetchone()[0]
        m = max(m or 2048, 2048)
        for dup in ids[1:]:
            m += 1
            c.execute("UPDATE shifts SET ref=? WHERE id=?", (f"MS-{m}", dup["id"]))


def _migrate(c: sqlite3.Connection) -> None:
    """In-place migrations for databases created by older versions.
    M5: money moves to integer MINOR UNITS + ISO-4217 currency (strings like
    "â‚¬12,480.00" are parsed once and kept as 1248000/EUR). M2: hospitals get
    a sample_data flag (pre-migration hospitals were all seeded â†’ flagged 1)."""
    added = []

    def add_col(table: str, coldef: str) -> None:
        try:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {coldef}")
            added.append(f"{table}.{coldef.split()[0]}")
        except sqlite3.OperationalError:
            pass  # column already exists

    add_col("hospitals", "currency TEXT NOT NULL DEFAULT 'EUR'")
    add_col("hospitals", "sample_data INTEGER NOT NULL DEFAULT 0")
    add_col("shifts", "starts_at TEXT")   # ISO-8601 (audit N5) â€” new rows only
    add_col("shifts", "ends_at TEXT")
    add_col("invoices", "amount_minor INTEGER")
    add_col("invoices", "currency TEXT")
    add_col("payments", "amount_minor INTEGER")
    add_col("payments", "currency TEXT")
    add_col("users", "email_verified INTEGER NOT NULL DEFAULT 0")

    if "hospitals.sample_data" in added:
        # one-time: every hospital created before this migration had sample data
        c.execute("UPDATE hospitals SET sample_data = 1")
    if "users.email_verified" in added:
        # one-time: pre-existing accounts are grandfathered as verified
        # (they were created before verification existed)
        c.execute("UPDATE users SET email_verified = 1")

    syms = {"â‚¬": "EUR", "â‚¹": "INR", "$": "USD", "Â£": "GBP"}
    for table in ("invoices", "payments"):
        rows = c.execute(
            f"SELECT id, amount FROM {table} WHERE amount_minor IS NULL").fetchall()
        for r in rows:
            s = r["amount"] or ""
            cur = next((v for k, v in syms.items() if k in s), "EUR")
            num = "".join(ch for ch in s if ch.isdigit() or ch == ".")
            try:
                minor = int(round(float(num or 0) * 100))
            except ValueError:
                minor = 0
            c.execute(f"UPDATE {table} SET amount_minor=?, currency=? WHERE id=?",
                      (minor, cur, r["id"]))

    _backfill_sample_ledger(c)


# Rows the ORIGINAL seed data created (pre-ledger). Used ONLY to backfill the
# sample ledger for legacy databases, so "clear sample data" can remove old
# fixtures while provably leaving user-created records alone. User-created
# rows (e.g. shift refs MS-2054+) never match these identities.
_LEGACY_FIXTURES = {
    "wards": "name IN ('Emergency','Intensive care','Maternity','General medicine')",
    "shifts": "ref IN ('MS-2048','MS-2049','MS-2051','MS-2053')",
    "candidates": "name IN ('Olivia Murphy','Ava Oâ€™Connor','Sarah Byrne') OR name LIKE 'Sample %'",
    "timesheets": "ref IN ('TS-136','TS-137','TS-138','TS-139')",
    "invoices": "ref IN ('INV-1045','INV-1046','INV-1047')",
    "payments": "ref IN ('PAY-879','PAY-880','PAY-881')",
    "professionals": "name IN ('Olivia Murphy','Ava Oâ€™Connor','Sarah Byrne','Noah Fischer','Priya Nair') OR name LIKE 'Sample %'",
    "compliance": "who IN ('Olivia Murphy','Ava Oâ€™Connor','Noah Fischer','Priya Nair','Sarah Byrne') OR who LIKE 'Sample %'",
    "integrations": "name IN ('HR system','Payroll','Credential registry','Billing / ERP')",
}


def _backfill_sample_ledger(c: sqlite3.Connection) -> None:
    """For legacy hospitals flagged sample_data=1 but absent from the ledger,
    register exactly the known fixture rows. Everything else in those
    hospitals stays untracked â€” and untracked rows are NEVER deleted by the
    clear endpoint."""
    c.execute("""CREATE TABLE IF NOT EXISTS sample_rows (
      table_name TEXT NOT NULL,
      row_id INTEGER NOT NULL,
      hospital_id INTEGER NOT NULL,
      created_at TEXT DEFAULT (datetime('now')),
      PRIMARY KEY (table_name, row_id))""")
    legacy = c.execute(
        "SELECT id FROM hospitals WHERE sample_data = 1 AND id NOT IN "
        "(SELECT DISTINCT hospital_id FROM sample_rows)").fetchall()
    for h in legacy:
        hid = h["id"]
        for table, cond in _LEGACY_FIXTURES.items():
            try:
                ids = c.execute(f"SELECT id FROM {table} WHERE hospital_id=? AND ({cond})",
                                (hid,)).fetchall()
            except sqlite3.OperationalError:
                continue  # legacy DB missing this table entirely â€” nothing to track
            for r in ids:
                c.execute("INSERT OR IGNORE INTO sample_rows (table_name,row_id,hospital_id) "
                          "VALUES (?,?,?)", (table, r["id"], hid))


def init_db():
    c = conn()
    c.executescript(SCHEMA)
    _dedupe_shift_refs(c)
    c.executescript(UNIQUE_INDEXES)
    _migrate(c)
    c.commit()


def query(sql: str, args: tuple = ()) -> list:
    return conn().execute(sql, args).fetchall()


def execute(sql: str, args: tuple = ()) -> int:
    """Single-statement atomic write (commits immediately)."""
    cur = conn().execute(sql, args)
    conn().commit()
    return cur.lastrowid


@contextmanager
def transaction():
    """Multi-statement atomic write: all-or-nothing.

    signup() uses this so hospital + user + seed rows + session either all
    commit or nothing does â€” a failed signup can no longer leave partial
    accounts behind.
    """
    c = conn()
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise

