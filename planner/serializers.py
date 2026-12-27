from urllib.parse import urlencode

from django.urls import reverse
from rest_framework import serializers


class RouteQuerySerializer(serializers.Serializer):
    start = serializers.CharField(max_length=200)
    finish = serializers.CharField(max_length=200)


def _location(loc):
    return {"label": loc.label, "latitude": loc.latitude, "longitude": loc.longitude}


def serialize_plan(plan, query, request):
    """The JSON body of a successful response."""
    map_url = f"{reverse('route-map')}?{urlencode(query)}"
    stops = []
    for number, stop in enumerate(plan.stops, 1):
        s = stop.candidate.station
        stops.append({
            "stop": number,
            "route_mile": round(stop.candidate.mile, 1),
            "miles_off_route": round(stop.candidate.offset, 1),
            "opis_id": s.opis_id,
            "name": s.name,
            "address": s.address,
            "city": s.city,
            "state": s.state,
            "latitude": s.latitude,
            "longitude": s.longitude,
            "price_per_gallon": round(s.price, 3),
            "gallons": round(stop.gallons, 2),
            "cost": round(stop.cost, 2),
        })
    return {
        "start": _location(plan.start),
        "finish": _location(plan.finish),
        "distance_miles": round(plan.route.distance_miles, 1),
        "duration_hours": round(plan.route.duration_hours, 1),
        "total_fuel_cost": round(plan.total_cost, 2),
        "total_gallons": round(plan.total_gallons, 2),
        "fuel_stops": stops,
        "map_url": request.build_absolute_uri(map_url),
        "warnings": plan.warnings,
        "route": {
            "type": "LineString",
            "coordinates": [[round(lon, 5), round(lat, 5)] for lat, lon in plan.path],
        },
    }
