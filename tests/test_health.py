from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from backend.db.quota import record_units


def test_health_returns_exact_shape_with_zero_quota(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"ok": True, "quotaUsedToday": 0}


def test_health_reports_units_recorded_today(client: TestClient, app_session: Session) -> None:
    record_units(app_session, 3)
    app_session.commit()

    assert client.get("/health").json()["quotaUsedToday"] == 3


def test_health_ignores_units_from_previous_quota_day(client: TestClient, app_session: Session) -> None:
    record_units(app_session, 500, now=datetime(2020, 1, 1, 12, tzinfo=timezone.utc))
    app_session.commit()

    assert client.get("/health").json()["quotaUsedToday"] == 0
