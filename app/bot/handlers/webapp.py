from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.common.auth.dependencies.current_user import get_current_user
from app.bot.services.analysis_view import build_attempt_analysis
from app.bot.services.quiz_room import queue_room_maintenance
from app.bot.services.single_player_result import request_single_player_result_delivery
from app.bot.services.webapp_auth import validate_init_data
from app.bot.utils.registration import get_user_by_telegram_id
from app.core.config import settings
from app.core.database.base import get_db
from app.core.security.jwt import create_access_token, create_refresh_token
from app.models import User
from app.models.account.user import UserType
from app.schemas.quiz.question import QuestionDetail
from app.schemas.quiz.quiz_attempt import FinishQuizResponse, SubmitAnswerRequest, SubmitAnswerResponse
from app.schemas.quiz.quiz_session import StartSessionSinglePlayerResponse
from app.services.quiz.multiplayer import MultiplayerQuizService
from app.services.quiz.question_service import QuestionService
from app.services.quiz.quiz_service import QuizService

router = APIRouter(prefix="/api/v1/bot", tags=["Telegram Mini App"])


class TelegramAuthRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16384)


class TelegramAuthResponse(BaseModel):
    """Mini App'ga beriladigan juftlik.

    `refresh_token` ham beriladi, chunki `init_data` qayta ishlatilmaydi:
    u Telegram ochgan sahifa bilan birga keladi va qisqa muddatli. Usiz
    access token tugashi bilan Mini App'ni yopib, botdan qayta ochish
    kerak bo'lardi -- test ishlanayotgan paytda esa bu natijani yo'qotadi.
    Yangilash uchun umumiy `POST /api/v1/auth/refresh/` ishlatiladi.
    """

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user_id: int


class SinglePlayerResultHandoffResponse(BaseModel):
    accepted: bool
    already_delivered: bool


class QuizReviewResponse(BaseModel):
    quiz_id: int
    title: str
    subject: str | None = None
    questions: list[QuestionDetail]


@router.post("/auth/", response_model=TelegramAuthResponse)
async def authenticate_webapp(payload: TelegramAuthRequest, response: Response):
    try:
        telegram_id = validate_init_data(payload.init_data, settings.TELEGRAM_BOT_TOKEN)
    except (ValueError, TypeError, OverflowError):
        raise HTTPException(401, "Telegram sessiyasi yaroqsiz. Botdan testni qayta oching.")
    user = await get_user_by_telegram_id(telegram_id)
    if not user or not user.is_active or user.role not in (UserType.student, UserType.schoolboy):
        raise HTTPException(403, "Avval botda talaba sifatida ro'yxatdan o'ting.")
    response.headers["Cache-Control"] = "no-store"
    subject = str(user.id)
    return {
        "access_token": create_access_token(subject),
        "refresh_token": create_refresh_token(subject),
        "token_type": "bearer",
        "user_id": user.id,
    }


@router.post(
    "/single-player/{session_id}/result/",
    response_model=SinglePlayerResultHandoffResponse,
)
async def handoff_single_player_result(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    delivery = await request_single_player_result_delivery(db, session_id, current_user)
    return {
        "accepted": True,
        "already_delivered": delivery.delivered_at is not None,
    }


@router.get("/quizzes/{quiz_id}/review/", response_model=QuizReviewResponse)
async def quiz_review(
    quiz_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    quiz = await QuizService(db).detail(current_user.id, quiz_id)
    questions = await QuestionService(db).list_by_quiz(quiz_id, current_user.id)
    return {
        "quiz_id": quiz.id,
        "title": quiz.title,
        "subject": quiz.subject,
        "questions": questions,
    }


@router.get("/sessions/{session_id}/analysis/")
async def session_analysis(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await build_attempt_analysis(db, session_id, current_user.id)


@router.get("/rooms/{session_id}/state/")
async def room_state(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    state = await MultiplayerQuizService(db).player_state(session_id, current_user.id)
    if state["status"] == "finished":
        queue_room_maintenance(session_id)
    return state


@router.get("/rooms/{session_id}/questions/", response_model=StartSessionSinglePlayerResponse)
async def room_questions(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await MultiplayerQuizService(db).questions(session_id, current_user.id)


@router.post("/rooms/{session_id}/answer/", response_model=SubmitAnswerResponse)
async def room_answer(
    session_id: int,
    payload: SubmitAnswerRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await MultiplayerQuizService(db).answer(session_id, current_user, payload)
    except HTTPException as exc:
        if exc.status_code == 409:
            queue_room_maintenance(session_id)
        raise


@router.post("/rooms/{session_id}/finish/", response_model=FinishQuizResponse)
async def room_finish(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await MultiplayerQuizService(db).finish(session_id, current_user.id)
    queue_room_maintenance(session_id)
    return result
