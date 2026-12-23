"""The live side of Bellashuv: the queues, the clocks and the two sockets.

Kept in this process, like every other WebSocket registry here: the API runs
one worker (see docker-compose.yml). What must survive a restart — the duel,
its questions and every answer — is in Postgres; a restart costs the matches
being played, which ``DuelStore.close_stale`` then scores from what was saved.
"""

import asyncio
import logging
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable, Protocol

from app.core.config import settings
from app.models.duel import DuelEndReason
from app.services.duel import bots, rules
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)

#: At most this many other players' cards are shown to someone in a queue.
QUEUE_CARDS = 8


class Socket(Protocol):
    async def send_json(self, data: Any) -> None: ...

    async def close(self, code: int = 1000, reason: str | None = None) -> None: ...


@dataclass
class Player:
    user_id: int
    progress: rules.Progress = field(default_factory=rules.Progress)
    offline_since: datetime | None = None
    reacted_at: datetime | None = None

    @property
    def done(self) -> bool:
        return self.progress.answered >= settings.DUEL_QUESTIONS


@dataclass
class LiveDuel:
    id: int
    subject: str
    a: Player
    b: Player
    questions: list[dict]
    keys: dict[int, str]
    starts_at: datetime
    ends_at: datetime
    cards: dict[int, dict]
    head_to_head: tuple[int, int]
    started: bool = False
    over: bool = False
    tasks: list[asyncio.Task] = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def player(self, user_id: int) -> Player:
        return self.a if self.a.user_id == user_id else self.b

    def other(self, user_id: int) -> Player:
        return self.b if self.a.user_id == user_id else self.a


def _iso(at: datetime) -> str:
    return at.isoformat()


