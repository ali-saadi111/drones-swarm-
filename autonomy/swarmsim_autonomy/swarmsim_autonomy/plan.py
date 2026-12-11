"""Survey planning: lawnmower lanes sized from the camera, split among drones, re-allocated after
a loss. Pure Python (no ROS) so it can be unit-tested and every drone computes the same answer.

Camera footprint (nadir camera, flat ground at the take-off level, h = height above it):
  across track  W = 2 h tan(hfov / 2)          (image width lies across the track)
  along track   L = 2 h tan(vfov / 2),  vfov = 2 atan(tan(hfov / 2) * height_px / width_px)
Lane spacing  = W (1 - sidelap);  photo spacing (trigger distance) = L (1 - overlap).
Lanes run along `heading_deg` (compass: from north, clockwise) and are laid out across the area so
the outermost lanes are half a spacing inside its edges; each lane is extended by `run_in_m` at
both ends so photos at the area edge are taken level.

Partition (documented in docs/DECISIONS.md D-033): the lanes, ordered across the area, are cut into
N contiguous blocks of near-equal total length, one per drone, drones ordered by where they start
(across-track coordinate of their launch point), so their paths do not cross. Contiguous blocks
keep each drone in its own strip of sky: separation by construction, collision avoidance only for
transit and edges.

Re-allocation after a drone is lost (or returns early): its unfinished lanes (the lane it was on
from its last reported progress, then the rest) go one at a time to the remaining drone with the
least estimated finish time (its remaining lane length + the transit from where it will be, over
the survey speed); ties by lower id. Deterministic: run by the lowest-id live drone ("leader") and
broadcast, so all drones agree even if they heard different radio packets.
"""
import math
from dataclasses import dataclass, field


@dataclass
class Lane:
    id: int
    a: tuple          # (e, n) start in mission ENU
    b: tuple          # (e, n) end
    length: float = 0.0

    def __post_init__(self):
        self.length = math.dist(self.a, self.b)

    def reversed(self):
        return Lane(self.id, self.b, self.a)

    def point(self, s):
        """point at fraction s (0..1) along the lane"""
        return (self.a[0] + (self.b[0] - self.a[0]) * s, self.a[1] + (self.b[1] - self.a[1]) * s)

    def part(self, s0):
        """the rest of the lane from fraction s0 (same id)"""
        return Lane(self.id, self.point(s0), self.b)


@dataclass
class Survey:
    center: tuple
    size: tuple                  # (along heading, across) metres
    heading_deg: float
    altitude_m: float
    hfov_rad: float
    width_px: int
    height_px: int
    overlap: float = 0.75
    sidelap: float = 0.6
    run_in_m: float = 10.0
    lanes: list = field(default_factory=list)

    def __post_init__(self):
        h = self.altitude_m
        t = math.tan(self.hfov_rad / 2)
        self.footprint_across = 2 * h * t
        self.vfov_rad = 2 * math.atan(t * self.height_px / self.width_px)
        self.footprint_along = 2 * h * math.tan(self.vfov_rad / 2)
        self.lane_spacing = self.footprint_across * (1 - self.sidelap)
        self.photo_spacing = self.footprint_along * (1 - self.overlap)
        hd = math.radians(self.heading_deg)
        self.u = (math.sin(hd), math.cos(hd))           # along-lane unit vector (ENU)
        self.v = (math.cos(hd), -math.sin(hd))          # across: 90 deg clockwise of along
        n = max(1, math.ceil(self.size[1] / self.lane_spacing))
        start = -(n - 1) * self.lane_spacing / 2
        half = self.size[0] / 2 + self.run_in_m
        self.lanes = []
        for i in range(n):
            c = start + i * self.lane_spacing
            mid = (self.center[0] + self.v[0] * c, self.center[1] + self.v[1] * c)
            a = (mid[0] - self.u[0] * half, mid[1] - self.u[1] * half)
            b = (mid[0] + self.u[0] * half, mid[1] + self.u[1] * half)
            self.lanes.append(Lane(i, a, b) if i % 2 == 0 else Lane(i, b, a))

    def across(self, p):
        return (p[0] - self.center[0]) * self.v[0] + (p[1] - self.center[1]) * self.v[1]

    def partition(self, starts):
        """starts: {drone_id: (e, n) launch point}. Returns {drone_id: [lane ids]}."""
        # across-track position rounded to 1 m so drones launched side by side (same column, a few
        # cm apart in their estimates) sort by id on every drone
        ids = sorted(starts, key=lambda k: (round(self.across(starts[k])), k))
        total = sum(l.length for l in self.lanes)
        out, i, acc = {k: [] for k in ids}, 0, 0.0
        for j, k in enumerate(ids):
            goal = total * (j + 1) / len(ids)
            while i < len(self.lanes) and (acc + self.lanes[i].length / 2 <= goal or j == len(ids) - 1):
                out[k].append(self.lanes[i].id)
                acc += self.lanes[i].length
                i += 1
        return out

    def corners(self):
        hx, hy = self.size[0] / 2, self.size[1] / 2
        return [(self.center[0] + self.u[0] * sx * hx + self.v[0] * sy * hy,
                 self.center[1] + self.u[1] * sx * hx + self.v[1] * sy * hy)
                for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def reallocate(orphans, drones, speed):
    """orphans: [Lane] to hand out (in order). drones: {id: {'pos': (e, n), 'queue': [Lane]}} for the
    drones that can take work. Returns {lane_id: drone_id} and appends to each queue."""
    out = {}
    for lane in orphans:
        best = None
        for k in sorted(drones):
            d = drones[k]
            q = d['queue']
            end = q[-1].b if q else d['pos']
            work = sum(l.length for l in q) + (math.dist(d['pos'], q[0].a) if q else 0.0)
            ta, tb = math.dist(end, lane.a), math.dist(end, lane.b)
            cost = (work + min(ta, tb) + lane.length) / speed
            if best is None or cost < best[0] - 1e-6:
                best = (cost, k, lane if ta <= tb else lane.reversed())
        if best:
            drones[best[1]]['queue'].append(best[2])
            out[lane.id] = best[1]
    return out
