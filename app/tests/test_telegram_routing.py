"""Marshrutlash: bosilgan tugma va yozilgan buyruq o'z handleriga yetib boradimi.

Bu testlar handlerning ichini emas, **dispetcher tanlovini** tekshiradi --
ya'ni routerlar to'g'ri ulanganini va chat turi bo'yicha filtrlar
kutilganidek ishlashini. Shuning uchun ular `main.build_dispatcher()` dan
foydalanadi: ulanishni nusxa qilsak, `main.py` o'zgarganda test jim qolardi.
"""

from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase

from aiogram import Bot
from aiogram.enums import ChatType
from aiogram.types import Chat, Document, Message, Update, User

from app.bot.keyboards import reply as menu_buttons
from app.bot.main import build_dispatcher

USER = User(id=7, is_bot=False, first_name="Test")


def update(text: str, chat_type: str = ChatType.PRIVATE, chat_id: int = 5) -> Update:
    return Update(
        update_id=1,
        message=Message(
            message_id=1,
            date=datetime.now(timezone.utc),
            chat=Chat(id=chat_id, type=chat_type),
            from_user=USER,
            text=text,
        ),
    )


def document_update(
    file_name: str = "DTM-2021.pdf",
    chat_type: str = ChatType.PRIVATE,
    chat_id: int = 5,
) -> Update:
    """Fayl biriktirilgan xabar."""
    return Update(
        update_id=2,
        message=Message(
            message_id=2,
            date=datetime.now(timezone.utc),
            chat=Chat(id=chat_id, type=chat_type),
            from_user=USER,
            document=Document(
                file_id="FILE-1",
                file_unique_id="UNIQUE-1",
                file_name=file_name,
                mime_type="application/pdf",
            ),
        ),
    )


class RoutingTests(IsolatedAsyncioTestCase):
    """Har bir holatda qaysi handler tanlanganini o'lchaydi."""

    # Routerlar modul darajasidagi yagona obyekt: ularni ikkinchi marta
    # ulab bo'lmaydi, shuning uchun dispetcher bir marta quriladi.
    dispatcher = None

    @classmethod
    def setUpClass(cls):
        cls.dispatcher = build_dispatcher()

    async def asyncSetUp(self):
        self.chosen: list[str] = []
        self.bot = Bot(token="123456:AAtest")
        # Handlerlar o'rniga yozib boruvchi qo'yiladi, lekin routerlar umumiy
        # bo'lgani uchun asl holat testdan keyin qaytariladi.
        self.restore: list[tuple] = []
        self._silence(self.dispatcher)

    async def asyncTearDown(self):
        for handler, callback in self.restore:
            handler.callback = callback
        await self.bot.session.close()

    def _silence(self, router) -> None:
        """Handlerlarni bajarmaymiz -- faqat qaysi biri tanlanganini yozamiz."""
        observers = (router.message, router.callback_query, router.my_chat_member)
        for observer in observers:
            for handler in observer.handlers:
                name = getattr(handler.callback, "__name__", "?")
                self.restore.append((handler, handler.callback))

                async def recorder(*args, _name=name, **kwargs):
                    self.chosen.append(_name)

                handler.callback = recorder
        for sub in router.sub_routers:
            self._silence(sub)

    async def route(self, event: Update) -> str | None:
        self.chosen.clear()
        await self.dispatcher.feed_update(self.bot, event)
        return self.chosen[0] if self.chosen else None

    # ----------------------------------------------------------------
    # Asosiy menyu tugmalari
    # ----------------------------------------------------------------

    async def test_every_menu_button_reaches_a_handler(self):
        """Klaviaturadagi tugma javobsiz qolsa, foydalanuvchi uchun bot o'lik."""
        buttons = {
            menu_buttons.MENU_TESTS_TEXT: "show_quizzes_from_menu",
            menu_buttons.MENU_TEST_WORK_TEXT: "show_quizzes_from_menu",
            menu_buttons.MENU_TEST_CREATE_TEXT: "request_quiz_source_from_menu",
            menu_buttons.MENU_FRIENDS_TEXT: "show_friends_quizzes_from_menu",
            menu_buttons.MENU_RESULTS_TEXT: "show_results_from_menu",
            menu_buttons.MENU_APP_TEXT: "open_app_from_menu",
        }

        for text, expected in buttons.items():
            with self.subTest(button=text):
                self.assertEqual(await self.route(update(text)), expected)

    # ----------------------------------------------------------------
    # Buyruqlar
    # ----------------------------------------------------------------

    async def test_start_opens_registration(self):
        self.assertEqual(await self.route(update("/start")), "start")

    async def test_the_guide_has_a_command_of_its_own(self):
        """Menyu qatori endi ilovani ochadi, shuning uchun qo'llanmaga
        boradigan yagona yo'l shu buyruq."""
        self.assertEqual(await self.route(update("/qollanma")), "show_guide_command")

    async def test_channel_command_works_in_private(self):
        self.assertEqual(await self.route(update("/kanal")), "start_channel_flow")

    async def test_challenge_in_private_offers_the_group_list(self):
        self.assertEqual(await self.route(update("/challenge")), "start_group_flow")

    async def test_challenge_in_a_group_opens_the_waiting_room(self):
        """Bir xil buyruq, chat turiga qarab boshqa handler."""
        routed = await self.route(update("/challenge", ChatType.GROUP, -100))

        self.assertEqual(routed, "challenge")

    # ----------------------------------------------------------------
    # Chat turi chegaralari
    # ----------------------------------------------------------------

    async def test_the_channel_command_is_ignored_in_a_group(self):
        self.assertIsNone(await self.route(update("/kanal", ChatType.GROUP, -100)))

    async def test_menu_buttons_are_ignored_in_a_group(self):
        """Guruhda tasodifan yozilgan menyu matni botni qo'zg'atmasligi kerak."""
        routed = await self.route(
            update(menu_buttons.MENU_TESTS_TEXT, ChatType.GROUP, -100)
        )

        self.assertIsNone(routed)

    # ----------------------------------------------------------------
    # Yuborilgan fayl
    # ----------------------------------------------------------------

    async def test_a_pdf_sent_with_no_active_flow_reaches_the_quiz_builder(self):
        """Tugma bosilmagan boʻlsa ham PDF test yaratishni boshlashi kerak.

        Bu handler fayllar uchun eng oxirgi: agar kimdir undan oldin yana bitta
        fayl handleri qoʻshsa, shu test qulab, sababini darrov koʻrsatadi.
        """
        self.assertEqual(await self.route(document_update()), "receive_any_pdf")

    async def test_a_file_dropped_in_a_group_is_left_alone(self):
        """Sinf guruhidagi fayl bot uchun emas -- u yerda test oʻtkazilayotgan boʻlishi mumkin."""
        routed = await self.route(
            document_update(chat_type=ChatType.GROUP, chat_id=-100)
        )

        self.assertIsNone(routed)

    async def test_unknown_text_is_left_alone(self):
        self.assertIsNone(await self.route(update("salom")))
