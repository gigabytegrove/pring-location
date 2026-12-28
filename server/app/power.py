"""How fast phones use up their battery, from the levels they report."""

MAX_GAP = 12 * 3_600_000  # a phone that said nothing for this long was off or away; that time isn't counted
MIN_TIME = 2 * 3_600_000  # less than this says nothing


def usage(rows: list[dict]) -> list[dict]:
    """rows: changes of level, charging or version, oldest first. Percent an hour on battery, for each version, newest version first."""
    spent: dict[str, list[float]] = {}
    for a, b in zip(rows, rows[1:]):
        took = b["ts"] - a["ts"]
        # Charging, or plugged in without gaining, isn't use. Neither is a stretch across an update.
        if a["charging"] or b["level"] > a["level"] or took > MAX_GAP or a["version"] != b["version"]:
            continue
        s = spent.setdefault(a["version"], [0, 0, 0])
        s[0] += a["level"] - b["level"]
        s[1] += took
        s[2] = b["ts"]
    out = [{"version": v, "per_hour": round(p / (t / 3_600_000), 1), "hours": round(t / 3_600_000), "last": last}
           for v, (p, t, last) in spent.items() if t >= MIN_TIME]
    return sorted(out, key=lambda x: -x["last"])
