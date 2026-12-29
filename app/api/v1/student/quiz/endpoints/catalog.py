"""Test bazasi: fan → to'plam → bob → test.

Ikki endpoint, chunki ilovada ikki ekran bor: fanlar ro'yxati va bitta
fanning ichi. Fan ichi butunligicha keladi -- bobni ochganda yana so'rov
yuborilmaydi.
"""

from typing import List

from fastapi import APIRouter, Depends

from app.api.v1.common.auth.dependencies.current_user import get_current_user
from app.models import User
from app.schemas.quiz.catalog import CatalogSubjectSchema, CatalogSubjectTreeSchema
from app.services.quiz.quiz_service import get_quiz_service

catalog_router = APIRouter(prefix="/catalog", tags=["Test bazasi"])


@catalog_router.get("/subjects", response_model=List[CatalogSubjectSchema])
async def catalog_subjects(
        current_user: User = Depends(get_current_user),
        service_layer=Depends(get_quiz_service),
):
    """Test bazasidagi fanlar -- har biri test va savol soni bilan."""
    return await service_layer.catalog_subjects(current_user.id)


@catalog_router.get("/subjects/{subject}", response_model=CatalogSubjectTreeSchema)
async def catalog_subject_tree(
        subject: str,
        current_user: User = Depends(get_current_user),
        service_layer=Depends(get_quiz_service),
):
    """Bitta fanning butun daraxti: to'plamlar, boblar va testlar."""
    return await service_layer.catalog_subject_tree(current_user.id, subject)
