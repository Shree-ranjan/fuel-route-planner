"""Combine geocoding, routing and optimisation into one trip plan."""
from dataclasses import dataclass

from django.conf import settings

from . import stations
from .errors import NoFeasiblePlan, PlannerError
from .optimizer import plan_purchases
from .places import Location, geocode
from .routing import Route, get_route


@dataclass(frozen=True)
class FuelStop:
    candidate: stations.Candidate
    gallons: float
    cost: float


@dataclass(frozen=True)
class TripPlan:
    start: Location
    finish: Location
    route: Route
    path: list  # [(lat, lon), ...] thinned for display
    stops: list
    corridor_miles: float
    warnings: list

    @property
    def total_cost(self):
        return sum(s.cost for s in self.stops)

    @property
    def total_gallons(self):
        return sum(s.gallons for s in self.stops)


def plan_trip(start_text, finish_text):
    start, finish = geocode(start_text), geocode(finish_text)
    if (start.latitude, start.longitude) == (finish.latitude, finish.longitude):
        raise PlannerError("Start and finish are the same place.")
    route = get_route(start, finish)
    samples = stations.sample_route(route)

    error = None
    for corridor in settings.CORRIDOR_MILES:
        nearby = stations.stations_along(samples, corridor)
        origin, warnings = _origin_stop(start, nearby)
        # Everything after the origin fill-up, one (cheapest) option per mile.
        options = [origin, *stations.cheapest_per_mile(
            [c for c in nearby if c.mile > 0 and c.station.pk != origin.station.pk]
        )]
        try:
            purchases = plan_purchases(
                [c.mile for c in options],
                [c.station.price for c in options],
                route.distance_miles,
                settings.MAX_RANGE_MILES,
                settings.MILES_PER_GALLON,
                settings.STOP_PENALTY_USD,
            )
        except NoFeasiblePlan as exc:
            error = exc  # sparse area: look further from the road
            continue
        if corridor != settings.CORRIDOR_MILES[0]:
            warnings.append(
                f"Stations are sparse here, so the search was widened to {corridor} "
                "miles from the route."
            )
        stops = [FuelStop(options[p.index], p.gallons, p.cost) for p in purchases]
        path = [(lat, lon) for _, lat, lon in samples]
        return TripPlan(start, finish, route, path, stops, corridor, warnings)
    raise error


def _origin_stop(start, nearby):
    """The truck fills up at the cheapest station near the start, at mile 0."""
    local = [c for c in nearby if c.mile <= settings.ORIGIN_RADIUS_MILES]
    if local:
        best = min(local, key=lambda c: c.station.price)
        return stations.Candidate(best.station, 0.0, best.offset), []
    station = stations.nearest_station(start.latitude, start.longitude)
    distance = stations.haversine(
        start.latitude, start.longitude, station.latitude, station.longitude
    )
    return stations.Candidate(station, 0.0, distance), [
        "The price list has no station near the start, so the first fill-up is "
        f"priced at the nearest one, {distance:.0f} miles away."
    ]
