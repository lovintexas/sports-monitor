"""Adaptive polling policy for Sports Monitor."""

import time

POLL_OFFSEASON = 43200
POLL_DISTANT = 3600
POLL_TODAY = 900
POLL_APPROACHING = 300
POLL_IMMINENT = 30
POLL_LIVE = 30
POLL_ERROR = 60
POLL_UNCONFIRMED = 3600


def get_poll_interval(schedule, now=None):
    if now is None:
        now = time.time()

    if not schedule:
        return POLL_ERROR

    if schedule.get("live_game"):
        return POLL_LIVE

    game = schedule.get("next_game")

    if not game:
        return POLL_OFFSEASON

    timestamp = game.get("timestamp")

    if not timestamp or not game.get("time_valid"):
        return POLL_UNCONFIRMED

    remaining = timestamp - now

    if remaining <= 300:
        return POLL_IMMINENT

    if remaining <= 3600:
        return max(1, min(POLL_APPROACHING, remaining - 300))

    if remaining <= 86400:
        return max(1, min(POLL_TODAY, remaining - 3600))

    return max(1, min(POLL_DISTANT, remaining - 86400))


def minutes_until_game(schedule, now=None):
    if now is None:
        now = time.time()

    game = (schedule or {}).get("next_game")

    if not game:
        return None

    timestamp = game.get("timestamp")

    if not timestamp or not game.get("time_valid"):
        return None

    return max(0, int((timestamp - now) // 60))
