"""The unified signals read endpoint: signed-in only, read-only."""
from fastapi.testclient import TestClient


def test_recent_needs_a_session_and_is_read_only():
    from app.main import app

    assert TestClient(app).get("/api/signals/recent").status_code in (401, 403)
    assert not [r for r in app.routes if getattr(r, "path", "").startswith("/api/signals")
                and (getattr(r, "methods", set()) - {"GET", "HEAD"})]
