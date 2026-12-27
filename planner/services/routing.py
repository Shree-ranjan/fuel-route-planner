"""Driving route from OSRM: exactly one HTTP call, cached afterwards."""
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from .errors import NoRoute, UpstreamError

METERS_PER_MILE = 1609.344


@dataclass(frozen=True)
class Route:
    points: list  # [(lat, lon), ...]
    distance_miles: float
    duration_hours: float


def get_route(start, finish):
    coords = (
        f"{start.longitude:.5f},{start.latitude:.5f};"
        f"{finish.longitude:.5f},{finish.latitude:.5f}"
    )
    cache_key = f"route:{coords}"
    if cached := cache.get(cache_key):
        return cached
    try:
        response = requests.get(
            f"{settings.OSRM_URL}/route/v1/driving/{coords}",
            params={"overview": "full", "geometries": "polyline"},
            headers={"User-Agent": settings.HTTP_USER_AGENT},
            timeout=settings.HTTP_TIMEOUT,
        )
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise UpstreamError("The routing service is unavailable.") from exc
    if data.get("code") in {"NoRoute", "NoSegment"}:
        raise NoRoute("There is no driving route between these locations.")
    if data.get("code") != "Ok":
        raise UpstreamError("The routing service returned an error.")
    raw = data["routes"][0]
    route = Route(
        points=decode_polyline(raw["geometry"]),
        distance_miles=raw["distance"] / METERS_PER_MILE,
        duration_hours=raw["duration"] / 3600,
    )
    cache.set(cache_key, route)
    return route


def decode_polyline(encoded):
    """Decode Google's polyline format (precision 5), far smaller than GeoJSON."""
    points, index, lat, lon = [], 0, 0, 0
    while index < len(encoded):
        deltas = []
        for _ in range(2):
            shift = value = 0
            while True:
                byte = ord(encoded[index]) - 63
                index += 1
                value |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(value >> 1) if value & 1 else value >> 1)
        lat += deltas[0]
        lon += deltas[1]
        points.append((lat / 1e5, lon / 1e5))
    return points
