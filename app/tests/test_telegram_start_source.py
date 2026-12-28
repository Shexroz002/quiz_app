"""Where a `/start` came from, and whether the count can be trusted.

The point of this feature is a number someone spends money against, so these
tests care about two things above all: that every press lands in exactly one
bucket (otherwise the totals do not add up), and that a counter failing never
costs a sign-up.
"""

from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from app.bot.handlers.start import finish_registration, start
from app.bot.utils.start_source import (
    CHALLENGE_SOURCE,
    DIRECT_SOURCE,
    MAX_PAYLOAD_LENGTH,
    ROOM_SOURCE,
    is_campaign_source,
    normalize_start_source,
)


class NormalizeTests(TestCase):
    def test_a_campaign_label_is_kept_as_written(self):
        self.assertEqual(normalize_start_source("tg_kanal1"), "tg_kanal1")
        self.assertEqual(normalize_start_source("instagram-jan"), "instagram-jan")

    def test_no_payload_counts_as_direct(self):
        for empty in (None, ""):
            with self.subTest(payload=empty):
                self.assertEqual(normalize_start_source(empty), DIRECT_SOURCE)

    def test_room_links_collapse_into_one_bucket(self):
        """One row per room code would scatter the sharing loop across the table."""
        self.assertEqual(normalize_start_source("room_A1B2C3"), ROOM_SOURCE)
        self.assertEqual(normalize_start_source("room_ZZZZZZ"), ROOM_SOURCE)

    def test_challenge_links_collapse_too(self):
        self.assertEqual(
            normalize_start_source("challenge_5_-100123_77_abcdef"), CHALLENGE_SOURCE
        )

    def test_a_payload_telegram_could_not_have_sent_is_not_stored(self):
        """The payload is written by whoever built the link, so it is untrusted."""
        for bad in (
            "a" * (MAX_PAYLOAD_LENGTH + 1),
            "drop table users",
            "kanal;1",
            "<script>",
            "kanal/1",
            "каналь",
        ):
            with self.subTest(payload=bad):
                self.assertEqual(normalize_start_source(bad), DIRECT_SOURCE)

    def test_a_payload_at_the_limit_still_counts(self):
        payload = "k" * MAX_PAYLOAD_LENGTH
        self.assertEqual(normalize_start_source(payload), payload)

    def test_every_payload_lands_in_exactly_one_bucket(self):
        """Nothing returns None, so presses and registrations always reconcile."""
        for payload in (None, "", "room_A1B2C3", "challenge_1_2_3_4", "tg_kanal1", "!!"):
            with self.subTest(payload=payload):
                self.assertIsInstance(normalize_start_source(payload), str)
                self.assertTrue(normalize_start_source(payload))


class CampaignTests(TestCase):
    def test_only_handed_out_links_count_as_campaigns(self):
        self.assertTrue(is_campaign_source("tg_kanal1"))
        for built_in in (DIRECT_SOURCE, ROOM_SOURCE, CHALLENGE_SOURCE):
            with self.subTest(source=built_in):
                self.assertFalse(is_campaign_source(built_in))


def _message(args=None):
    return SimpleNamespace(
        from_user=SimpleNamespace(id=500, first_name="Ali", last_name="Valiyev"),
        answer=AsyncMock(),
    )


def _state():
    return SimpleNamespace(
        clear=AsyncMock(), set_state=AsyncMock(), update_data=AsyncMock()
    )


