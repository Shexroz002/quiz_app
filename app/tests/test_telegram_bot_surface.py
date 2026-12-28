"""Botning menyu va test yaratish kirish nuqtalari.

Bu yerda handlerlarning o'zi tekshiriladi: tugma bosilganda holat tozalanadimi,
so'rov to'g'ri bayroqlar bilan uzatiladimi, yaroqsiz ma'lumot rad etiladimi.
Og'ir qismlar (katalog chizish, natija tarixi) alohida testlarda qoplangan,
shuning uchun ular bu yerda almashtiriladi -- maqsad ularga **qanday** murojaat
qilinishini qayd etish.
"""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from app.bot.handlers import menu as menu_handlers
from app.bot.handlers import quiz as quiz_handlers
from app.bot.handlers import start as start_handlers
from app.bot.handlers.channel import cancel_chat_picker
from app.bot.states import QuizDurationState, QuizGenerationState


def message(text: str = "", chat_id: int = 5, user_id: int = 7):
    return SimpleNamespace(
        text=text,
        chat=SimpleNamespace(id=chat_id),
        from_user=SimpleNamespace(id=user_id),
        answer=AsyncMock(),
        bot=SimpleNamespace(edit_message_text=AsyncMock()),
    )


def callback(data: str = "", message_id: int = 10, user_id: int = 7):
    return SimpleNamespace(
        data=data,
        from_user=SimpleNamespace(id=user_id),
        message=SimpleNamespace(
            message_id=message_id,
            chat=SimpleNamespace(id=5),
            answer=AsyncMock(),
            edit_reply_markup=AsyncMock(),
        ),
        answer=AsyncMock(),
    )


def state():
    return SimpleNamespace(
        set_state=AsyncMock(),
        update_data=AsyncMock(),
        get_data=AsyncMock(return_value={}),
        clear=AsyncMock(),
    )


def document_message(file_name: str = "DTM-2021.pdf", mime: str = "application/pdf"):
    """Fayl biriktirilgan xabar."""
    msg = message()
    msg.document = SimpleNamespace(
        file_name=file_name, mime_type=mime, file_id="FILE-1"
    )
    return msg


class MenuEntryPointTests(IsolatedAsyncioTestCase):
    """Reply-tugmalar: har biri holatni tozalab, kerakli bo'limni ochadi."""

    async def test_the_create_button_offers_the_two_sources(self):
        msg, fsm = message(), state()

        await menu_handlers.request_quiz_source_from_menu(msg, fsm)

        fsm.set_state.assert_awaited_once_with(None)
        msg.answer.assert_awaited_once()
        self.assertEqual(
            msg.answer.await_args.args[0], menu_handlers.QUIZ_SOURCE_PROMPT
        )

    async def test_the_tests_button_opens_the_single_player_catalogue(self):
        msg, fsm = message(), state()

        with patch.object(
            menu_handlers, "show_quiz_catalog", new_callable=AsyncMock
        ) as catalog:
            await menu_handlers.show_quizzes_from_menu(msg, fsm)

        fsm.set_state.assert_awaited_once_with(None)
        self.assertEqual(
            catalog.await_args.kwargs, {"page": 1, "single_player": True}
        )

    async def test_the_friends_button_clears_any_channel_target(self):
        """Avvalgi kanal tanlovi qolib ketsa, test o'sha kanalga joylanardi."""
        msg, fsm = message(), state()

        with patch.object(
            menu_handlers, "show_quiz_catalog", new_callable=AsyncMock
        ) as catalog:
            await menu_handlers.show_friends_quizzes_from_menu(msg, fsm)

        self.assertEqual(
            fsm.update_data.await_args.kwargs,
            {menu_handlers.CHANNEL_TARGET_KEY: None},
        )
        self.assertEqual(catalog.await_args.kwargs, {"page": 1, "friends_mode": True})

    async def test_the_results_button_opens_the_first_page(self):
        msg, fsm = message(), state()

        with patch.object(
            menu_handlers, "show_result_history", new_callable=AsyncMock
        ) as history:
            await menu_handlers.show_results_from_menu(msg, fsm)

        fsm.set_state.assert_awaited_once_with(None)
        self.assertEqual(history.await_args.kwargs, {"page": 1})

    async def test_a_retired_button_is_answered_with_a_fresh_menu(self):
        """Old keyboards live on phones, so the taps have to land somewhere.

        Answering with the menu also replaces the stale keyboard, which is how
        the retired button finally disappears.
        """
        key = next(iter(menu_handlers.RETIRED_MENU_TEXTS))
        msg, fsm = message(text=key), state()

        with patch.object(
            menu_handlers, "show_main_menu", new_callable=AsyncMock
        ) as main_menu:
            await menu_handlers.retired_menu_text(msg, fsm)

        fsm.set_state.assert_awaited_once_with(None)
        main_menu.assert_awaited_once_with(msg)

    async def test_every_retired_button_is_routed(self):
        """A name left in the set but not on the router would answer nothing."""
        from app.bot.keyboards.reply import RETIRED_MENU_TEXTS, main_menu_keyboard

        live = {button.text for row in main_menu_keyboard().keyboard for button in row}
        self.assertEqual(live & RETIRED_MENU_TEXTS, set())
        self.assertTrue(RETIRED_MENU_TEXTS)


