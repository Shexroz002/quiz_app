"""Hisobni o'chirish: qator qoladi, odam yo'qoladi.

Bu yerda ikki narsa tekshiriladi. Birinchisi -- o'chirish paytida nima
yoziladi: identifikatorlar bo'shatiladimi (aks holda o'sha telefon yoki
Telegram bilan qayta ro'yxatdan o'tib bo'lmaydi), profil tozalanadimi,
boshqa jadvallardagi nom nusxalari o'chadimi.

Ikkinchisi -- odam haqiqatan ham ko'rinmay qoladimi. Buning uchun
`User.visible()` SQL matniga aylantiriladi: shu bitta ifoda qidiruv,
do'stlar, tavsiyalar va chatni boshqaradi, shuning uchun u buzilsa hamma
joyda birdan buziladi.
"""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from sqlalchemy.dialects import postgresql

from app.api.v1.common.auth.dependencies.current_user import get_current_user
from app.core.security.jwt import create_access_token, create_refresh_token
from app.services.account.auth_service import AuthService
from app.models.account.user import User
from app.services.account.users import UserService


def sql(clause) -> str:
    return str(
        clause.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )


def live_user(user_id: int = 42) -> SimpleNamespace:
    """O'chirishdan oldingi to'ldirilgan hisob."""
    return SimpleNamespace(
        id=user_id,
        deleted_at=None,
        is_active=True,
        username="dilnoza",
        phone_number="+998901234567",
        email="dilnoza@example.com",
        telegram_id="123456789",
        password_hash="$2b$12$eskiparolhash",
        first_name="Dilnoza",
        last_name="Rahimova",
        profile_image="avatars/abc.png",
        bio="11-A sinf",
        school_name="45-maktab",
        date_of_birth="2008-01-01",
        gender="female",
    )


def service_with_mock_db() -> UserService:
    return UserService(db=AsyncMock(), file_storage=SimpleNamespace())


class VisibleConditionTests(TestCase):
    """`User.visible()` -- odamni ko'rsatadigan har bir so'rov shunga tayanadi."""

    def setUp(self):
        self.sql = sql(User.visible())

    def test_a_bellashuv_stand_in_is_hidden(self):
        self.assertIn("users.is_bot IS false", self.sql)

    def test_a_deleted_account_is_hidden(self):
        self.assertIn("users.deleted_at IS NULL", self.sql)

    def test_both_must_hold_at_once(self):
        """`or_` bo'lsa, o'chirilgan hisob bot bo'lmagani uchun ko'rinib qolardi."""
        self.assertIn("AND", self.sql)
        self.assertNotIn(" OR ", self.sql)


class DeleteAccountTests(IsolatedAsyncioTestCase):
    """O'chirish paytida `users` qatoriga nima yoziladi."""

    async def test_unique_identifiers_are_freed_for_a_fresh_start(self):
        """Eng muhimi: telefon va Telegram UNIQUE.

        Ularni qoldirsak, odam o'sha raqam bilan boshqa hech qachon
        ro'yxatdan o'ta olmaydi -- o'chirish o'rniga umrbod blok bo'lardi.
        """
        user, service = live_user(), service_with_mock_db()

        await service.delete_account(user)

        self.assertIsNone(user.phone_number)
        self.assertIsNone(user.email)
        self.assertIsNone(user.telegram_id)
        self.assertNotEqual(user.username, "dilnoza")
        self.assertTrue(user.username.startswith("deleted_42_"))

    async def test_the_profile_is_erased(self):
        user, service = live_user(), service_with_mock_db()

        await service.delete_account(user)

        for field in (
            "first_name", "last_name", "profile_image",
            "bio", "school_name", "date_of_birth", "gender",
        ):
            with self.subTest(field=field):
                self.assertIsNone(getattr(user, field))

    async def test_the_password_becomes_one_nobody_holds(self):
        user, service = live_user(), service_with_mock_db()
        old_hash = user.password_hash

        await service.delete_account(user)

        self.assertNotEqual(user.password_hash, old_hash)
        self.assertTrue(user.password_hash)

    async def test_the_row_is_marked_deleted_and_inactive(self):
        user, service = live_user(), service_with_mock_db()

        await service.delete_account(user)

        self.assertIsNotNone(user.deleted_at)
        self.assertFalse(user.is_active)

    async def test_copies_of_the_name_in_other_tables_go_too(self):
        """Faqat `users` ga yozish yetmaydi: nom reyting va do'stlar ro'yxatida ham bor."""
        user, service = live_user(), service_with_mock_db()

        await service.delete_account(user)

        # contacts, device tokens, mistake bank and subjects DELETE +
        # session_participants UPDATE
        self.assertEqual(service.db.execute.await_count, 5)
        service.db.commit.assert_awaited_once()

    async def test_deleting_twice_changes_nothing(self):
        """Qayta yuborilgan so'rov username'ni ikkinchi marta almashtirmasligi kerak."""
        user, service = live_user(), service_with_mock_db()

        await service.delete_account(user)
        username_after_first = user.username
        await service.delete_account(user)

        self.assertEqual(user.username, username_after_first)
        self.assertEqual(service.db.commit.await_count, 1)


