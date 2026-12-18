import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.database import engine
from app.main import app


def _db_available() -> bool:
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _db_available(), reason="database not reachable")
def test_health_db():
    r = TestClient(app).get("/api/v1/health/db")
    assert r.status_code == 200
    assert r.json()["database"] == "up"