class MenuCallbackTests(IsolatedAsyncioTestCase):
    """Inline tugmalar: javob berilishi va to'g'ri bo'lim ochilishi."""

    async def test_the_create_callback_is_answered_before_replying(self):
        cb, fsm = callback(), state()

        await menu_handlers.request_quiz_source(cb, fsm)

        cb.answer.assert_awaited_once()
        cb.message.answer.assert_awaited_once()

    async def test_opening_the_catalogue_remembers_the_header_message(self):
        """Katalog yopilganda sarlavha xabari ham o'chiriladi -- id kerak."""
        cb, fsm = callback(message_id=42), state()

        with patch.object(
            menu_handlers, "show_quiz_catalog", new_callable=AsyncMock
        ):
            await menu_handlers.show_quizzes(cb, fsm)

        fsm.update_data.assert_awaited_once_with(quiz_catalog_header_message_id=42)

    async def test_the_results_callback_opens_the_first_page(self):
        cb, fsm = callback(), state()

        with patch.object(
            menu_handlers, "show_result_history", new_callable=AsyncMock
        ) as history:
            await menu_handlers.show_results(cb, fsm)

        self.assertEqual(history.await_args.kwargs, {"page": 1})

    async def test_a_valid_results_page_is_opened(self):
        cb = callback(data=f"{menu_handlers.RESULTS_LIST_PAGE}3")

        with patch.object(
            menu_handlers, "show_result_history", new_callable=AsyncMock
        ) as history:
            await menu_handlers.paginate_results(cb)

        self.assertEqual(history.await_args.kwargs, {"page": 3})

    async def test_a_broken_results_page_is_refused_without_a_request(self):
        cb = callback(data=f"{menu_handlers.RESULTS_LIST_PAGE}abc")

        with patch.object(
            menu_handlers, "show_result_history", new_callable=AsyncMock
        ) as history:
            await menu_handlers.paginate_results(cb)

        history.assert_not_awaited()
        self.assertTrue(cb.answer.await_args.kwargs.get("show_alert"))

    async def test_the_current_page_button_only_stops_the_spinner(self):
        cb = callback(data=menu_handlers.RESULTS_CURRENT)

        await menu_handlers.show_current_results_page(cb)

        cb.answer.assert_awaited_once_with()
        cb.message.answer.assert_not_awaited()

    async def test_the_current_quiz_page_button_only_stops_the_spinner(self):
        cb = callback(data="single:quizzes:current")

        await menu_handlers.show_current_quiz_page(cb)

        cb.answer.assert_awaited_once_with()


