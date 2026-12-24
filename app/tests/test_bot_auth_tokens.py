"""Mini App kirishi: access va refresh juftligi.

`init_data` ni qayta ishlatib bo'lmaydi -- u Telegram sahifani ochganda
beriladi va qisqa muddatli. Shuning uchun Mini App kirish paytida refresh
tokenni ham olishi kerak, aks holda access token tugashi bilan test
yarmida uzilib qolardi.
"""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, Response

from app.bot.handlers import webapp as webapp_handlers
from app.core.security.jwt import decode_token
from app.models.account.user import UserType


def student(user_id: int = 42) -> SimpleNamespace:
    return SimpleNamespace(id=user_id, is_active=True, role=UserType.student)


async def authenticate(user) -> dict:
    with patch.object(
        webapp_handlers, "validate_init_data", return_value=user.id
    ), patch.object(
        webapp_handlers,
        "get_user_by_telegram_id",
        new_callable=AsyncMock,
        return_value=user,
    ):
        return await webapp_handlers.authenticate_webapp(
            webapp_handlers.TelegramAuthRequest(init_data="init-data"), Response()
        )


class MiniAppAuthTests(IsolatedAsyncioTestCase):

    async def test_both_tokens_come_back(self):
        result = await authenticate(student())

        self.assertIn("access_token", result)
        self.assertIn("refresh_token", result)
        self.assertEqual(result["token_type"], "bearer")
        self.assertEqual(result["user_id"], 42)

    async def test_the_refresh_token_is_the_right_kind_and_owner(self):
        """`/auth/refresh/` turni tekshiradi, shuning uchun access token u yerda ishlamaydi."""
        result = await authenticate(student())

        payload = decode_token(result["refresh_token"])

        self.assertEqual(payload["type"], "refresh")
        self.assertEqual(payload["sub"], "42")

    async def test_the_access_token_is_still_an_access_token(self):
        result = await authenticate(student())

        self.assertEqual(decode_token(result["access_token"])["type"], "access")

    async def test_the_two_tokens_are_not_the_same(self):
        """Turi va muddati har xil -- bir xil chiqsa, biri noto'g'ri yasalgan."""
        result = await authenticate(student())

        self.assertNotEqual(result["access_token"], result["refresh_token"])

    async def test_a_teacher_is_refused(self):
        """Mini App o'quvchi uchun: rol tekshiruvi juftlik berishdan oldin bo'lishi kerak."""
        teacher = SimpleNamespace(id=9, is_active=True, role=UserType.teacher)

        with self.assertRaises(HTTPException) as caught:
            await authenticate(teacher)

        self.assertEqual(caught.exception.status_code, 403)
