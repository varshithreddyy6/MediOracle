"""Test setup: isolated temp DB + fresh app per session.

MEDIORACLE_DB is set BEFORE app modules are imported, so db.py binds to the
temp file. The backend directory is put on sys.path so `app.main` imports.
"""
import os
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="medioracle-test-")
os.environ["MEDIORACLE_DB"] = os.path.join(_TMP, "test.db")
os.environ["SEED_DEMO_DATA"] = "true"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import db  # noqa: E402
from app.main import app, RATE  # noqa: E402

db.init_db()

# raise_server_exceptions=False → unhandled server errors surface as real
# HTTP 500 responses, like in production.
client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _fresh_rate_limiter():
    """Each test starts with empty rate-limit buckets (they are in-memory
    and shared across requests in a process)."""
    RATE.clear()
    yield
    RATE.clear()