class CatalogPaginationTests(IsolatedAsyncioTestCase):
    """Ikki katalog bir xil funksiyaga tayanadi -- bayroqlar aralashmasligi kerak."""

    async def test_single_player_pages_keep_the_single_player_flag(self):
        cb, fsm = callback(data=f"{menu_handlers.SINGLE_QUIZ_LIST_PAGE}2"), state()

        with patch.object(
            menu_handlers, "paginate_quiz_catalog", new_callable=AsyncMock
        ) as paginate:
            await menu_handlers.paginate_single_player_quizzes(cb, fsm)

        self.assertEqual(
            paginate.await_args.kwargs,
            {"prefix": menu_handlers.SINGLE_QUIZ_LIST_PAGE, "single_player": True},
        )

    async def test_friends_pages_keep_the_friends_flag(self):
        cb, fsm = callback(data=f"{menu_handlers.FRIENDS_QUIZ_LIST_PAGE}2"), state()

        with patch.object(
            menu_handlers, "paginate_quiz_catalog", new_callable=AsyncMock
        ) as paginate:
            await menu_handlers.paginate_friends_quizzes(cb, fsm)

        self.assertEqual(
            paginate.await_args.kwargs,
            {"prefix": menu_handlers.FRIENDS_QUIZ_LIST_PAGE, "friends_mode": True},
        )

    async def test_single_player_duration_menu_keeps_its_flag(self):
        cb, fsm = callback(data=f"{menu_handlers.SINGLE_QUIZ_DURATION_MENU}1"), state()

        with patch.object(
            menu_handlers, "show_duration_menu", new_callable=AsyncMock
        ) as menu:
            await menu_handlers.select_single_player_duration(cb, fsm)

        self.assertEqual(
            menu.await_args.kwargs,
            {"prefix": menu_handlers.SINGLE_QUIZ_DURATION_MENU, "single_player": True},
        )

    async def test_friends_duration_menu_keeps_its_flag(self):
        cb, fsm = callback(data=f"{menu_handlers.FRIENDS_QUIZ_DURATION_MENU}1"), state()

        with patch.object(
            menu_handlers, "show_duration_menu", new_callable=AsyncMock
        ) as menu:
            await menu_handlers.select_friends_duration(cb, fsm)

        self.assertEqual(
            menu.await_args.kwargs,
            {"prefix": menu_handlers.FRIENDS_QUIZ_DURATION_MENU, "friends_mode": True},
        )

    async def test_each_custom_duration_waits_in_its_own_state(self):
        """Ikkalasi bir xil holatda kutsa, javob noto'g'ri yo'lga tushardi."""
        cb, fsm = callback(data=f"{menu_handlers.SINGLE_QUIZ_DURATION_CUSTOM}1"), state()

        with patch.object(
            menu_handlers, "prepare_custom_duration", new_callable=AsyncMock
        ) as prepare:
            await menu_handlers.request_single_player_custom_duration(cb, fsm)
            single_state = prepare.await_args.kwargs["target_state"]

            await menu_handlers.request_friends_custom_duration(cb, fsm)
            friends_state = prepare.await_args.kwargs["target_state"]

        self.assertEqual(
            single_state, QuizDurationState.waiting_for_single_player_custom_minutes
        )
        self.assertEqual(
            friends_state, QuizDurationState.waiting_for_friends_custom_minutes
        )
        self.assertNotEqual(single_state, friends_state)


class QuizCreationEntryTests(IsolatedAsyncioTestCase):
    """Test yaratish: manba tanlash va noto'g'ri yuborilgan narsani rad etish."""

    async def test_choosing_pdf_waits_for_a_document(self):
        cb, fsm = callback(), state()

        await quiz_handlers.choose_pdf_source(cb, fsm)

        fsm.set_state.assert_awaited_once_with(QuizGenerationState.waiting_for_pdf)
        cb.answer.assert_awaited_once()
        cb.message.answer.assert_awaited_once()

    async def test_choosing_ai_without_subjects_refuses_instead_of_hanging(self):
        cb, fsm = callback(), state()

        with patch.object(
            quiz_handlers, "load_subjects_page",
            new_callable=AsyncMock, return_value=([], 1, 1, 0),
        ):
            await quiz_handlers.choose_ai_source(cb, fsm)

        fsm.set_state.assert_not_awaited()
        self.assertTrue(cb.answer.await_args.kwargs.get("show_alert"))

    async def test_choosing_ai_with_subjects_waits_for_one(self):
        cb, fsm = callback(), state()

        with patch.object(
            quiz_handlers, "load_subjects_page",
            new_callable=AsyncMock,
            return_value=([{"id": 1, "name": "Fizika"}], 1, 1, 1),
        ), patch.object(quiz_handlers, "ai_subject_keyboard", return_value=None):
            await quiz_handlers.choose_ai_source(cb, fsm)

        fsm.set_state.assert_awaited_once_with(
            QuizGenerationState.waiting_for_ai_subject
        )

    async def test_cancelling_ai_generation_clears_the_state(self):
        cb, fsm = callback(), state()

        await quiz_handlers.cancel_ai_generation(cb, fsm)

        fsm.clear.assert_awaited_once()
        cb.message.edit_reply_markup.assert_awaited_once_with(reply_markup=None)

    async def test_a_non_pdf_file_is_refused(self):
        msg = message()

        await quiz_handlers.reject_non_pdf(msg)

        msg.answer.assert_awaited_once()

    async def test_a_non_text_topic_is_refused(self):
        msg = message()

        await quiz_handlers.reject_non_text_description(msg)

        msg.answer.assert_awaited_once()


