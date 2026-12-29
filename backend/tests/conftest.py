import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app


@pytest.fixture(autouse=True)
def _rate_limits_off():
    """Rate limiting is tested explicitly in test_hardening.py; everywhere else it would only add flakiness."""
    from app.core import ratelimit
    from app.core.config import get_settings
    s = get_settings()
    old = s.rate_limit_enabled
    s.rate_limit_enabled = False
    ratelimit.get_backend().reset()
    yield
    s.rate_limit_enabled = old


@pytest.fixture(autouse=True)
def _fixed_free_trial():
    """Billing tests are written against a 60s trial; the production default is set in config/.env."""
    from app.core.config import get_settings
    s = get_settings()
    old, old_reclaim = s.free_trial_seconds, s.device_allow_reclaim
    s.free_trial_seconds = 60
    s.device_allow_reclaim = False  # tests assert the strict default; the reclaim test turns it on explicitly
    yield
    s.free_trial_seconds, s.device_allow_reclaim = old, old_reclaim


@pytest.fixture
def client(monkeypatch):
    """App wired to a throwaway in-memory SQLite DB; OTP codes captured in client.otps."""
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override():
        with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override
    otps: list[tuple] = []
    monkeypatch.setattr("app.services.auth.service.send_otp",
                        lambda ch, dest, code, purpose: otps.append((dest, purpose, code)))
    c = TestClient(app)
    c.otps = otps
    c.Session = Session
    yield c
    app.dependency_overrides.clear()


USER = {"full_name": "Asha Rao", "email": "asha@example.com", "phone": "+919876543210", "password": "s3cretpass!",
        "accepted_terms": True, "accepted_ai_disclosure": True}
PROFILE = {"name": "Asha", "date_of_birth": "1990-05-15", "time_of_birth": "10:30:00",
           "place_name": "Pune, India", "latitude": 18.5204, "longitude": 73.8567, "timezone": "Asia/Kolkata"}


@pytest.fixture
def auth(client):
    r = client.post("/api/v1/auth/register", json=USER)
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def admin(client):
    from sqlalchemy import select
    from app.models import User
    r = client.post("/api/v1/auth/register", json={"full_name": "Admin", "email": "admin@example.com",
                                                    "password": "adminpass123", "accepted_terms": True,
                                                    "accepted_ai_disclosure": True})
    with client.Session() as s:
        u = s.scalar(select(User).where(User.email == "admin@example.com"))
        u.role = "admin"
        s.commit()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
