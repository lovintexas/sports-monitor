"""Normalize ESPN game and schedule data."""

from espn_api import ESPNClient
from sports_broadcast import parse_broadcasts


def parse_game(event, team_id, league=None):
    team_id = str(team_id)
    competitions = event.get("competitions") or []

    if not competitions:
        return None

    c = competitions[0]
    competitors = c.get("competitors", [])

    team = next(
        (t for t in competitors
         if str(t.get("id")) == team_id),
        None,
    )

    opponent = next(
        (t for t in competitors
         if str(t.get("id")) != team_id),
        None,
    )

    if team is None or opponent is None:
        return None

    status = c.get("status") or event.get("status") or {}
    stype = status.get("type") or {}
    state = stype.get("state", "unknown")

    team_score = ESPNClient.parse_score(team.get("score"))
    opponent_score = ESPNClient.parse_score(opponent.get("score"))

    if state == "pre":
        team_score = None
        opponent_score = None

    differential = None
    leading = None
    result = None

    if team_score is not None and opponent_score is not None:
        differential = team_score - opponent_score

        if differential > 0:
            leading = "winning"
        elif differential < 0:
            leading = "losing"
        else:
            leading = "tied"

    completed = bool(stype.get("completed", False))

    if completed:
        if team.get("winner") is True:
            result = "win"
        elif opponent.get("winner") is True:
            result = "loss"
        elif differential == 0:
            result = "tie"

    situation = c.get("situation") or {}

    rank = (team.get("curatedRank") or {}).get(
        "current", team.get("rank")
    )

    if rank == 99:
        rank = None

    date = event.get("date") or c.get("date")

    return {
        **parse_broadcasts(c, league=league),
        "event_id": str(event.get("id") or c.get("id")),
        "name": event.get("name", ""),
        "timestamp": ESPNClient.parse_timestamp(date),
        "time_valid": c.get(
            "timeValid",
            event.get("timeValid", c.get("dateValid", True))
        ),
        "state": state,
        "status": stype.get("name", "UNKNOWN"),
        "status_detail": stype.get("detail", ""),
        "completed": completed,
        "team_id": team_id,
        "team_name": team.get("team", {}).get("displayName", ""),
        "opponent_id": str(opponent.get("id")),
        "opponent_name": opponent.get("team", {}).get("displayName", ""),
        "home_away": team.get("homeAway"),
        "neutral_site": c.get("neutralSite", False),
        "team_score": team_score,
        "opponent_score": opponent_score,
        "differential": differential,
        "leading": leading,
        "result": result,
        "period": status.get("period"),
        "clock_seconds": status.get("clock"),
        "display_clock": status.get("displayClock"),
        "rank": rank,
        "possession": situation.get("possession"),
        "down": situation.get("down"),
        "distance": situation.get("distance"),
        "red_zone": situation.get("isRedZone"),
        "last_play_id": (situation.get("lastPlay") or {}).get("id"),
    }


def parse_schedule(data, team_id, league=None):
    team = data.get("team", {})
    games = []

    for event in data.get("events", []):
        game = parse_game(event, team_id, league=league)

        if game is not None:
            games.append(game)

    games.sort(key=lambda g: g["timestamp"] or 0)

    completed = [g for g in games if g["completed"]]
    live = [g for g in games if g["state"] == "in"]

    upcoming = [
        g for g in games
        if g["state"] == "pre"
        and g["status"] not in (
            "STATUS_CANCELED",
            "STATUS_CANCELLED",
            "STATUS_POSTPONED",
        )
    ]

    previous_game = completed[-1] if completed else None
    live_game = live[0] if live else None
    next_game = upcoming[0] if upcoming else None

    return {
        "team_id": str(team_id),
        "team_name": team.get("displayName", ""),
        "record": team.get("recordSummary"),
        "standing": team.get("standingSummary"),
        "season": data.get("season", {}).get("year"),
        "games": games,
        "previous_game": previous_game,
        "live_game": live_game,
        "current_game": live_game or previous_game,
        "next_game": next_game,
    }
