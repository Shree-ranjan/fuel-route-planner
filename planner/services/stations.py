"""Find the fuel stations close to a route."""
import math
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache

from ..models import FuelStation
from .geo import MILES_PER_DEGREE_LAT, haversine

CELL_DEGREES = 0.5
SAMPLE_MILES = 1.0


@dataclass(frozen=True)
class Candidate:
    station: FuelStation
    mile: float  # distance along the route
    offset: float  # straight-line distance from the route


@lru_cache(maxsize=1)
def station_grid():
    """All stations, bucketed by lat/lon cell. Kept in memory for the process."""
    grid = defaultdict(list)
    for s in FuelStation.objects.all():
        grid[_cell(s.latitude, s.longitude)].append(s)
    return dict(grid)


def _cell(lat, lon):
    return math.floor(lat / CELL_DEGREES), math.floor(lon / CELL_DEGREES)


def sample_route(route):
    """Points about every mile as (mile, lat, lon), scaled to the road distance."""
    samples, travelled, last = [(0.0, *route.points[0])], 0.0, 0.0
    for a, b in zip(route.points, route.points[1:]):
        length = haversine(*a, *b)
        # Long straight segments are split so no gap exceeds SAMPLE_MILES.
        steps = max(1, math.ceil(length / SAMPLE_MILES))
        for i in range(1, steps + 1):
            t = i / steps
            mile = travelled + length * t
            if mile - last >= SAMPLE_MILES:
                samples.append(
                    (mile, a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                )
                last = mile
        travelled += length
    samples.append((travelled, *route.points[-1]))
    scale = route.distance_miles / travelled if travelled else 1.0
    return [(mile * scale, lat, lon) for mile, lat, lon in samples]


def stations_along(samples, corridor_miles):
    """Stations within corridor_miles of the route, ordered by mile."""
    grid = station_grid()
    by_cell = defaultdict(list)
    for sample in samples:
        by_cell[_cell(sample[1], sample[2])].append(sample)

    best = {}
    for (row, col), points in by_cell.items():
        lat = (row + 0.5) * CELL_DEGREES
        lon_scale = MILES_PER_DEGREE_LAT * math.cos(math.radians(lat))
        rows = math.ceil(corridor_miles / (CELL_DEGREES * MILES_PER_DEGREE_LAT))
        cols = math.ceil(corridor_miles / (CELL_DEGREES * lon_scale))
        for r in range(row - rows, row + rows + 1):
            for c in range(col - cols, col + cols + 1):
                for s in grid.get((r, c), ()):
                    # Flat-earth distance is accurate to well under 1% here.
                    d2, mile = min(
                        (
                            ((p[1] - s.latitude) * MILES_PER_DEGREE_LAT) ** 2
                            + ((p[2] - s.longitude) * lon_scale) ** 2,
                            p[0],
                        )
                        for p in points
                    )
                    if d2 <= corridor_miles**2 and (
                        s.pk not in best or d2 < best[s.pk][0]
                    ):
                        best[s.pk] = (d2, mile, s)
    found = [Candidate(s, mile, math.sqrt(d2)) for d2, mile, s in best.values()]
    return sorted(found, key=lambda c: (c.mile, c.station.price))


def nearest_station(lat, lon):
    return min(
        (s for cell in station_grid().values() for s in cell),
        key=lambda s: haversine(lat, lon, s.latitude, s.longitude),
    )


def cheapest_per_mile(candidates, bucket_miles=1.0):
    """Drop stations that a cheaper one in the same mile makes pointless."""
    kept = []
    for c in candidates:
        start = math.floor(c.mile / bucket_miles) * bucket_miles
        i = bisect_left(kept, start, key=lambda k: k.mile)
        if i == len(kept):
            kept.append(c)
        elif c.station.price < kept[i].station.price:
            kept[i] = c
    return kept
