"""Core monitoring engine for Sports Monitor."""

import time
import logging
from datetime import datetime

from espn_api import ESPNClient
from espn_parser import parse_schedule, parse_game
from polling_policy import (
    get_poll_interval,
    minutes_until_game,
    POLL_ERROR,
)

LOGGER = logging.getLogger(__name__)


class SportsEngine:

    def __init__(self, api=None):
        self.api = api or ESPNClient()
        self.teams = {}
        self.scoreboards = {}
        self.scoreboard_cache_seconds = 25

    def add_team(self, league, team_id):
        key = (league, str(team_id))

        if key not in self.teams:
            self.teams[key] = {
                "league": league,
                "team_id": str(team_id),
                "schedule": None,
                "last_success": None,
                "last_attempt": None,
                "next_poll": 0,
                "online": None,
                "error": None,
            }

        return key

    def remove_team(self, league, team_id):
        self.teams.pop((league, str(team_id)), None)

    def get_scoreboard(self, league, dates):
        key = (league, dates)
        now = time.monotonic()
        cached = self.scoreboards.get(key)

        if cached and now - cached["time"] < self.scoreboard_cache_seconds:
            return cached["data"]

        data = self.api.get_scoreboard(league, dates=dates)

        self.scoreboards[key] = {
            "time": time.monotonic(),
            "data": data,
        }

        return data

    def refresh_schedule(self, team):
        raw = self.api.get_full_schedule(
            team["league"], team["team_id"]
        )

        previous = team.get("schedule") or {}
        completed = {
            g["event_id"]: g
            for g in previous.get("games", [])
            if g.get("completed")
        }

        schedule = parse_schedule(raw, team["team_id"], league=team["league"])

        games = {
            g["event_id"]: g
            for g in schedule["games"]
        }

        for event_id, game in completed.items():
            if event_id in games and not games[event_id]["completed"]:
                games[event_id] = game

        schedule["games"] = sorted(
            games.values(),
            key=lambda g: g["timestamp"] or 0,
        )

        finished = [
            g for g in schedule["games"] if g["completed"]
        ]

        live = [
            g for g in schedule["games"] if g["state"] == "in"
        ]

        upcoming = [
            g for g in schedule["games"]
            if g["state"] == "pre"
            and not g["completed"]
            and g["status"] not in (
                "STATUS_CANCELED",
                "STATUS_CANCELLED",
                "STATUS_POSTPONED",
            )
        ]

        schedule["previous_game"] = finished[-1] if finished else None
        schedule["live_game"] = live[0] if live else None
        schedule["next_game"] = upcoming[0] if upcoming else None
        schedule["current_game"] = (
            schedule["live_game"] or schedule["previous_game"]
        )

        team["schedule"] = schedule

        return schedule

    def refresh_game(self, team, game):
        league = team["league"]
        team_id = team["team_id"]
        event_id = game["event_id"]

        dates = datetime.fromtimestamp(
            game["timestamp"]
        ).strftime("%Y%m%d")

        scoreboard = self.get_scoreboard(league, dates)

        for event in scoreboard.get("events", []):
            if str(event.get("id")) == event_id:
                parsed = parse_game(event, team_id, league=league)

                if parsed:
                    if not parsed.get("broadcasts"):
                        for field in (
                            "broadcasts",
                            "broadcast_coverage",
                            "broadcast_network",
                        ):
                            parsed[field] = game.get(field)
                    return parsed

        # Individual game fallback.
        summary = self.api.get_game(league, event_id)
        header = summary.get("header") or {}

        event = {
            "id": event_id,
            "name": game.get("name", ""),
            "competitions": header.get("competitions", []),
        }

        parsed = parse_game(event, team_id, league=league)

        if parsed:
            if not parsed["timestamp"]:
                parsed["timestamp"] = game["timestamp"]
                parsed["time_valid"] = game["time_valid"]

            if not parsed.get("broadcasts"):
                for field in (
                    "broadcasts",
                    "broadcast_coverage",
                    "broadcast_network",
                ):
                    parsed[field] = game.get(field)

            return parsed

        raise RuntimeError(
            f"Unable to retrieve game {event_id}"
        )

    def poll_team(self, key, force=False):
        team = self.teams[key]
        now = time.time()

        if not force and now < team["next_poll"]:
            return False

        team["last_attempt"] = now

        try:
            schedule = team["schedule"]

            if not schedule or force:
                schedule = self.refresh_schedule(team)

            else:
                game = (
                    schedule.get("live_game")
                    or schedule.get("next_game")
                )

                near_start = (
                    game
                    and game.get("time_valid")
                    and game.get("timestamp")
                    and game["timestamp"] - now <= 300
                )

                if game and (
                    game["state"] == "in" or near_start
                ):
                    updated = self.refresh_game(team, game)

                    schedule["games"] = [
                        updated if g["event_id"] == updated["event_id"]
                        else g
                        for g in schedule["games"]
                    ]

                    if updated["completed"]:
                        schedule = self.refresh_schedule(team)

                    elif updated["state"] == "in":
                        schedule["live_game"] = updated
                        schedule["current_game"] = updated

                        upcoming = [
                            g for g in schedule["games"]
                            if g["state"] == "pre"
                            and g["status"] not in (
                                "STATUS_CANCELED",
                                "STATUS_CANCELLED",
                                "STATUS_POSTPONED",
                            )
                        ]

                        schedule["next_game"] = (
                            upcoming[0] if upcoming else None
                        )

                    elif updated["status"] in (
                        "STATUS_CANCELED",
                        "STATUS_CANCELLED",
                        "STATUS_POSTPONED",
                    ):
                        schedule = self.refresh_schedule(team)

                    else:
                        schedule["next_game"] = updated

                else:
                    schedule = self.refresh_schedule(team)

            team["last_success"] = time.time()
            team["online"] = True
            team["error"] = None

            team["next_poll"] = (
                time.time() + get_poll_interval(schedule)
            )

            return True

        except Exception as exc:
            team["online"] = False
            team["error"] = str(exc)
            team["next_poll"] = time.time() + POLL_ERROR

            LOGGER.warning(
                "Polling failed for %s/%s: %s",
                team["league"],
                team["team_id"],
                exc,
            )

            return False

    def tick(self):
        now = time.time()

        # Discard expired scoreboard cache entries.
        monotonic_now = time.monotonic()

        for key, cached in list(self.scoreboards.items()):
            if monotonic_now - cached["time"] > 120:
                self.scoreboards.pop(key, None)

        for key in list(self.teams):
            team = self.teams[key]

            if now >= team["next_poll"]:
                self.poll_team(key)

    def get_team_state(self, key):
        team = self.teams[key]
        schedule = team["schedule"]

        return {
            "league": team["league"],
            "team_id": team["team_id"],
            "online": team["online"],
            "error": team["error"],
            "last_success": team["last_success"],
            "last_attempt": team["last_attempt"],
            "next_poll": team["next_poll"],
            "minutes_until_game": minutes_until_game(schedule),
            "schedule": schedule,
        }
