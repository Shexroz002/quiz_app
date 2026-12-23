import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from app.models import NotificationActionType, NotificationType
from app.services.notification import push

ZONE = "Asia/Tashkent"  # UTC+5


def note(kind, **over):
    values = dict(id=9, type=kind, action_type=NotificationActionType.NONE, title="T", message="M", payload=None)
    values.update(over)
    return SimpleNamespace(**values)


def utc(hour, minute=0, day=23):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


class ContentTests(TestCase):
    def test_each_kind_reads_in_uzbek(self):
        self.assertEqual(push.content(note(NotificationType.TEST_INVITE, message="Ali sizni taklif qilmoqda."))[0],
                         "Musobaqaga taklif")
        self.assertEqual(push.content(note(NotificationType.FRIEND_REQUEST))[0], "Yangi do‘st")
        self.assertEqual(push.content(note(NotificationType.TEST_REMINDER, title="Xatolar banki",
                                           message="Bugun 4 ta savol takrorlashga tayyor.")),
                         ("Xatolar banki", "Bugun 4 ta savol takrorlashga tayyor."))

    def test_a_competition_result_is_reworded_from_its_payload(self):
        title, body = push.content(note(NotificationType.COMPETITION_RESULT, title="Competition result",
                                        payload={"quiz_title": "Kasrlar", "rank": 2, "score": 14,
                                                 "total_questions": 20}))
        self.assertEqual(title, "Musobaqa natijasi")
        self.assertEqual(body, "“Kasrlar” — 2-o‘rin, 14/20")

    def test_hidden_kinds_are_never_pushed(self):
        self.assertIsNone(push.content(note(NotificationType.ACHIEVEMENT)))
        self.assertIsNone(push.content(note(NotificationType.SYSTEM)))


class QuietHoursTests(TestCase):
    def test_daytime_goes_out_now(self):
        self.assertIsNone(push.send_at(utc(9), "22:00", "07:30", ZONE))  # 14:00 local

    def test_late_evening_waits_for_tomorrow_morning(self):
        at = push.send_at(utc(18), "22:00", "07:30", ZONE)  # 23:00 local
        self.assertEqual(at, datetime(2026, 12, 24, 2, 30, tzinfo=timezone.utc))

    def test_after_midnight_waits_for_this_morning(self):
        at = push.send_at(utc(21, day=23), "22:00", "07:30", ZONE)  # 02:00 local on the 24th
        self.assertEqual(at, datetime(2026, 12, 24, 2, 30, tzinfo=timezone.utc))

    def test_the_end_of_the_quiet_hours_is_already_open(self):
        self.assertIsNone(push.send_at(utc(2, 30), "22:00", "07:30", ZONE))  # 07:30 local


class DataTests(TestCase):
    def test_every_value_is_a_string_and_the_payload_survives(self):
        data = push.data_of(note(NotificationType.TEST_REMINDER, payload={"screen": "mistakes", "due": 4}))
        self.assertTrue(all(isinstance(v, str) for v in data.values()))
        self.assertEqual(json.loads(data["payload"]), {"screen": "mistakes", "due": 4})
        self.assertEqual(data["type"], "test_reminder")


class QueueTests(TestCase):
    def setUp(self):
        self.task = patch.object(push.send_push, "apply_async").start()
        self.addCleanup(patch.stopall)

    def _settings(self, **over):
        values = dict(FIREBASE_CREDENTIALS_FILE="/secrets/fcm.json", PUSH_QUIET_START="22:00",
                      PUSH_QUIET_END="07:30", APP_TIME_ZONE=ZONE)
        values.update(over)
        return patch.multiple(push.settings, **values)

    def test_without_firebase_nothing_is_queued(self):
        with self._settings(FIREBASE_CREDENTIALS_FILE=None):
            push.queue_push(note(NotificationType.FRIEND_REQUEST))
        self.task.assert_not_called()

    def test_by_day_it_goes_out_now(self):
        with self._settings(), patch.object(push, "utc_now", return_value=utc(9)):
            push.queue_push(note(NotificationType.FRIEND_REQUEST))
        self.task.assert_called_once_with(args=[9], eta=None)

    def test_at_night_a_reminder_waits_but_an_invitation_is_dropped(self):
        with self._settings(), patch.object(push, "utc_now", return_value=utc(18)):
            push.queue_push(note(NotificationType.TEST_REMINDER))
            push.queue_push(note(NotificationType.TEST_INVITE))
        self.assertEqual(self.task.call_count, 1)
        self.assertIsNotNone(self.task.call_args.kwargs["eta"])

    def test_a_broken_broker_never_breaks_the_notification(self):
        self.task.side_effect = RuntimeError("redis down")
        with self._settings(), patch.object(push, "utc_now", return_value=utc(9)):
            push.queue_push(note(NotificationType.FRIEND_REQUEST))