class StartRecordingTests(IsolatedAsyncioTestCase):
    async def _start(self, args, *, user=None):
        message, state = _message(), _state()
        with patch(
            "app.bot.handlers.start.get_user_by_telegram_id", AsyncMock(return_value=user)
        ), patch(
            "app.bot.handlers.start.record_start",
            AsyncMock(return_value=normalize_start_source(args)),
        ) as record, patch(
            "app.bot.handlers.start.show_main_menu", AsyncMock()
        ), patch(
            "app.bot.handlers.start.enter_room", AsyncMock()
        ), patch(
            "app.bot.handlers.start.start_private_challenge",
            AsyncMock(return_value=False),
        ):
            await start(message, state, SimpleNamespace(args=args))
        return record, state

    async def test_a_stranger_is_recorded_as_a_new_press(self):
        record, _ = await self._start("tg_kanal1")

        self.assertEqual(record.await_args.kwargs["payload"], "tg_kanal1")
        self.assertTrue(record.await_args.kwargs["is_new_user"])
        self.assertIsNone(record.await_args.kwargs["user_id"])

    async def test_a_known_user_is_not_counted_as_a_sign_up(self):
        record, _ = await self._start("tg_kanal1", user=SimpleNamespace(id=7))

        self.assertFalse(record.await_args.kwargs["is_new_user"])
        self.assertEqual(record.await_args.kwargs["user_id"], 7)

    async def test_a_plain_start_is_recorded_too(self):
        """Without this the campaign share of traffic could not be worked out."""
        record, _ = await self._start(None)

        record.assert_awaited_once()
        self.assertIsNone(record.await_args.kwargs["payload"])

    async def test_the_source_is_carried_into_registration(self):
        _, state = await self._start("tg_kanal1")

        self.assertEqual(state.update_data.await_args.kwargs["start_source"], "tg_kanal1")

    async def test_a_room_link_still_opens_the_room(self):
        """Counting must not get in the way of what the link was for."""
        message, state = _message(), _state()
        with patch(
            "app.bot.handlers.start.get_user_by_telegram_id",
            AsyncMock(return_value=SimpleNamespace(id=7)),
        ), patch(
            "app.bot.handlers.start.record_start", AsyncMock(return_value=ROOM_SOURCE)
        ), patch(
            "app.bot.handlers.start.enter_room", AsyncMock()
        ) as enter, patch(
            "app.bot.handlers.start.show_main_menu", AsyncMock()
        ):
            await start(message, state, SimpleNamespace(args="room_A1B2C3"))

        self.assertEqual(enter.await_args.args[1], "A1B2C3")


class RegistrationAttributionTests(IsolatedAsyncioTestCase):
    async def _finish(self, *, start_source="tg_kanal1"):
        callback = SimpleNamespace(
            from_user=SimpleNamespace(id=500),
            answer=AsyncMock(),
            message=SimpleNamespace(answer=AsyncMock(), edit_reply_markup=AsyncMock()),
        )
        state = SimpleNamespace(
            get_data=AsyncMock(
                return_value={
                    "telegram_id": "500",
                    "first_name": "Ali",
                    "last_name": "Valiyev",
                    "phone_number": "+998901112233",
                    "selected_subject_ids": [1],
                    "pending_room_code": None,
                    "start_source": start_source,
                }
            ),
            clear=AsyncMock(),
        )
        register = AsyncMock(return_value=SimpleNamespace(id=42))
        with patch(
            "app.bot.handlers.start.get_user_by_telegram_id", AsyncMock(return_value=None)
        ), patch(
            "app.bot.handlers.start.save_telegram_profile_photo",
            AsyncMock(return_value=None),
        ), patch(
            "app.bot.handlers.start.register_telegram_student", register
        ), patch(
            "app.bot.handlers.start.attach_user_to_hits", AsyncMock()
        ) as attach, patch(
            "app.bot.handlers.start.show_main_menu", AsyncMock()
        ):
            await finish_registration(callback, state, SimpleNamespace())
        return register, attach

    async def test_the_new_account_carries_the_source_that_brought_it(self):
        register, _ = await self._finish()

        self.assertEqual(register.await_args.kwargs["start_source"], "tg_kanal1")

    async def test_the_presses_are_joined_to_the_new_account(self):
        _, attach = await self._finish()

        self.assertEqual(
            attach.await_args.kwargs, {"telegram_id": 500, "user_id": 42}
        )

    async def test_a_session_with_no_source_still_registers(self):
        """An older FSM state, left over from before the column existed."""
        register, _ = await self._finish(start_source=None)

        self.assertIsNone(register.await_args.kwargs["start_source"])


class FailureIsolationTests(IsolatedAsyncioTestCase):
    """A counter must never cost a sign-up."""

    async def test_a_broken_recorder_does_not_stop_the_menu(self):
        from app.bot.services.start_tracking import record_start

        with patch(
            "app.bot.services.start_tracking.AsyncSessionLocal",
            side_effect=RuntimeError("baza yo'q"),
        ):
            source = await record_start(
                telegram_id=500, payload="tg_kanal1", is_new_user=True
            )

        # The label still comes back, so the registration that follows is
        # attributed even though the press itself went uncounted.
        self.assertEqual(source, "tg_kanal1")

    async def test_a_broken_backfill_is_swallowed(self):
        from app.bot.services.start_tracking import attach_user_to_hits

        with patch(
            "app.bot.services.start_tracking.AsyncSessionLocal",
            side_effect=RuntimeError("baza yo'q"),
        ):
            await attach_user_to_hits(telegram_id=500, user_id=42)
