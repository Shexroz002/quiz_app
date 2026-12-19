import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException

from app.models.duel import DuelEndReason, DuelStatus
from app.services.duel import rules
from app.services.duel.hub import DuelHub
from app.services.duel.store import StartedDuel

T0 = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


class FakeSocket:
    def __init__(self):
        self.sent: list[dict] = []
        self.closed = False

    async def send_json(self, data):
        self.sent.append(data)

    async def close(self, code=1000, reason=None):
        self.closed = True

    def events(self, name):
        return [m["data"] for m in self.sent if m["event"] == name]


QUESTIONS = 3


class FakeStore:
    """The hub's database, in memory."""

    def __init__(self, pool=50):
        self.pool = pool
        self.answers = []
        self.finished = []
        self.cancelled = []
        self.recent: dict[int, list[int]] = {}

    async def close_stale(self, now):
        return 0

    async def pool_size(self, subject):
        return self.pool

    async def recent_opponents(self, user_id, limit):
        return self.recent.get(user_id, [])[:limit]

    async def start(self, subject, a_id, b_id, starts_at, ends_at):
        if self.pool < QUESTIONS:
            return None
        questions = [
            {"id": 100 + i, "text": f"Savol {i}", "table_markdown": None, "images": [],
             "options": [{"label": l, "text": l.lower()} for l in "ABCD"]}
            for i in range(QUESTIONS)
        ]
        return StartedDuel(id=7, questions=questions, keys={100 + i: "B" for i in range(QUESTIONS)})

    async def player_cards(self, ids):
        return {i: {"user_id": i, "first_name": f"U{i}"} for i in ids}

    async def head_to_head(self, a_id, b_id):
        return (1, 0)

    async def answer(self, *args):
        self.answers.append(args)

    async def finish(self, duel_id, reason, winner_id, a, b, at):
        self.finished.append((duel_id, reason, winner_id, a.score, b.score))

    async def cancel(self, duel_id, at):
        self.cancelled.append(duel_id)

    async def best_streak(self, user_id, exclude_duel_id):
        return 1


async def settle():
    """Lets the hub's background tasks (the pick, the countdown) run."""
    for _ in range(10):
        await asyncio.sleep(0)


def _settings(**over):
    values = dict(DUEL_QUESTIONS=QUESTIONS, DUEL_SECONDS=600, DUEL_COUNTDOWN_SEC=0, DUEL_PICK_SEC=0,
                  DUEL_RECONNECT_GRACE_SEC=60,
                  DUEL_REACTION_COOLDOWN_SEC=10, DUEL_SAME_PAIR_LIMIT=3)
    values.update(over)
    return patch.multiple("app.services.duel.hub.settings", **values)


class RulesTests(TestCase):
    def test_more_correct_answers_win(self):
        a, b = rules.Progress(), rules.Progress()
        a.record(True, T0)
        b.record(False, T0)
        self.assertEqual(rules.winner(1, a, 2, b), 1)

    def test_a_tie_goes_to_whoever_reached_the_score_first(self):
        a, b = rules.Progress(), rules.Progress()
        a.record(True, T0 + timedelta(seconds=5))
        b.record(True, T0 + timedelta(seconds=3))
        self.assertEqual(rules.winner(1, a, 2, b), 2)

    def test_nobody_wins_a_nil_draw(self):
        self.assertIsNone(rules.winner(1, rules.Progress(), 2, rules.Progress()))

    def test_streaks(self):
        p = rules.Progress()
        for correct in (True, True, False, True, True, True):
            p.record(correct, T0)
        self.assertEqual((p.score, p.streak, p.best_streak), (5, 3, 3))

    def test_progress_is_rebuilt_in_position_order(self):
        p = rules.progress_from([(2, True, T0 + timedelta(seconds=2)), (1, False, T0)])
        self.assertEqual(p.results, [False, True])

    def test_the_same_pair_is_avoided_only_while_somebody_else_waits(self):
        self.assertEqual(rules.choose_opponent([5, 6], {5: 3}, 3), 6)
        self.assertEqual(rules.choose_opponent([5], {5: 3}, 3), 5)
        self.assertIsNone(rules.choose_opponent([], {}, 3))

    def test_subject_keys_ignore_case_and_spaces(self):
        self.assertEqual(rules.subject_key("  Matematika "), "matematika")


class HubTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.patch = _settings()
        self.patch.start()
        self.clock = Clock()
        self.store = FakeStore()
        self.hub = DuelHub(self.store, clock=self.clock)
        self.a, self.b = FakeSocket(), FakeSocket()
        await self.hub.connect(1, self.a)
        await self.hub.connect(2, self.b)

    async def asyncTearDown(self):
        for task in list(self.hub.pick_tasks.values()):
            task.cancel()
        for duel in list(self.hub.duels.values()):
            for task in duel.tasks:
                task.cancel()
        self.patch.stop()

    async def _matched(self):
        await self.hub.join_queue(1, "Matematika")
        await self.hub.join_queue(2, "matematika ")
        await settle()
        return self.hub.duels[7]

    async def test_two_players_in_one_queue_are_matched(self):
        await self.hub.join_queue(1, "Matematika")
        self.assertEqual(self.a.events("queue:joined")[0]["waiting"], 1)
        self.assertEqual(self.hub.waiting("matematika"), 1)
        await self._matched()
        intro = self.a.events("duel:matched")[0]
        self.assertEqual(intro["opponent"]["user_id"], 2)
        self.assertEqual(intro["head_to_head"], {"me": 1, "opponent": 0})
        self.assertEqual(self.b.events("duel:matched")[0]["head_to_head"], {"me": 0, "opponent": 1})
        self.assertEqual(self.hub.waiting(), 0)

    async def test_questions_arrive_without_their_keys(self):
        await self._matched()
        started = self.a.events("duel:started")[0]
        self.assertEqual(len(started["questions"]), QUESTIONS)
        self.assertNotIn("is_correct", str(started))
        self.assertNotIn("correct", str(started))

    async def test_the_opponent_learns_right_or_wrong_but_never_the_option(self):
        await self._matched()
        await self.hub.answer(1, 7, 1, "b")
        mine = self.a.events("duel:answer_result")[0]
        self.assertEqual((mine["is_correct"], mine["correct_option"], mine["score"]), (True, "B", 1))
        theirs = self.b.events("duel:progress")[0]
        self.assertEqual((theirs["position"], theirs["is_correct"], theirs["score"]), (1, True, 1))
        self.assertNotIn("selected", theirs)
        self.assertNotIn("correct_option", theirs)
        self.assertEqual(len(self.store.answers), 1)

    async def test_questions_go_strictly_in_order(self):
        await self._matched()
        await self.hub.answer(1, 7, 2, "B")
        self.assertEqual(self.a.events("error")[-1]["code"], "wrong_position")
        await self.hub.answer(1, 7, 1, "E")
        self.assertEqual(self.a.events("error")[-1]["code"], "bad_option")
        await self.hub.answer(1, 7, 1, "A")
        await self.hub.answer(1, 7, 1, "B")
        self.assertEqual(self.a.events("error")[-1]["code"], "wrong_position")

    async def test_no_answers_before_the_countdown_ends(self):
        with _settings(DUEL_COUNTDOWN_SEC=60):
            await self.hub.join_queue(1, "Matematika")
            await self.hub.join_queue(2, "Matematika")
            await settle()
            await self.hub.answer(1, 7, 1, "B")
        self.assertEqual(self.a.events("error")[-1]["code"], "not_running")

    async def test_the_duel_ends_when_both_have_answered_everything(self):
        await self._matched()
        for position in range(1, QUESTIONS + 1):
            self.clock.now += timedelta(seconds=5)
            await self.hub.answer(1, 7, position, "B")
            await self.hub.answer(2, 7, position, "A" if position == 1 else "B")
        self.assertEqual(self.store.finished, [(7, DuelEndReason.completed, 1, 3, 2)])
        mine = self.a.events("duel:finished")[0]
        self.assertEqual((mine["result"], mine["my_score"], mine["opponent_score"]), ("win", 3, 2))
        self.assertTrue(mine["new_record"])
        self.assertEqual(self.b.events("duel:finished")[0]["result"], "loss")
        self.assertEqual(self.hub.duels, {})
        self.assertEqual(self.hub.duel_of, {})

    async def test_leaving_during_the_countdown_cancels_for_nobody(self):
        with _settings(DUEL_COUNTDOWN_SEC=60):
            await self.hub.join_queue(1, "Matematika")
            await self.hub.join_queue(2, "Matematika")
            await settle()
            await self.hub.disconnect(2, self.b)
        self.assertEqual(self.store.cancelled, [7])
        self.assertEqual(self.a.events("duel:cancelled")[0]["reason"], "opponent_left")
        self.assertEqual(self.hub.duel_of, {})

    async def test_a_player_who_finished_need_not_wait_for_one_who_left(self):
        await self._matched()
        await self.hub.disconnect(2, self.b)
        self.assertEqual(self.a.events("duel:opponent_left")[0]["grace_seconds"], 60)
        self.clock.now += timedelta(seconds=61)
        for position in range(1, QUESTIONS + 1):
            await self.hub.answer(1, 7, position, "B")
        self.assertEqual(self.store.finished[0][1:3], (DuelEndReason.abandoned, 1))

    async def test_a_returning_player_gets_the_duel_back(self):
        await self._matched()
        await self.hub.answer(2, 7, 1, "A")
        await self.hub.disconnect(2, self.b)
        again = FakeSocket()
        await self.hub.connect(2, again)
        snapshot = again.events("connection:ready")[0]["active_duel"]
        self.assertEqual((snapshot["duel_id"], snapshot["my_results"]), (7, [False]))
        self.assertEqual(len(snapshot["questions"]), QUESTIONS)
        self.assertEqual(len(self.a.events("duel:opponent_returned")), 1)

    async def test_a_second_socket_replaces_the_first(self):
        newer = FakeSocket()
        await self.hub.connect(1, newer)
        self.assertTrue(self.a.closed)
        await self.hub.disconnect(1, self.a)
        self.assertIs(self.hub.sockets[1], newer)

    async def test_a_subject_without_enough_questions_is_refused(self):
        self.store.pool = QUESTIONS - 1
        await self.hub.join_queue(1, "Tarix")
        self.assertEqual(self.a.events("error")[0]["code"], "not_enough_questions")
        self.assertEqual(self.hub.waiting(), 0)

    async def test_reactions_are_rate_limited_and_checked(self):
        await self._matched()
        await self.hub.react(1, 7, "fire")
        await self.hub.react(1, 7, "fire")
        await self.hub.react(1, 7, "anything")
        self.assertEqual(len(self.b.events("duel:reaction")), 1)
        self.clock.now += timedelta(seconds=11)
        await self.hub.react(1, 7, "clap")
        self.assertEqual(len(self.b.events("duel:reaction")), 2)

    async def test_the_same_pair_is_not_forced_while_another_player_waits(self):
        third = FakeSocket()
        await self.hub.connect(3, third)
        self.store.recent[1] = [2, 2, 2]
        for uid in (1, 2, 3):
            await self.hub.join_queue(uid, "Matematika")
        await settle()
        self.assertEqual(self.a.events("duel:matched")[0]["opponent"]["user_id"], 3)
        self.assertEqual(self.b.events("duel:matched"), [])
        self.assertEqual(self.b.events("queue:waiting")[-1]["candidates"], [])

    async def test_the_queue_is_shown_before_the_pick(self):
        with _settings(DUEL_PICK_SEC=5):
            await self.hub.join_queue(1, "Matematika")
            joined = self.a.events("queue:joined")[0]
            self.assertEqual((joined["candidates"], joined["pick_at"]), ([], None))
            await self.hub.join_queue(2, "Matematika")
            await settle()
            self.assertEqual(self.a.events("duel:matched"), [], "nobody is paired before the pick")
            seen_by_1 = self.a.events("queue:waiting")[-1]
            seen_by_2 = self.b.events("queue:joined")[0]
            self.assertEqual([c["user_id"] for c in seen_by_1["candidates"]], [2])
            self.assertEqual([c["user_id"] for c in seen_by_2["candidates"]], [1])
            self.assertEqual(seen_by_2["pick_at"], (T0 + timedelta(seconds=5)).isoformat())
            self.assertEqual(seen_by_2["server_time"], T0.isoformat())

    async def test_the_pick_waits_its_seconds_then_pairs(self):
        with _settings(DUEL_PICK_SEC=5):
            await self.hub.join_queue(1, "Matematika")
            await self.hub.join_queue(2, "Matematika")
            with patch("app.services.duel.hub.asyncio.sleep", new=AsyncMock()) as slept:
                await self.hub.pick_tasks["matematika"]
            self.assertEqual(slept.await_args_list[0].args, (5.0,))
        self.assertEqual(self.a.events("duel:matched")[0]["opponent"]["user_id"], 2)
        self.assertEqual(self.hub.pick_at, {})

    async def test_the_pick_is_called_off_when_one_is_left(self):
        with _settings(DUEL_PICK_SEC=5):
            await self.hub.join_queue(1, "Matematika")
            await self.hub.join_queue(2, "Matematika")
            task = self.hub.pick_tasks["matematika"]
            await self.hub.leave_queue(2)
            await settle()
        self.assertTrue(task.cancelled())
        self.assertEqual(self.hub.pick_at, {})
        last = self.a.events("queue:waiting")[-1]
        self.assertEqual((last["waiting"], last["candidates"], last["pick_at"]), (1, [], None))
        await self.hub.disconnect(1, self.a)
        self.assertEqual(self.hub.waiting(), 0)
        self.assertEqual(self.hub.queue_cards, {})


class ServiceTests(IsolatedAsyncioTestCase):
    def _service(self, duel):
        from app.services.duel.service import DuelService
        service = DuelService(MagicMock())
        service.repo = MagicMock(get=AsyncMock(return_value=duel))
        return service

    async def test_a_duel_in_play_does_not_reveal_its_questions(self):
        duel = SimpleNamespace(id=7, player_a_id=1, player_b_id=2, status=DuelStatus.active)
        with self.assertRaises(HTTPException) as caught:
            await self._service(duel).detail(SimpleNamespace(id=1), 7)
        self.assertEqual(caught.exception.status_code, 409)

    async def test_only_the_two_players_may_open_a_duel(self):
        duel = SimpleNamespace(id=7, player_a_id=1, player_b_id=2, status=DuelStatus.finished)
        with self.assertRaises(HTTPException) as caught:
            await self._service(duel).detail(SimpleNamespace(id=3), 7)
        self.assertEqual(caught.exception.status_code, 404)
