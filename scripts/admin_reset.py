#!/usr/bin/env python3
"""Break-glass account recovery — run ON the server where the database lives.

Use when email delivery is unavailable or a user is locked out. Two modes:

  # 1) Print a one-time, 60-minute password-reset URL for the user
  python3 scripts/admin_reset.py user@hospital.demo

  # 2) Set a new password directly (policy-checked), revoking all sessions
  python3 scripts/admin_reset.py user@hospital.demo --password 'NewPass123' [--revoke]

  # 3) Re-issue an email-verification link (24h)
  python3 scripts/admin_reset.py user@hospital.demo --verify

Options:
  --db PATH      database file (default: $MEDIORACLE_DB or backend/medioracle.db)
  --url BASE     public app URL for the reset/verify link (default: $PUBLIC_APP_URL
                 or http://localhost:5175)

The script never prints or stores a password; it only writes hashes.
"""
import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"


def main() -> int:
    ap = argparse.ArgumentParser(description="MediOracle admin account recovery")
    ap.add_argument("email")
    ap.add_argument("--password")
    ap.add_argument("--revoke", action="store_true", help="also revoke all sessions")
    ap.add_argument("--verify", action="store_true", help="print a fresh verification link instead")
    ap.add_argument("--db", default=os.environ.get("MEDIORACLE_DB")
                    or str(BACKEND_DIR / "medioracle.db"))
    ap.add_argument("--url", default=os.environ.get("PUBLIC_APP_URL", "http://localhost:5175"))
    args = ap.parse_args()

    os.environ["MEDIORACLE_DB"] = args.db
    os.environ.setdefault("SEED_DEMO_DATA", "false")
    sys.path.insert(0, str(BACKEND_DIR))

    from app import db
    from app.main import _create_email_token, _hash_token, _utcnow_str, hash_password
    db.init_db()

    rows = db.query("SELECT id, name, email FROM users WHERE email = ?", (args.email.lower().strip(),))
    if not rows:
        print(f"ERROR: no user with email {args.email!r} in {args.db}")
        return 1
    user = dict(rows[0])

    if args.password:
        # policy-check WITHOUT importing the pydantic model (same rules as signup)
        pw = args.password
        if len(pw) < 8 or not any(c.isdigit() for c in pw) or not any(c.isalpha() for c in pw):
            print("ERROR: password must be ≥8 characters with at least one letter and one digit")
            return 1
        salt = os.urandom(16).hex()
        with db.transaction() as c:
            c.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?",
                      (hash_password(pw, salt), salt, user["id"]))
            if args.revoke:
                c.execute("DELETE FROM sessions WHERE user_id=?", (user["id"],))
        print(f"OK: password updated for {user['email']}" +
              (" — all sessions revoked." if args.revoke else
               " (existing sessions were NOT revoked; add --revoke to force re-login)"))
        return 0

    with db.transaction() as c:
        if args.verify:
            raw = _create_email_token(c, user["id"], "verify", 1440)  # 24h
            print(f"Verification link for {user['email']} (valid 24h):\n  {args.url}/verify?token={raw}")
        else:
            raw = _create_email_token(c, user["id"], "reset", 60)     # 60 min
            print(f"One-time password-reset link for {user['email']} (valid 60 minutes):\n"
                  f"  {args.url}/reset?token={raw}\n"
                  f"NOTE: give this link to the user over a secure channel.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
