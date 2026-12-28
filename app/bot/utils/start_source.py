"""Where a `/start` came from.

The bot already understood two kinds of deep link -- a room code and a private
challenge -- and threw every other payload away. That left no way to answer the
one question an ad budget depends on: which channel brought these people. This
module turns a raw `?start=` payload into a short label worth storing.

Telegram allows A-Z a-z 0-9 _ - and at most 64 characters in a start payload,
but the payload is typed by whoever built the link, so it is treated here as
untrusted input and validated rather than trusted to be well formed.
"""

import re

#: Telegram's own limit. A longer payload cannot reach us through a t.me link,
#: so one that does is malformed and is dropped rather than truncated.
MAX_PAYLOAD_LENGTH = 64

#: Telegram's documented character set for start payloads.
_ALLOWED = re.compile(r"\A[A-Za-z0-9_-]+\Z")

#: Room and challenge links carry a code that differs per room, so storing them
#: raw would scatter one source across thousands of rows. They are the sharing
#: loop rather than a campaign, so each collapses to a single bucket.
ROOM_SOURCE = "room"
CHALLENGE_SOURCE = "challenge"

#: What a `/start` with no payload at all is recorded as -- someone who opened
#: the bot directly, by search or by username.
DIRECT_SOURCE = "direct"


def normalize_start_source(payload: str | None) -> str:
    """The label a `/start` payload should be counted under.

    Returns `DIRECT_SOURCE` for no payload and for one Telegram could not have
    sent, so every `/start` lands in exactly one bucket and the totals add up.
    """
    if not payload:
        return DIRECT_SOURCE

    if len(payload) > MAX_PAYLOAD_LENGTH or not _ALLOWED.match(payload):
        return DIRECT_SOURCE

    if payload.startswith("room_"):
        return ROOM_SOURCE
    if payload.startswith("challenge_"):
        return CHALLENGE_SOURCE
    return payload


def is_campaign_source(source: str) -> bool:
    """Whether the label names a link someone handed out on purpose.

    The three built-in buckets are traffic the product makes for itself; only
    the rest answers "which channel did we pay for, and what did it return".
    """
    return source not in (DIRECT_SOURCE, ROOM_SOURCE, CHALLENGE_SOURCE)
