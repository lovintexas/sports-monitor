"""ESPN API client for Sports Monitor."""

import json
import urllib.request
import urllib.parse
from datetime import datetime

BASE_URL = "https://site.api.espn.com/apis/site/v2/sports"

LEAGUES = {
    "nfl": ("football", "NFL"),
    "college-football": ("football", "NCAA Football"),
    "nba": ("basketball", "NBA"),
    "wnba": ("basketball", "WNBA"),
    "mens-college-basketball": ("basketball", "NCAA Men's Basketball"),
    "womens-college-basketball": ("basketball", "NCAA Women's Basketball"),
    "mlb": ("baseball", "MLB"),
    "college-baseball": ("baseball", "NCAA Baseball"),
    "nhl": ("hockey", "NHL"),
    "usa.1": ("soccer", "MLS"),
    "eng.1": ("soccer", "English Premier League"),
}


class ESPNClient:

    def __init__(self, timeout=20):
        self.timeout = timeout

    def request(self, league, endpoint, **params):
        sport = LEAGUES[league][0]
        url = f"{BASE_URL}/{sport}/{league}/{endpoint}"

        if params:
            url += "?" + urllib.parse.urlencode(params)

        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "SportsMonitor/1.0",
                "Accept": "application/json",
            },
        )

        with urllib.request.urlopen(req, timeout=self.timeout) as response:
            return json.load(response)

    def get_teams(self, league):
        data = self.request(league, "teams", limit=1000)
        teams = data["sports"][0]["leagues"][0]["teams"]

        result = []

        for item in teams:
            team = item["team"]
            result.append({
                "id": str(team["id"]),
                "name": team["displayName"],
                "abbreviation": team.get("abbreviation", ""),
                "logo": team.get("logos", [{}])[0].get("href", "")
                        if team.get("logos") else "",
            })

        return sorted(result, key=lambda t: t["name"].lower())

    def get_schedule(self, league, team_id, season=None):
        params = {}

        if season is not None:
            params["season"] = season

        return self.request(
            league,
            f"teams/{team_id}/schedule",
            **params,
        )

    def get_scoreboard(self, league, dates=None, groups=None):
        params = {}

        if dates is not None:
            params["dates"] = dates

        if groups is not None:
            params["groups"] = groups

        return self.request(league, "scoreboard", **params)

    def get_game(self, league, event_id):
        return self.request(league, "summary", event=event_id)

    @staticmethod
    def parse_timestamp(value):
        if not value:
            return None

        return int(
            datetime.fromisoformat(
                value.replace("Z", "+00:00")
            ).timestamp()
        )

    @staticmethod
    def parse_score(value):
        if isinstance(value, dict):
            value = value.get("value", value.get("displayValue"))

        try:
            return int(float(value))
        except (TypeError, ValueError, OverflowError):
            return None

    def get_full_schedule(self, league, team_id):
        data = self.get_schedule(league, team_id)

        events = {
            str(e["id"]): e
            for e in data.get("events", [])
            if e.get("id")
        }

        def merge(extra):
            for event in extra.get("events", []):
                if event.get("id"):
                    events[str(event["id"])] = event

        def has_completed():
            for event in events.values():
                competitions = event.get("competitions") or []
                if not competitions:
                    continue
                status = (
                    competitions[0].get("status")
                    or event.get("status")
                    or {}
                )
                if status.get("type", {}).get("completed"):
                    return True
            return False

        if LEAGUES[league][0] == "soccer":
            fixtures = self.request(
                league,
                f"teams/{team_id}/schedule",
                fixture="true",
            )
            merge(fixtures)

        if not has_completed():
            year = data.get("season", {}).get("year")

            if year:
                for season in (year, year - 1):
                    extra = self.get_schedule(
                        league, team_id, season=season
                    )
                    merge(extra)

                    if has_completed():
                        break

        data["events"] = sorted(
            events.values(),
            key=lambda e: e.get("date") or "",
        )

        return data
