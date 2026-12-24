"""Works out what happened from what phones report: arrivals, departures, and whether they are news."""
from .tracking import Fix, Place, StayTracker, distance_m

ARRIVE_MS = 60_000        # driving past a place is not arriving
LEAVE_MS = 180_000        # nor is a minute of GPS drift leaving...
LEAVE_CLEAR_M = 75        # ...unless they are clearly outside


def movement(state: dict, tracker: StayTracker, fix: Fix, places: dict[int, Place]) -> list[tuple[str, int, int]]:
    """Call after each fix. Updates state["at"] (the place already announced) and returns (kind, place_id, when)."""
    spot, out = tracker.spot, []
    at = state.get("at")
    if at is not None and at not in places:
        at = state["at"] = None
    here = spot.place_id if spot and spot.place_id and spot.end - spot.start >= ARRIVE_MS else None
    if at is not None and spot and spot.place_id == at:
        state["at_end"] = spot.end
    if "at" not in state:  # first sight of this person: where they are is not news
        if spot and spot.end - spot.start >= ARRIVE_MS:
            state["at"], state["at_end"] = here, spot.end
        return out
    if here is not None and here != at:
        if at is not None:
            out.append(("leave", at, state.get("at_end", spot.start)))
        out.append(("arrive", here, spot.start))
        state["at"], state["at_end"] = here, spot.end
    elif at is not None and spot and spot.place_id != at:
        p, left = places[at], state.get("at_end", spot.start)
        away = distance_m(fix.lat, fix.lon, p.lat, p.lon) - p.radius
        if away > LEAVE_CLEAR_M or (away > 0 and fix.ts - left >= LEAVE_MS):
            out.append(("leave", at, left))
            state["at"] = None
    return out
