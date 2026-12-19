from typing import List

from fastapi import APIRouter, Depends, Query

from app.api.v1.common.auth.dependencies.current_user import get_current_user
from app.models import User
from app.schemas.duel.duel import DuelDetail, DuelHistoryItem, DuelOverview, DuelSubject
from app.services.duel.service import DuelService, get_duel_service

duel_router = APIRouter(prefix="/duels", tags=["Bellashuv"])


@duel_router.get("/overview/", response_model=DuelOverview)
async def duel_overview(
    current_user: User = Depends(get_current_user),
    service: DuelService = Depends(get_duel_service),
):
    """The home card: people waiting now, the student's games and wins."""
    return await service.overview(current_user)


@duel_router.get("/subjects/", response_model=List[DuelSubject])
async def duel_subjects(
    current_user: User = Depends(get_current_user),
    service: DuelService = Depends(get_duel_service),
):
    """Subjects to pick from, with the student's record and who waits in each."""
    return await service.subjects(current_user)


@duel_router.get("/history/", response_model=List[DuelHistoryItem])
async def duel_history(
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    service: DuelService = Depends(get_duel_service),
):
    return await service.history(current_user, limit)


@duel_router.get("/{duel_id}/", response_model=DuelDetail)
async def duel_detail(
    duel_id: int,
    current_user: User = Depends(get_current_user),
    service: DuelService = Depends(get_duel_service),
):
    """A finished duel: both scores, and the student's own answers with the keys."""
    return await service.detail(current_user, duel_id)
