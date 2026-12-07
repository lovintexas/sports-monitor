"""IoX team node for Sports Monitor."""

import json
from pathlib import Path

import udi_interface

OPPONENTS = {
    (entry["espn_id"], entry["name"]): entry["value"]
    for entry in json.loads(
        Path(__file__).with_name("opponent_directory.json").read_text()
    )
}


def opponent_value(game):
    return OPPONENTS.get(
        (str(game.get("opponent_id")), game.get("opponent_name")),
        0
    )



BROADCAST_NETWORKS = {
    entry["name"].casefold(): entry["value"]
    for entry in json.loads(
        Path(__file__).with_name("broadcast_directory.json").read_text()
    )
}

BROADCAST_COVERAGE = {
    "Unknown": 0,
    "National": 1,
    "Regional": 2,
    "Mixed": 3,
}


def broadcast_network_value(game):
    name = str(game.get("broadcast_network") or "").strip()
    return BROADCAST_NETWORKS.get(name.casefold(), 0)


def broadcast_coverage_value(game):
    return BROADCAST_COVERAGE.get(
        game.get("broadcast_coverage"), 0
    )


LOGGER = udi_interface.LOGGER

GAME_STATUS = {
    "STATUS_SCHEDULED": 1,
    "STATUS_IN_PROGRESS": 2,
    "STATUS_FINAL": 3,
    "STATUS_FULL_TIME": 3,
    "STATUS_POSTPONED": 4,
    "STATUS_CANCELED": 5,
    "STATUS_CANCELLED": 5,
    "STATUS_DELAYED": 6,
    "STATUS_SUSPENDED": 7,
    "STATUS_HALFTIME": 8,
    "STATUS_END_PERIOD": 2,
}

SCORE_STATUS = {
    "winning": 1,
    "losing": 2,
    "tied": 3,
}

RESULT = {
    "win": 1,
    "loss": 2,
    "tie": 3,
}


def number(value, default=-1):
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return default


def location(game):
    if not game:
        return 0
    if game.get("neutral_site"):
        return 3
    return {"home": 1, "away": 2}.get(
        game.get("home_away"), 0
    )


def game_status(game):
    if not game:
        return 0

    status = game.get("status")

    if status in GAME_STATUS:
        return GAME_STATUS[status]

    if game.get("completed"):
        return 3

    return {
        "pre": 1,
        "in": 2,
    }.get(game.get("state"), 0)


def parse_record(league, record):
    wins = losses = ties = overtime = -1

    if not record:
        return wins, losses, ties, overtime

    try:
        parts = [int(p) for p in record.split("-")]

        if len(parts) >= 2:
            wins, losses = parts[:2]

        if league == "nhl":
            if len(parts) >= 3:
                overtime = parts[2]

        elif league in ("usa.1", "eng.1"):
            if len(parts) >= 3:
                ties = parts[1]
                losses = parts[2]

        elif league == "nfl":
            ties = parts[2] if len(parts) >= 3 else 0

    except (ValueError, TypeError, AttributeError):
        pass

    return wins, losses, ties, overtime


