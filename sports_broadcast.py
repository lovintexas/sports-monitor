"""Normalize ESPN broadcast information."""

def parse_broadcasts(competition, league=None, game_date=None):
    broadcasts = []
    seen = set()

    for item in competition.get("broadcasts") or []:
        if not isinstance(item, dict):
            continue

        media = item.get("media") or {}
        market = item.get("market") or {}
        delivery = item.get("type") or {}

        name = str(media.get("shortName") or "").strip()
        if not name:
            continue

        entry = {
            "network": name,
            "market": str(market.get("type") or "Unknown"),
            "delivery": str(delivery.get("shortName") or "Unknown"),
        }

        key = (
            entry["network"],
            entry["market"],
            entry["delivery"],
        )

        if key not in seen:
            broadcasts.append(entry)
            seen.add(key)

    markets = {b["market"].lower() for b in broadcasts}

    if not broadcasts:
        coverage = "Unknown"
    elif "national" in markets and (
        "home" in markets or "away" in markets
    ):
        coverage = "Mixed"
    elif "national" in markets:
        coverage = "National"
    elif "home" in markets or "away" in markets:
        coverage = "Regional"
    else:
        coverage = "Unknown"

    # ESPN often labels NFL FOX/CBS broadcasts "National"
    # even when distribution is regional.
    if league == "nfl" and coverage == "National":
        networks = {b["network"].upper() for b in broadcasts}
        if networks and networks.issubset({"FOX", "CBS"}):
            coverage = "Unknown"

    priority = {
        "TV": 0,
        "Streaming": 1,
        "Subscription Package": 2,
    }

    ordered = sorted(
        broadcasts,
        key=lambda b: (
            0 if b["market"].lower() == "national" else 1,
            priority.get(b["delivery"], 3),
        ),
    )

    return {
        "broadcasts": broadcasts,
        "broadcast_coverage": coverage,
        "broadcast_network": (
            ordered[0]["network"] if ordered else ""
        ),
    }
