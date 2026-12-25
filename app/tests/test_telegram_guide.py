from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from app.bot.keyboards.inline import (
    GUIDE_PAGE,
    app_url,
    guide_keyboard,
    guide_url,
)
from app.bot.keyboards.reply import MENU_APP_TEXT, main_menu_keyboard


def settings_with(url):
    return patch("app.bot.keyboards.inline.settings", SimpleNamespace(
        TELEGRAM_WEBAPP_URL=url, BASE_URL="http://127.0.0.1:8000"
    ))


class GuideUrlTests(TestCase):
    def test_the_page_sits_next_to_the_mini_app_bundle(self):
        with settings_with("https://app.myedunova.uz"):
            self.assertEqual(guide_url(), f"https://app.myedunova.uz/{GUIDE_PAGE}")

    def test_a_base_path_is_kept(self):
        with settings_with("https://x.trycloudflare.com/sub/"):
            self.assertEqual(guide_url(), f"https://x.trycloudflare.com/sub/{GUIDE_PAGE}")

    def test_query_parameters_of_the_base_are_dropped(self):
        with settings_with("https://app.myedunova.uz/?v=2"):
            self.assertEqual(guide_url(), f"https://app.myedunova.uz/{GUIDE_PAGE}")

    def test_without_https_there_is_no_guide(self):
        with settings_with("http://127.0.0.1:5174"), \
             patch("app.bot.keyboards.inline._TUNNEL_LOG") as log:
            log.read_text.side_effect = OSError
            with self.assertRaises(ValueError):
                guide_url()

    def test_the_api_address_is_never_used_as_the_mini_app(self):
        with patch("app.bot.keyboards.inline.settings", SimpleNamespace(
            TELEGRAM_WEBAPP_URL=None, BASE_URL="https://api.myedunova.uz"
        )), patch("app.bot.keyboards.inline._TUNNEL_LOG") as log:
            log.read_text.side_effect = OSError
            with self.assertRaises(ValueError):
                guide_url()

    def test_a_quick_tunnel_serves_the_frontend_from_its_root(self):
        with settings_with(None), patch("app.bot.keyboards.inline._TUNNEL_LOG") as log:
            log.read_text.return_value = "https://a-b.trycloudflare.com"
            self.assertEqual(guide_url(), f"https://a-b.trycloudflare.com/{GUIDE_PAGE}")


class AppUrlTests(TestCase):
    def test_the_app_opens_at_its_own_root(self):
        with settings_with("https://app.myedunova.uz"):
            self.assertEqual(app_url(), "https://app.myedunova.uz")

    def test_no_quiz_or_mode_is_carried_into_it(self):
        """Bosh sahifa demak: bitta testga yoki tahlil rejimiga tushib
        qolmasligi kerak."""
        with settings_with("https://app.myedunova.uz/"):
            url = app_url()

        self.assertNotIn("quiz_id", url)
        self.assertNotIn("mode", url)

    def test_a_base_path_is_kept(self):
        with settings_with("https://x.trycloudflare.com/sub/"):
            self.assertEqual(app_url(), "https://x.trycloudflare.com/sub/")

    def test_without_https_there_is_no_app(self):
        with settings_with("http://127.0.0.1:5174"), \
             patch("app.bot.keyboards.inline._TUNNEL_LOG") as log:
            log.read_text.side_effect = OSError
            with self.assertRaises(ValueError):
                app_url()


class MenuButtonTests(TestCase):
    def texts(self, keyboard):
        return [button.text for row in keyboard.keyboard for button in row]

    def test_the_menu_carries_the_app_as_its_own_row(self):
        with settings_with("https://app.myedunova.uz"):
            keyboard = main_menu_keyboard()

        self.assertEqual(self.texts(keyboard)[-1], MENU_APP_TEXT)
        self.assertEqual(len(keyboard.keyboard[-1]), 1)

    def test_the_button_opens_the_app_inside_telegram(self):
        with settings_with("https://app.myedunova.uz"):
            button = main_menu_keyboard().keyboard[-1][0]

        self.assertEqual(button.web_app.url, "https://app.myedunova.uz")

    def test_the_guide_page_is_no_longer_what_the_menu_opens(self):
        with settings_with("https://app.myedunova.uz"):
            button = main_menu_keyboard().keyboard[-1][0]

        self.assertNotIn(GUIDE_PAGE, button.web_app.url)

    def test_without_an_https_base_the_button_stays_but_loses_the_mini_app(self):
        # Aks holda butun menyu klaviaturasi qurilmay qolardi.
        with settings_with(None), patch("app.bot.keyboards.inline._TUNNEL_LOG") as log:
            log.read_text.side_effect = OSError
            button = main_menu_keyboard().keyboard[-1][0]

        self.assertEqual(button.text, MENU_APP_TEXT)
        self.assertIsNone(button.web_app)


class AppMessageTests(IsolatedAsyncioTestCase):
    """Tugma Mini App'ni olib yurmaganda matn sifatida keladi."""

    async def _tap(self, url):
        from app.bot.handlers.menu import open_app_from_menu

        message = SimpleNamespace(answer=AsyncMock())
        state = SimpleNamespace(set_state=AsyncMock())
        with settings_with(url), patch("app.bot.keyboards.inline._TUNNEL_LOG") as log:
            log.read_text.side_effect = OSError
            await open_app_from_menu(message, state)
        return message

    async def test_a_plain_tap_answers_with_an_inline_button(self):
        message = await self._tap("https://app.myedunova.uz")

        keyboard = message.answer.await_args.kwargs["reply_markup"]
        button = keyboard.inline_keyboard[0][0]
        self.assertEqual(button.web_app.url, "https://app.myedunova.uz")
        self.assertIn("EduNova ilovasi", message.answer.await_args.args[0])

    async def test_a_missing_base_is_reported_instead_of_crashing(self):
        message = await self._tap(None)

        self.assertIsNone(message.answer.await_args.kwargs.get("reply_markup"))
        self.assertIn("mavjud emas", message.answer.await_args.args[0])


class GuideMessageTests(IsolatedAsyncioTestCase):
    """Qo'llanma endi `/qollanma` buyrug'i orqali ochiladi."""

    async def _tap(self, url):
        from app.bot.handlers.menu import show_guide_command

        message = SimpleNamespace(answer=AsyncMock())
        state = SimpleNamespace(set_state=AsyncMock())
        with settings_with(url), patch("app.bot.keyboards.inline._TUNNEL_LOG") as log:
            log.read_text.side_effect = OSError
            await show_guide_command(message, state)
        return message

    async def test_a_plain_tap_answers_with_an_inline_button(self):
        message = await self._tap("https://app.myedunova.uz")

        keyboard = message.answer.await_args.kwargs["reply_markup"]
        button = keyboard.inline_keyboard[0][0]
        self.assertEqual(button.web_app.url, f"https://app.myedunova.uz/{GUIDE_PAGE}")
        self.assertIn("Qo'llanma", message.answer.await_args.args[0])

    async def test_a_missing_base_is_reported_instead_of_crashing(self):
        message = await self._tap(None)

        self.assertIsNone(message.answer.await_args.kwargs.get("reply_markup"))
        self.assertIn("mavjud emas", message.answer.await_args.args[0])
