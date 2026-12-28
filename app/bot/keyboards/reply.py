from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

MENU_TEST_WORK_TEXT = "▶️ Test ishlash"
MENU_TEST_CREATE_TEXT = "➕ Test yaratish"
MENU_TESTS_TEXT = "📚 Testlar"
MENU_RESULTS_TEXT = "📊 Natijalar"
MENU_FRIENDS_TEXT = "👥 Do‘stlar bilan ishlash"
MENU_APP_TEXT = "🚀 Ilovaga kirish"

#: Buttons the menu no longer offers. A reply keyboard is persistent, so a
#: phone that last opened the bot months ago still shows the old row until the
#: bot sends a new keyboard -- tapping one of these has to lead somewhere
#: better than silence. `retired_menu_text` answers them with a fresh menu,
#: which also replaces the stale keyboard.
RETIRED_MENU_TEXTS = frozenset({
    # Never built; the handler only ever replied "hozircha tayyorlanmoqda".
    "📡 Jonli sessiyaga qo‘shilish",
    # Replaced by MENU_APP_TEXT.
    "📘 Qo‘llanma",
})


def app_button() -> KeyboardButton:
    """Plain text on purpose: `open_app_from_menu` answers with an inline button.

    Telegram gives a Mini App opened from a reply-keyboard button an empty
    `initData`, so the app could not tell who the user is and showed the login
    page. Opened from an inline button it signs the user in by itself.
    """
    return KeyboardButton(text=MENU_APP_TEXT)


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=MENU_TEST_WORK_TEXT),
                KeyboardButton(text=MENU_TEST_CREATE_TEXT),
            ],
            [
                KeyboardButton(text=MENU_TESTS_TEXT),
                KeyboardButton(text=MENU_RESULTS_TEXT),
            ],
            [KeyboardButton(text=MENU_FRIENDS_TEXT)],
            [app_button()],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Kerakli bo‘limni tanlang",
    )


def contact_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Telefon raqamni yuborish", request_contact=True)],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
    )