class SportsTeam(udi_interface.Node):

    id = "sportsteam"

    drivers = [
        {"driver": "ST", "value": 0, "uom": 25},
        {"driver": "GV1", "value": 0, "uom": 25},
        {"driver": "GV2", "value": -1, "uom": 56},
        {"driver": "GV3", "value": -1, "uom": 56},
        {"driver": "GV4", "value": 0, "uom": 56},
        {"driver": "GV5", "value": 0, "uom": 25},
        {"driver": "GV6", "value": -1, "uom": 56},
        {"driver": "GV7", "value": -1, "uom": 56},
        {"driver": "GV8", "value": 0, "uom": 25},
        {"driver": "GV9", "value": 0, "uom": 25},
        {"driver": "GV10", "value": -1, "uom": 56},
        {"driver": "GV11", "value": -1, "uom": 56},
        {"driver": "GV12", "value": -1, "uom": 56},
        {"driver": "GV13", "value": -1, "uom": 56},
        {"driver": "GV14", "value": 0, "uom": 56},
        {"driver": "GV15", "value": -1, "uom": 56},
        {"driver": "GV16", "value": 0, "uom": 25},
        {"driver": "GV17", "value": 0, "uom": 25},
        {"driver": "GV18", "value": 0, "uom": 56},
        {"driver": "GV19", "value": 0, "uom": 25},
        {"driver": "GV20", "value": -1, "uom": 56},
        {"driver": "GV21", "value": 0, "uom": 151},
        {"driver": "GV22", "value": 0, "uom": 151},
        {"driver": "GV23", "value": 0, "uom": 25},
        {"driver": "GV24", "value": 0, "uom": 25},
        {"driver": "GV25", "value": 0, "uom": 25},
        {"driver": "GV26", "value": 0, "uom": 25},
        {"driver": "GV27", "value": 0, "uom": 25},
        {"driver": "GV28", "value": 0, "uom": 25},
        {"driver": "GV29", "value": 0, "uom": 25},
        {"driver": "GV30", "value": 0, "uom": 25},
        {"driver": "GV31", "value": 0, "uom": 25},
    ]

    def __init__(self, polyglot, primary, address, name,
                 league, team_id, controller):

        super().__init__(polyglot, primary, address, name)

        self.league = league
        self.team_id = str(team_id)
        self.key = (league, self.team_id)
        self.controller = controller

    def update_state(self, state):
        schedule = state.get("schedule") or {}
        current = schedule.get("current_game") or {}
        previous = schedule.get("previous_game") or {}
        upcoming = schedule.get("next_game") or {}

        online = state.get("online")
        connection = 0 if online is None else (2 if online else 1)

        wins, losses, ties, overtime = parse_record(
            self.league, schedule.get("record")
        )

        possession = 0

        if current.get("state") == "in":
            owner = current.get("possession")

            if owner is not None:
                if str(owner) == self.team_id:
                    possession = 1
                elif str(owner) == current.get("opponent_id"):
                    possession = 2

        confirmed = 0

        if upcoming:
            confirmed = 2 if upcoming.get("time_valid") else 1

        values = {
            "ST": connection,
            "GV1": game_status(current or upcoming),
            "GV2": number(current.get("team_score")),
            "GV3": number(current.get("opponent_score")),
            "GV4": number(current.get("differential"), 0),
            "GV5": SCORE_STATUS.get(current.get("leading"), 0),
            "GV6": number(current.get("period")),
            "GV7": number(current.get("clock_seconds")),
            "GV8": location(current or upcoming),
            "GV9": RESULT.get(previous.get("result"), 0),
            "GV10": wins,
            "GV11": losses,
            "GV12": ties,
            "GV13": number(current.get("rank")),
            "GV14": number(upcoming.get("timestamp"), 0)
                    if confirmed == 2 else 0,
            "GV15": number(state.get("minutes_until_game")),
            "GV16": location(upcoming),
            "GV17": confirmed,
            "GV18": number(state.get("last_success"), 0),
            "GV19": possession,
            "GV20": overtime,
            "GV21": number(upcoming.get("timestamp"), 0)
                    if confirmed == 2 else 0,
            "GV22": number(state.get("last_success"), 0),
            "GV23": opponent_value(previous),
            "GV24": opponent_value(upcoming),
            "GV25": opponent_value(current),
            "GV26": broadcast_coverage_value(current),
            "GV27": broadcast_coverage_value(upcoming),
            "GV28": broadcast_coverage_value(previous),
            "GV29": broadcast_network_value(current),
            "GV30": broadcast_network_value(upcoming),
            "GV31": broadcast_network_value(previous),
        }

        for driver, value in values.items():
            self.setDriver(driver, value)

    def query(self, command=None):
        self.reportDrivers()

    def poll_team(self, command=None):
        self.controller.request_poll(self.key)

    commands = {
        "QUERY": query,
        "POLLTEAM": poll_team,
    }