class AnyPdfStartsAQuizTests(IsolatedAsyncioTestCase):
    """Chatga tashlangan har qanday PDF test yaratishni boshlaydi.

    Avval PDF faqat "Test yaratish -> PDF" tugmasidan keyingi holatda qabul
    qilinardi. Boshqa paytda yuborilgan fayl hech bir handlerga tushmas, bot
    jim qolardi -- foydalanuvchi uchun bu "bot ishlamayapti" degani edi.
    """

    async def test_a_pdf_sent_with_no_active_flow_starts_generation(self):
        msg, fsm = document_message(), state()

        with patch.object(
            quiz_handlers, "_start_pdf_quiz", new_callable=AsyncMock
        ) as start:
            await quiz_handlers.receive_any_pdf(msg, fsm, None)

        start.assert_awaited_once()
        self.assertIs(start.await_args.args[2], msg.document)

    async def test_a_non_pdf_file_is_refused_without_starting_a_job(self):
        """Aks holda foydalanuvchi "qabul qilindi" ni ko'rib, keyin xatoga uchrardi."""
        msg, fsm = document_message("hisobot.docx", "application/msword"), state()

        with patch.object(
            quiz_handlers, "_start_pdf_quiz", new_callable=AsyncMock
        ) as start:
            await quiz_handlers.receive_any_pdf(msg, fsm, None)

        start.assert_not_awaited()
        msg.answer.assert_awaited_once()

    async def test_a_pdf_replaces_a_half_finished_flow(self):
        """AI tavsifi yarim qolgan bo'lsa ham, PDF yangi oqimni boshlaydi."""
        msg, fsm = document_message(), state()

        with patch.object(quiz_handlers, "_start_pdf_quiz", new_callable=AsyncMock):
            await quiz_handlers.receive_any_pdf(msg, fsm, None)

        fsm.clear.assert_awaited_once()

    async def test_a_file_without_a_name_is_judged_by_its_type(self):
        """Telegram ba'zan nom bermaydi -- o'shanda tur hal qiladi."""
        self.assertTrue(
            quiz_handlers._is_pdf(SimpleNamespace(file_name=None, mime_type="application/pdf"))
        )
        self.assertFalse(
            quiz_handlers._is_pdf(SimpleNamespace(file_name=None, mime_type="image/jpeg"))
        )


class RegistrationGuardTests(IsolatedAsyncioTestCase):
    async def test_anything_but_a_contact_is_refused(self):
        msg = message(text="+998901234567")

        await start_handlers.reject_non_contact(msg)

        msg.answer.assert_awaited_once()


class ChatPickerTests(IsolatedAsyncioTestCase):
    async def test_cancelling_the_picker_forgets_the_target_chat(self):
        msg, fsm = message(), state()

        await cancel_chat_picker(msg, fsm)

        fsm.set_state.assert_awaited_once_with(None)
        self.assertEqual(
            fsm.update_data.await_args.kwargs,
            {menu_handlers.CHANNEL_TARGET_KEY: None},
        )
        msg.answer.assert_awaited_once()
