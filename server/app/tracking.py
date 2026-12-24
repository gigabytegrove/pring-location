"""Turns raw GPS fixes into stays (at a place, with a duration), trips, and gaps.

The same StayTracker runs live (one fix at a time, state saved in the database) and over
history, so "at Home for 3 h" means the same thing on the live map and in the timeline.
"""
from dataclasses import asdict, dataclass, field
from math import asin, cos, radians, sin, sqrt

CONFIRM_MS = 45_000          # time outside a place before we believe the person left
GAP_MS = 10 * 60_000         # silence longer than this is reported as "no data" if they moved
NAMED_MIN_STAY_MS = 120_000  # a named place counts as a visit sooner than an unnamed stop
MERGE_MS = 180_000


def distance_m(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = radians(lat1), radians(lat2)
    a = sin((p2 - p1) / 2) ** 2 + cos(p1) * cos(p2) * sin(radians(lon2 - lon1) / 2) ** 2
    return 12_742_000 * asin(min(1.0, sqrt(a)))


@dataclass
class Fix:
    ts: int  # epoch milliseconds
    lat: float
    lon: float
    acc: float = 0.0
    speed: float | None = None


@dataclass
class Place:
    id: int
    name: str
    lat: float
    lon: float
    radius: float
    icon: str = "star"
    owner: int | None = None
    friends: int = 0
    category: str = "other"
    alerts: int = 1


@dataclass
class Spot:
    place_id: int | None
    lat: float
    lon: float
    start: int
    end: int
    n: int = 1


@dataclass
class StayTracker:
    places: list[Place]
    stay_radius: float = 75
    spot: Spot | None = None
    outside: list[Fix] = field(default_factory=list)

    def place_at(self, f: Fix) -> Place | None:
        hits = [p for p in self.places if distance_m(f.lat, f.lon, p.lat, p.lon) <= p.radius]
        return min(hits, key=lambda p: p.radius) if hits else None

    def _new_spot(self, f: Fix) -> Spot:
        p = self.place_at(f)
        return Spot(p.id, p.lat, p.lon, f.ts, f.ts) if p else Spot(None, f.lat, f.lon, f.ts, f.ts)

    def _inside(self, f: Fix) -> bool:
        s = self.spot
        slack = min(f.acc or 0, 50)
        here = self.place_at(f)
        if s.place_id is not None:
            if here is not None:
                return here.id == s.place_id
            p = next((p for p in self.places if p.id == s.place_id), None)
            return p is not None and distance_m(f.lat, f.lon, p.lat, p.lon) <= p.radius + slack
        return here is None and distance_m(f.lat, f.lon, s.lat, s.lon) <= self.stay_radius + slack

    def feed(self, fix: Fix) -> list[Spot]:
        """Add a fix (in time order). Returns the spots that this fix proved finished."""
        closed, todo = [], [fix]
        while todo:
            f = todo.pop(0)
            if self.spot is None:
                self.spot = self._new_spot(f)
            elif self._inside(f):
                s = self.spot
                self.outside.clear()
                s.end = f.ts
                if s.place_id is None:
                    s.n = min(s.n + 1, 200)
                    s.lat += (f.lat - s.lat) / s.n
                    s.lon += (f.lon - s.lon) / s.n
            else:
                self.outside.append(f)
                if (f.ts - self.outside[0].ts >= CONFIRM_MS
                        or f.ts - self.spot.end >= GAP_MS):
                    closed.append(self.spot)
                    todo = self.outside + todo
                    self.outside = []
                    self.spot = None
        return closed

    def dump(self) -> dict:
        return {"spot": asdict(self.spot) if self.spot else None,
                "outside": [asdict(f) for f in self.outside]}

    @classmethod
    def load(cls, places, stay_radius, state: dict | None):
        t = cls(places, stay_radius)
        if state and state.get("spot"):
            t.spot = Spot(**state["spot"])
            t.outside = [Fix(**f) for f in state.get("outside", [])]
        return t


def is_stay(s: Spot, min_stay_ms: int) -> bool:
    return s.end - s.start >= (NAMED_MIN_STAY_MS if s.place_id is not None else min_stay_ms)


def timeline(fixes: list[Fix], places: list[Place], stay_radius: float, min_stay_ms: int) -> list[dict]:
    """Stays, trips and gaps, in order, covering first fix to last fix."""
    if not fixes:
        return []
    tracker = StayTracker(places, stay_radius)
    spots = [s for f in fixes for s in tracker.feed(f)]
    if tracker.spot:
        spots.append(tracker.spot)

    stays: list[Spot] = []
    for s in spots:
        prev = stays[-1] if stays else None
        # Drift can briefly split one visit in two: stitch it back together.
        same = prev and (prev.place_id == s.place_id if s.place_id is not None or prev.place_id is not None
                         else distance_m(prev.lat, prev.lon, s.lat, s.lon) <= stay_radius)
        if same and s.start - prev.end <= MERGE_MS:
            prev.end = s.end
        elif is_stay(s, min_stay_ms):
            stays.append(s)

    names = {p.id: p.name for p in places}
    out: list[dict] = []

    def moving(chunk: list[Fix]):
        run = chunk[:1]
        for a, b in zip(chunk, chunk[1:]):
            if b.ts - a.ts >= GAP_MS:
                trip(run)
                out.append({"kind": "gap", "start": a.ts, "end": b.ts})
                run = [b]
            else:
                run.append(b)
        trip(run)

    def trip(run: list[Fix]):
        if len(run) < 2:
            return
        dist = sum(distance_m(a.lat, a.lon, b.lat, b.lon) for a, b in zip(run, run[1:]))
        if dist < 50:
            return
        out.append({"kind": "trip", "start": run[0].ts, "end": run[-1].ts, "distance_m": round(dist),
                    "max_speed": max((f.speed for f in run if f.speed is not None), default=None)})

    cursor = fixes[0].ts
    for s in stays:
        moving([f for f in fixes if cursor <= f.ts <= s.start])
        out.append({"kind": "stay", "place_id": s.place_id, "name": names.get(s.place_id),
                    "lat": s.lat, "lon": s.lon, "start": s.start, "end": s.end})
        cursor = s.end
    moving([f for f in fixes if f.ts >= cursor])
    return out


def locate(fixes: list[Fix], ts: int) -> dict | None:
    """Where someone was at ts: exact, interpolated between two fixes, or last known."""
    before = after = None
    for f in fixes:
        if f.ts <= ts:
            before = f
        else:
            after = f
            break
    if before is None:
        return None
    base = {"ts": ts, "fix_ts": before.ts, "acc": before.acc, "speed": before.speed}
    if after is None or after.ts - before.ts >= GAP_MS or before.ts == ts:
        kind = "exact" if ts - before.ts <= 1000 else "last_known"
        return base | {"lat": before.lat, "lon": before.lon, "kind": kind}
    k = (ts - before.ts) / (after.ts - before.ts)
    return base | {"lat": before.lat + (after.lat - before.lat) * k,
                   "lon": before.lon + (after.lon - before.lon) * k, "kind": "interpolated"}
