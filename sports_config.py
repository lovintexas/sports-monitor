"""Shared Sports Monitor configuration utilities."""

import hashlib
import re

from espn_api import LEAGUES

MAX_TEAMS = 32


def team_address(league, team_id):
    identity = f"{league}:{team_id}"
    digest = hashlib.sha256(identity.encode()).hexdigest()
    return "t" + digest[:13]


def validate_team(league, team_id, name):
    league = str(league or "").strip()
    team_id = str(team_id or "").strip()
    name = str(name or "").strip()

    if league not in LEAGUES:
        raise ValueError("Unsupported league")

    if not re.fullmatch(r"[0-9]{1,16}", team_id):
        raise ValueError("Invalid ESPN team ID")

    if not name or len(name) > 64:
        raise ValueError("Team name must contain 1 to 64 characters")

    if any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError("Invalid character in team name")

    return {
        "league": league,
        "id": team_id,
        "name": name,
        "address": team_address(league, team_id),
    }


def configured_teams(params):
    teams = []

    for slot in range(1, MAX_TEAMS + 1):
        prefix = f"team{slot}_"

        league = str(params.get(prefix + "league") or "").strip()
        team_id = str(params.get(prefix + "id") or "").strip()
        name = str(params.get(prefix + "name") or "").strip()

        if not any((league, team_id, name)):
            continue

        item = {
            "slot": slot,
            "league": league,
            "id": team_id,
            "name": name,
            "address": None,
            "valid": False,
        }

        try:
            item.update(validate_team(league, team_id, name))
            item["valid"] = True
        except ValueError as exc:
            item["error"] = str(exc)

        teams.append(item)

    return teams


def add_team(params, league, team_id, name):
    team = validate_team(league, team_id, name)
    existing = configured_teams(params)

    if any(
        t["league"] == team["league"] and t["id"] == team["id"]
        for t in existing
    ):
        raise ValueError("This team is already configured")

    occupied = {t["slot"] for t in existing}

    slot = next(
        (n for n in range(1, MAX_TEAMS + 1) if n not in occupied),
        None,
    )

    if slot is None:
        raise ValueError("Maximum of 32 teams reached")

    updated = dict(params)
    prefix = f"team{slot}_"

    for field in ("league", "id", "name"):
        updated[prefix + field] = team[field]

    return updated, {**team, "slot": slot}


def rename_team(params, address, name):
    team = next(
        (t for t in configured_teams(params)
         if t["valid"] and t["address"] == address),
        None,
    )

    if team is None:
        raise ValueError("Configured team not found")

    validated = validate_team(team["league"], team["id"], name)

    updated = dict(params)
    updated[f"team{team['slot']}_name"] = validated["name"]

    return updated, {**team, "name": validated["name"]}


def remove_team(params, address):
    team = next(
        (t for t in configured_teams(params)
         if t["valid"] and t["address"] == address),
        None,
    )

    if team is None:
        raise ValueError("Configured team not found")

    updated = dict(params)
    prefix = f"team{team['slot']}_"

    for field in ("league", "id", "name"):
        updated.pop(prefix + field, None)

    return updated, team