class DuelHub:
    """One per process. Every public method is called from a socket handler."""

    def __init__(self, store, clock: Callable[[], datetime] = utc_now, rng: random.Random | None = None,
                 bot_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep):
        self.store = store
        self.clock = clock
        self.rng = rng or random.Random()
        #: How a bot waits, for the 70 s alone and between its answers; tests skip it.
        self.bot_sleep = bot_sleep
        self.sockets: dict[int, Socket] = {}
        self.queues: dict[str, list[int]] = defaultdict(list)
        self.queued_subject: dict[int, str] = {}
        #: Each queued player's card, shown to the others in the queue.
        self.queue_cards: dict[int, dict] = {}
        #: When each subject's next pick runs, and the task that runs it.
        self.pick_at: dict[str, datetime] = {}
        self.pick_tasks: dict[str, asyncio.Task] = {}
        #: When each queued player joined, and the task that gives them a bot.
        self.queued_at: dict[int, datetime] = {}
        self.bot_tasks: dict[int, asyncio.Task] = {}
        #: The stand-in accounts, loaded (and created if missing) on first need.
        self._bots: list[int] | None = None
        #: Bots on show in someone's queue list, by the player who sees them.
        self.bots_shown: dict[int, int] = {}
        self.duels: dict[int, LiveDuel] = {}
        self.duel_of: dict[int, int] = {}
        self._match_lock = asyncio.Lock()
        self._stale_checked = False

    # -- what the REST side reads -------------------------------------------
    def waiting(self, subject: str | None = None) -> int:
        """People waiting in one queue, or in all of them."""
        if subject is not None:
            return len(self.queues.get(subject, []))
        return sum(len(q) for q in self.queues.values())

    # -- sending ------------------------------------------------------------
    async def send(self, user_id: int, event: str, data: dict | None = None) -> None:
        socket = self.sockets.get(user_id)
        if socket is None:
            return
        try:
            await socket.send_json({"event": event, "data": data or {}})
        except Exception:
            logger.info("duel: could not reach user %s", user_id)

    async def error(self, user_id: int, code: str, message: str) -> None:
        await self.send(user_id, "error", {"code": code, "message": message})

    # -- connecting ---------------------------------------------------------
    async def connect(self, user_id: int, socket: Socket) -> None:
        """Registers the socket, replacing an older one, and restores a duel in play."""
        if not self._stale_checked:
            self._stale_checked = True
            try:
                await self.store.close_stale(self.clock())
            except Exception:
                logger.exception("duel: could not close stale duels")
        old = self.sockets.get(user_id)
        self.sockets[user_id] = socket
        if old is not None and old is not socket:
            try:
                await old.close(code=4000, reason="Opened elsewhere")
            except Exception:
                pass
        duel = self.duels.get(self.duel_of.get(user_id, 0))
        snapshot = None
        if duel is not None and not duel.over:
            me = duel.player(user_id)
            was_away = me.offline_since is not None
            me.offline_since = None
            snapshot = self._snapshot(duel, user_id)
            if was_away:
                await self.send(duel.other(user_id).user_id, "duel:opponent_returned", {"duel_id": duel.id})
        await self.send(user_id, "connection:ready", {"active_duel": snapshot})

    async def disconnect(self, user_id: int, socket: Socket) -> None:
        """Forgets the socket. A queue place is dropped; a duel waits for a return."""
        if self.sockets.get(user_id) is not socket:
            return
        self.sockets.pop(user_id, None)
        await self._after_leave(self._leave_queue(user_id))
        duel = self.duels.get(self.duel_of.get(user_id, 0))
        if duel is None or duel.over:
            return
        if not duel.started:
            await self._cancel(duel, left=user_id)
            return
        duel.player(user_id).offline_since = self.clock()
        other = duel.other(user_id)
        await self.send(other.user_id, "duel:opponent_left",
                        {"duel_id": duel.id, "grace_seconds": settings.DUEL_RECONNECT_GRACE_SEC})
        duel.tasks.append(asyncio.create_task(self._grace(duel, user_id)))

    # -- the queue ----------------------------------------------------------
    def _leave_queue(self, user_id: int) -> str | None:
        """Drops the player's queue place; returns the subject they left."""
        subject = self.queued_subject.pop(user_id, None)
        self.queue_cards.pop(user_id, None)
        self.queued_at.pop(user_id, None)
        task = self.bot_tasks.pop(user_id, None)
        if task is not None and task is not asyncio.current_task():
            task.cancel()
        if subject is not None and user_id in self.queues[subject]:
            self.queues[subject].remove(user_id)
        return subject

    async def _after_leave(self, subject: str | None) -> None:
        """Calls the pick off when fewer than two are left, and tells the rest."""
        if subject is None:
            return
        if len(self.queues[subject]) < 2:
            self._cancel_pick(subject)
        await self._announce_queue(subject)

    async def leave_queue(self, user_id: int) -> None:
        subject = self._leave_queue(user_id)
        await self.send(user_id, "queue:left", {})
        await self._after_leave(subject)

    def _queue_view(self, subject: str, user_id: int) -> dict:
        """The queue as one member sees it: the others' cards and when the pick runs."""
        pick_at = self.pick_at.get(subject)
        return {
            "subject": subject,
            "waiting": len(self.queues[subject]),
            "candidates": [self.queue_cards[uid] for uid in self.queues[subject]
                           if uid != user_id and uid in self.queue_cards][:QUEUE_CARDS],
            "pick_at": _iso(pick_at) if pick_at else None,
            "server_time": _iso(self.clock()),
        }

    async def _announce_queue(self, subject: str) -> None:
        for uid in list(self.queues[subject]):
            await self.send(uid, "queue:waiting", self._queue_view(subject, uid))

    async def join_queue(self, user_id: int, subject_name: str) -> None:
        """Puts the player in a subject's queue; the pairs are picked a moment later.

        Everybody in the queue sees the others first. Once two are there the pick
        is set for ``DUEL_PICK_SEC`` later, and whoever else joins before it
        takes part in the same pick.
        """
        subject = rules.subject_key(subject_name)
        if not subject:
            await self.error(user_id, "bad_subject", "Fan tanlanmagan.")
            return
        if user_id in self.duel_of:
            await self.error(user_id, "in_duel", "Siz allaqachon bellashuvdasiz.")
            return
        if await self.store.pool_size(subject) < settings.DUEL_QUESTIONS:
            await self.error(user_id, "not_enough_questions", "Bu fanda bellashuv uchun savollar yetarli emas.")
            return
        async with self._match_lock:
            left = self._leave_queue(user_id)
            if left is not None and left != subject:
                await self._after_leave(left)
            cards = await self.store.player_cards([user_id])
            self.queue_cards[user_id] = cards.get(user_id, {"user_id": user_id})
            self.queues[subject].append(user_id)
            self.queued_subject[user_id] = subject
            self.queued_at[user_id] = self.clock()
            self.bot_tasks[user_id] = asyncio.create_task(self._bot_fallback(user_id))
            if len(self.queues[subject]) >= 2 and subject not in self.pick_at:
                self._schedule_pick(subject)
            await self.send(user_id, "queue:joined", self._queue_view(subject, user_id))
            for uid in list(self.queues[subject]):
                if uid != user_id:
                    await self.send(uid, "queue:waiting", self._queue_view(subject, uid))

    def _schedule_pick(self, subject: str) -> None:
        at = self.clock() + timedelta(seconds=settings.DUEL_PICK_SEC)
        self.pick_at[subject] = at
        self.pick_tasks[subject] = asyncio.create_task(self._pick(subject, at))

    def _cancel_pick(self, subject: str) -> None:
        self.pick_at.pop(subject, None)
        task = self.pick_tasks.pop(subject, None)
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    async def _pick(self, subject: str, at: datetime) -> None:
        """Pairs the queue, longest-waiting first, each with their best opponent."""
        try:
            await self._sleep_until(at)
            async with self._match_lock:
                self.pick_at.pop(subject, None)
                self.pick_tasks.pop(subject, None)
                queue = [uid for uid in self.queues[subject] if uid in self.sockets]
                while len(queue) >= 2:
                    first = queue.pop(0)
                    pairs = await self._pair_counts(first, queue)
                    opponent = rules.choose_opponent(queue, pairs, settings.DUEL_SAME_PAIR_LIMIT)
                    queue.remove(opponent)
                    self._leave_queue(first)
                    self._leave_queue(opponent)
                    await self._match(subject, first, opponent)
                if self.queues[subject]:
                    await self._announce_queue(subject)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("duel: the pick in %s failed", subject)

    # -- the stand-in opponent ---------------------------------------------
    async def _bot_fallback(self, user_id: int) -> None:
        """After ``DUEL_BOT_AFTER_SEC`` alone in a queue, matches the player with a bot.

        A pick about to pair the queue goes first; whoever it leaves alone
        meets a bot straight after.
        """
        try:
            joined = self.queued_at.get(user_id)
            if joined is None:
                return
            due = joined + timedelta(seconds=settings.DUEL_BOT_AFTER_SEC)
            await self.bot_sleep(max(0.0, (due - self.clock()).total_seconds()))
            bot_id: int | None = None
            while True:
                async with self._match_lock:
                    subject = self.queued_subject.get(user_id)
                    if subject is None or user_id not in self.sockets:
                        return
                    if subject in self.pick_at:
                        bot_id = None
                    elif bot_id is None:
                        # Arrives the way a person does: a card in the list,
                        # then the pick a few seconds later.
                        bot_id = await self._choose_bot(user_id)
                        if bot_id is None:
                            return
                        self.bots_shown[bot_id] = user_id
                        await self._show_bot(subject, user_id, bot_id)
                    elif bot_id not in self.duel_of:
                        self._leave_queue(user_id)
                        await self._match(subject, user_id, bot_id, bot_id=bot_id)
                        await self._after_leave(subject)
                        return
                    else:
                        bot_id = None
                await self.bot_sleep(settings.DUEL_PICK_SEC if bot_id is not None else 1)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("duel: could not give user %s a bot", user_id)
        finally:
            for bot, viewer in list(self.bots_shown.items()):
                if viewer == user_id:
                    self.bots_shown.pop(bot, None)
            if self.bot_tasks.get(user_id) is asyncio.current_task():
                self.bot_tasks.pop(user_id, None)

    async def _show_bot(self, subject: str, user_id: int, bot_id: int) -> None:
        """Shows the bot in the player's queue list with the pick's countdown."""
        card = (await self.store.player_cards([bot_id])).get(bot_id, {"user_id": bot_id})
        view = self._queue_view(subject, user_id)
        view["candidates"] = [card] + view["candidates"]
        view["waiting"] += 1
        view["pick_at"] = _iso(self.clock() + timedelta(seconds=settings.DUEL_PICK_SEC))
        await self.send(user_id, "queue:waiting", view)

    async def _choose_bot(self, user_id: int) -> int | None:
        """A free bot the player has not just met, else any free one."""
        if self._bots is None:
            self._bots = await self.store.bot_ids(settings.DUEL_BOTS)
        free = [b for b in self._bots if b not in self.duel_of and b not in self.bots_shown]
        if not free:
            return None
        recent = set(await self.store.recent_opponents(user_id, 6))
        fresh = [b for b in free if b not in recent]
        return self.rng.choice(fresh or free)

    async def _play_bot(self, duel: LiveDuel, bot_id: int) -> None:
        """Answers the bot's side in order, at a pupil's pace, about as well as the student."""
        try:
            student = duel.other(bot_id)
            answered, right, pace = await self.store.answer_profile(student.user_id)
            style = bots.style_for(right / answered if answered else None, pace, answered, self.rng)
            await self._sleep_until(duel.starts_at)
            me = duel.player(bot_id)
            last: bool | None = None
            count = len(duel.questions)
            for position in range(1, count + 1):
                if duel.over:
                    return
                question = duel.questions[position - 1]
                left = (duel.ends_at - self.clock()).total_seconds()
                delay = bots.answer_delay(question, style, self.rng)
                delay = bots.fit_to_clock(bots.hurry(delay, student.done), left, count - position + 1)
                await self.bot_sleep(delay)
                if duel.over:
                    return
                key = duel.keys[question["id"]]
                chance = bots.chance_right(style, last, me.progress.score - student.progress.score)
                option = bots.pick_option([o["label"] for o in question["options"]], key,
                                          self.rng.random() < chance, self.rng)
                await self.answer(bot_id, duel.id, position, option)
                last = option == key
                sticker = bots.reaction(me.progress.streak, last, me.done, self.rng)
                if sticker:
                    await self.react(bot_id, duel.id, sticker)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("duel: the bot in duel %s stopped", duel.id)

    async def _pair_counts(self, user_id: int, waiting: list[int]) -> dict[int, int]:
        """How many of the player's latest duels in a row were against each waiting player."""
        if not waiting:
            return {}
        recent = await self.store.recent_opponents(user_id, settings.DUEL_SAME_PAIR_LIMIT)
        counts: dict[int, int] = {}
        if recent:
            first = recent[0]
            run = 0
            for uid in recent:
                if uid != first:
                    break
                run += 1
            counts[first] = run
        return counts

    async def _match(self, subject: str, a_id: int, b_id: int, bot_id: int | None = None) -> None:
        now = self.clock()
        starts_at = now + timedelta(seconds=settings.DUEL_COUNTDOWN_SEC)
        ends_at = starts_at + timedelta(seconds=settings.DUEL_SECONDS)
        started = await self.store.start(subject, a_id, b_id, starts_at, ends_at)
        if started is None:
            for uid in (a_id, b_id):
                await self.error(uid, "not_enough_questions", "Bu fanda bellashuv uchun savollar yetarli emas.")
            return
        cards = await self.store.player_cards([a_id, b_id])
        h2h = await self.store.head_to_head(a_id, b_id)
        duel = LiveDuel(id=started.id, subject=subject, a=Player(a_id), b=Player(b_id), questions=started.questions,
                        keys=started.keys, starts_at=starts_at, ends_at=ends_at, cards=cards, head_to_head=h2h)
        self.duels[duel.id] = duel
        self.duel_of[a_id] = duel.id
        self.duel_of[b_id] = duel.id
        for uid in (a_id, b_id):
            await self.send(uid, "duel:matched", self._intro(duel, uid))
        duel.tasks.append(asyncio.create_task(self._run(duel)))
        if bot_id is not None:
            duel.tasks.append(asyncio.create_task(self._play_bot(duel, bot_id)))

    def _intro(self, duel: LiveDuel, user_id: int) -> dict:
        other = duel.other(user_id).user_id
        mine, theirs = duel.head_to_head if duel.a.user_id == user_id else duel.head_to_head[::-1]
        return {
            "duel_id": duel.id,
            "subject": duel.subject,
            "question_count": len(duel.questions),
            "seconds": settings.DUEL_SECONDS,
            "starts_at": _iso(duel.starts_at),
            "ends_at": _iso(duel.ends_at),
            "server_time": _iso(self.clock()),
            "me": duel.cards.get(user_id),
            "opponent": duel.cards.get(other),
            "head_to_head": {"me": mine, "opponent": theirs},
        }

    def _snapshot(self, duel: LiveDuel, user_id: int) -> dict:
        """Everything a reconnecting player needs to pick up where they were."""
        me, other = duel.player(user_id), duel.other(user_id)
        data = self._intro(duel, user_id)
        data.update({
            "started": duel.started,
            "questions": duel.questions if duel.started else None,
            "my_results": me.progress.results,
            "my_score": me.progress.score,
            "my_streak": me.progress.streak,
            "opponent_results": other.progress.results,
            "opponent_score": other.progress.score,
            "opponent_online": other.offline_since is None,
        })
        return data

    # -- the clock ----------------------------------------------------------
    async def _sleep_until(self, at: datetime) -> None:
        delay = (at - self.clock()).total_seconds()
        if delay > 0:
            await asyncio.sleep(delay)

    async def _run(self, duel: LiveDuel) -> None:
        """Sends the questions when the countdown ends, and ends the duel on time."""
        try:
            await self._sleep_until(duel.starts_at)
            if duel.over:
                return
            duel.started = True
            for player in (duel.a, duel.b):
                await self.send(player.user_id, "duel:started",
                                {"duel_id": duel.id, "ends_at": _iso(duel.ends_at), "questions": duel.questions})
            await self._sleep_until(duel.ends_at)
            await self._finish(duel, DuelEndReason.timeout)
        except asyncio.CancelledError:
            pass

    async def _grace(self, duel: LiveDuel, user_id: int) -> None:
        """After the grace period, a player who already finished need not wait."""
        try:
            await asyncio.sleep(settings.DUEL_RECONNECT_GRACE_SEC)
            away = duel.player(user_id)
            if not duel.over and away.offline_since is not None and duel.other(user_id).done:
                await self._finish(duel, DuelEndReason.abandoned)
        except asyncio.CancelledError:
            pass

    def _away_too_long(self, player: Player) -> bool:
        if player.offline_since is None:
            return False
        return (self.clock() - player.offline_since).total_seconds() >= settings.DUEL_RECONNECT_GRACE_SEC

    # -- playing ------------------------------------------------------------
    async def answer(self, user_id: int, duel_id: int, position: int, option: str) -> None:
        """Scores one answer. Questions go strictly in order: no skipping, no going back."""
        duel = self.duels.get(duel_id)
        if duel is None or self.duel_of.get(user_id) != duel_id:
            await self.error(user_id, "no_duel", "Bellashuv topilmadi.")
            return
        async with duel.lock:
            now = self.clock()
            if duel.over or not duel.started or now >= duel.ends_at:
                await self.error(user_id, "not_running", "Bellashuv hozir davom etmayapti.")
                return
            me = duel.player(user_id)
            if position != me.progress.answered + 1 or position > len(duel.questions):
                await self.error(user_id, "wrong_position", "Savol tartibi buzildi.")
                return
            question = duel.questions[position - 1]
            labels = {o["label"] for o in question["options"]}
            option = (option or "").strip().upper()
            if option not in labels:
                await self.error(user_id, "bad_option", "Bunday variant yo‘q.")
                return
            key = duel.keys[question["id"]]
            correct = option == key
            me.progress.record(correct, now)
            await self.store.answer(duel.id, user_id, question["id"], position, option, correct, now)
            await self.send(user_id, "duel:answer_result", {
                "duel_id": duel.id, "position": position, "selected": option, "correct_option": key,
                "is_correct": correct, "score": me.progress.score, "streak": me.progress.streak,
                "done": me.done,
            })
            other = duel.other(user_id)
            # The opponent learns right or wrong, never which option.
            await self.send(other.user_id, "duel:progress", {
                "duel_id": duel.id, "user_id": user_id, "position": position, "is_correct": correct,
                "score": me.progress.score, "streak": me.progress.streak, "done": me.done,
            })
            if me.done and other.done:
                await self._finish(duel, DuelEndReason.completed, locked=True)
            elif me.done and self._away_too_long(other):
                await self._finish(duel, DuelEndReason.abandoned, locked=True)

    async def react(self, user_id: int, duel_id: int, kind: str) -> None:
        """Forwards a sticker to the opponent, at most one per cooldown."""
        duel = self.duels.get(duel_id)
        if duel is None or self.duel_of.get(user_id) != duel_id or duel.over or kind not in rules.REACTIONS:
            return
        me = duel.player(user_id)
        now = self.clock()
        if me.reacted_at and (now - me.reacted_at).total_seconds() < settings.DUEL_REACTION_COOLDOWN_SEC:
            return
        me.reacted_at = now
        await self.send(duel.other(user_id).user_id, "duel:reaction",
                        {"duel_id": duel.id, "user_id": user_id, "kind": kind})

    # -- ending -------------------------------------------------------------
    async def _cancel(self, duel: LiveDuel, left: int) -> None:
        duel.over = True
        self._release(duel, cancel_tasks=True)
        await self.store.cancel(duel.id, self.clock())
        await self.send(duel.other(left).user_id, "duel:cancelled", {"duel_id": duel.id, "reason": "opponent_left"})

    async def _finish(self, duel: LiveDuel, reason: DuelEndReason, locked: bool = False) -> None:
        if duel.over:
            return
        if not locked:
            async with duel.lock:
                return await self._finish(duel, reason, locked=True)
        duel.over = True
        now = self.clock()
        a, b = duel.a.progress, duel.b.progress
        winner_id = rules.winner(duel.a.user_id, a, duel.b.user_id, b)
        await self.store.finish(duel.id, reason, winner_id, a, b, now)
        h2h_a, h2h_b = await self.store.head_to_head(duel.a.user_id, duel.b.user_id)
        for player, other, mine, theirs in ((duel.a, duel.b, h2h_a, h2h_b), (duel.b, duel.a, h2h_b, h2h_a)):
            previous_best = await self.store.best_streak(player.user_id, duel.id)
            await self.send(player.user_id, "duel:finished", {
                "duel_id": duel.id,
                "reason": reason.value,
                "winner_id": winner_id,
                "result": "draw" if winner_id is None else ("win" if winner_id == player.user_id else "loss"),
                "my_score": player.progress.score,
                "opponent_score": other.progress.score,
                "my_best_streak": player.progress.best_streak,
                "new_record": player.progress.best_streak > previous_best,
                "head_to_head": {"me": mine, "opponent": theirs},
            })
        self._release(duel, cancel_tasks=True)

    def _release(self, duel: LiveDuel, cancel_tasks: bool) -> None:
        for uid in (duel.a.user_id, duel.b.user_id):
            if self.duel_of.get(uid) == duel.id:
                self.duel_of.pop(uid, None)
        self.duels.pop(duel.id, None)
        if cancel_tasks:
            current = asyncio.current_task()
            for task in duel.tasks:
                if task is not current:
                    task.cancel()
