"""Arrival times and speed limits, worked out from what phones report."""
from .tracking import Fix, distance_m

ARRIVED_M = 120           # close enough to a destination that isn't a saved place
SPEED_CALM_MS = 300_000   # below the limit this long before the next speed alert
ROAD = 1.3                # roads are about this much longer than a straight line


def speeding(state: dict, fix: Fix, limit: float | None) -> float | None:
    """Call after each fix. Returns the speed to report, once per stretch: two readings in a row, so one GPS spike is not an alert."""
    if not limit or fix.speed is None:
        if not limit:
            state.pop("fast", None)
        return None
    s = state.setdefault("fast", {"n": 0, "told": False, "last": 0})
    if fix.speed > limit:
        s["n"], s["last"] = s["n"] + 1, fix.ts
        if s["n"] >= 2 and not s["told"]:
            s["told"] = True
            return fix.speed
    else:
        s["n"] = 0
        if s["told"] and fix.ts - s["last"] >= SPEED_CALM_MS:
            s["told"] = False
    return None


def estimate(lat: float, lon: float, to_lat: float, to_lon: float, recent: list[Fix], now: int) -> tuple[int, int]:
    """(arrival time, metres left) without a route: straight line, usual detour, and how fast they have been going."""
    left = distance_m(lat, lon, to_lat, to_lon) * ROAD
    usual = 11 if left < 8_000 else 17 if left < 40_000 else 26   # m/s: town, mixed, highway
    moving = [f.speed for f in recent if f.speed and f.speed > .8]
    speed = usual
    if len(moving) >= 4:
        own = sum(moving) / len(moving)
        speed = own if own < 3 else (own + usual) / 2   # on foot, or driving
    return now + int(left / speed * 1000), int(left)
