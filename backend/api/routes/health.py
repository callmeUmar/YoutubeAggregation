"""Liveness endpoint that also reports today's YouTube quota usage."""

from fastapi import APIRouter

from backend.api.deps import SessionDep
from backend.api.schemas import HealthResponse
from backend.db.quota import units_used_today

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(session: SessionDep) -> HealthResponse:
    """`{ ok: true, quotaUsedToday }`. Touches the DB, so it fails if the DB is down."""
    return HealthResponse(ok=True, quota_used_today=units_used_today(session))