class DeletedAccountCannotSignInTests(IsolatedAsyncioTestCase):
    """Qator qolgani uchun eski token hali ham foydalanuvchini topadi."""

    async def test_an_existing_token_stops_working(self):
        deleted = SimpleNamespace(id=42, deleted_at="2026-12-24T10:00:00Z")
        user_service = SimpleNamespace(get=AsyncMock(return_value=deleted))

        with patch(
            "app.api.v1.common.auth.dependencies.current_user.jwt.decode",
            return_value={"sub": "42"},
        ):
            with self.assertRaises(HTTPException) as caught:
                await get_current_user(token="any", user_service=user_service)

        self.assertEqual(caught.exception.status_code, 401)

    async def test_a_live_account_still_passes(self):
        alive = SimpleNamespace(id=7, deleted_at=None)
        user_service = SimpleNamespace(get=AsyncMock(return_value=alive))

        with patch(
            "app.api.v1.common.auth.dependencies.current_user.jwt.decode",
            return_value={"sub": "7"},
        ):
            resolved = await get_current_user(token="any", user_service=user_service)

        self.assertIs(resolved, alive)


class RefreshTokenGuardTests(IsolatedAsyncioTestCase):
    """Refresh token access tokendan ancha uzoq yashaydi.

    Mini App kirishda endi refresh token ham oladi, shuning uchun bu yo'l
    ochiq qolsa, o'chirilgan hisob haftalab yangi access token olib turardi.
    """

    @staticmethod
    def _service(user) -> AuthService:
        service = AuthService(db=AsyncMock())
        service.repo = SimpleNamespace(get_by_id=AsyncMock(return_value=user))
        return service

    async def test_a_deleted_account_cannot_refresh(self):
        service = self._service(
            SimpleNamespace(id=42, is_bot=False, deleted_at="2026-12-24T10:00:00Z")
        )

        with self.assertRaises(HTTPException) as caught:
            await service.refresh(create_refresh_token("42"))

        self.assertEqual(caught.exception.status_code, 401)

    async def test_a_bellashuv_stand_in_cannot_refresh(self):
        service = self._service(SimpleNamespace(id=5, is_bot=True, deleted_at=None))

        with self.assertRaises(HTTPException) as caught:
            await service.refresh(create_refresh_token("5"))

        self.assertEqual(caught.exception.status_code, 401)

    async def test_a_live_account_still_refreshes(self):
        service = self._service(SimpleNamespace(id=7, is_bot=False, deleted_at=None))

        tokens = await service.refresh(create_refresh_token("7"))

        self.assertIn("access_token", tokens)
        self.assertIn("refresh_token", tokens)

    async def test_an_access_token_is_not_accepted_here(self):
        """Tur tekshiruvi: aks holda qisqa token uzoq tokenga aylanib ketardi."""
        service = self._service(SimpleNamespace(id=7, is_bot=False, deleted_at=None))

        with self.assertRaises(HTTPException) as caught:
            await service.refresh(create_access_token("7"))

        self.assertEqual(caught.exception.status_code, 401)
