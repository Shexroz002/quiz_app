from fastapi import APIRouter


from app.api.v1.student.quiz.endpoints.catalog import catalog_router
from app.api.v1.student.quiz.endpoints.quiz import quiz_router
from app.api.v1.student.quiz.endpoints.mistakes import mistake_router
from app.api.v1.student.quiz.endpoints.quiz_sesstion import quiz_session_router

base_quiz_router = APIRouter(prefix="")
base_quiz_router.include_router(quiz_router)
base_quiz_router.include_router(catalog_router)
base_quiz_router.include_router(quiz_session_router)
base_quiz_router.include_router(mistake_router)
