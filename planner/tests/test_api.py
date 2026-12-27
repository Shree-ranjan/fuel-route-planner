"""API tests. External services are always mocked, so these run offline."""
from unittest.mock import Mock, patch

import requests
from django.core.cache import cache
from django.test import TestCase

from planner.models import FuelStation, Place
from planner.services.places import normalize
from planner.services.routing import decode_polyline
from planner.services.stations import station_grid

METERS = 1609.344


def encode_polyline(points):
    out, previous = "", (0, 0)
    for point in points:
        current = tuple(round(v * 1e5) for v in point)
        for new, old in zip(current, previous):
            value = (new - old) << 1
            value = ~value if new < old else value
            while value >= 0x20:
                out += chr((0x20 | (value & 0x1F)) + 63)
                value >>= 5
            out += chr(value + 63)
        previous = current
    return out


def osrm(points, miles):
    return Mock(json=lambda: {"code": "Ok", "routes": [{
        "geometry": encode_polyline(points),
        "distance": miles * METERS, "duration": 36000,
    }]})


class RouteApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for name, state, zip_code, lat, lon, population in [
            ("Westville", "KS", "67001", 39.0, -100.0, 5000),
            ("Eastville", "MO", "64001", 39.0, -90.0, 9000),
            ("Springfield", "MO", "", 37.2, -93.3, 170000),
            ("Springfield", "OR", "", 44.0, -123.0, 60000),
            ("Saint Louis", "MO", "", 38.6, -90.2, 300000),
        ]:
            Place.objects.create(
                key=normalize(name), name=name, state=state, zip_code=zip_code,
                latitude=lat, longitude=lon, population=population,
            )
        for i, (lat, lon, price) in enumerate(
            [(39.0, -99.9, 3.5), (39.05, -95.0, 3.0), (40.0, -95.0, 1.0)], 1
        ):
            FuelStation.objects.create(
                opis_id=i, name=f"Station {i}", address="I-70", city="Town",
                state="KS", price=price, latitude=lat, longitude=lon,
            )

    def setUp(self):
        cache.clear()
        station_grid.cache_clear()
        self.addCleanup(station_grid.cache_clear)
        patcher = patch("requests.get", return_value=osrm(
            [(39.0, -100.0), (39.0, -90.0)], 540))
        self.http = patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, start="Westville, KS", finish="Eastville, MO", path="/api/route/"):
        return self.client.get(path, {"start": start, "finish": finish})

    def test_plan_and_totals(self):
        body = self.get().json()
        stops = body["fuel_stops"]
        # Station 3 is the cheapest but 69 miles away, so it must be ignored.
        self.assertEqual([s["opis_id"] for s in stops], [1, 2])
        self.assertAlmostEqual(body["total_gallons"], 54, places=1)
        self.assertAlmostEqual(
            body["total_fuel_cost"], sum(s["cost"] for s in stops), delta=0.02)
        self.assertEqual(body["route"]["type"], "LineString")

    def test_one_external_call_shared_with_the_map(self):
        body = self.get().json()
        page = self.client.get(body["map_url"])
        self.assertContains(page, "Station 2")
        self.assertEqual(self.http.call_count, 1)

    def test_accepts_zip_state_name_and_coordinates(self):
        for start in ["67001", "Westville, Kansas", "westville ks", "39.0,-100.0"]:
            self.assertEqual(self.get(start=start).status_code, 200, start)

    def test_ambiguous_city_uses_the_largest(self):
        self.assertEqual(self.get("Springfield").json()["start"]["label"],
                         "Springfield, MO")

    def test_abbreviated_city(self):
        self.assertEqual(self.get("St. Louis, MO").status_code, 200)

    def test_bad_input(self):
        self.assertEqual(self.client.get("/api/route/").status_code, 400)
        self.assertEqual(self.get("Westville, KS", "Westville, KS").status_code, 400)
        self.assertEqual(self.get("51.5,-0.12").status_code, 400)  # London
        self.assertEqual(self.get("00000").status_code, 400)
        self.assertEqual(self.http.call_count, 0)

    def test_foreign_places_are_rejected_without_a_lookup(self):
        for start in ["Toronto, ON", "100 King St, Toronto, Ontario", "Paris, France",
                      "Kathmandu", "Kathmandu 44600"]:
            self.assertEqual(self.get(start).status_code, 400, start)
        self.assertEqual(self.http.call_count, 0)

    def test_street_address_uses_one_geocoding_call(self):
        hit = [{"display_name": "1 Main St", "lat": "39.0", "lon": "-99.95"}]
        self.http.side_effect = [Mock(json=lambda: hit), self.http.return_value]
        response = self.get("1 Main St, Westville, KS 67001")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.http.call_count, 2)

    def test_unknown_address(self):
        self.http.return_value = Mock(json=lambda: [])
        response = self.get("1 Nowhere Road, Atlantis, KS")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "location_not_found")

    def test_no_driving_route(self):
        self.http.return_value = Mock(json=lambda: {"code": "NoRoute"})
        self.assertEqual(self.get().status_code, 422)

    def test_routing_service_down(self):
        self.http.side_effect = requests.ConnectionError
        self.assertEqual(self.get().status_code, 502)

    def test_unreachable_gap(self):
        FuelStation.objects.filter(opis_id__gt=1).delete()
        response = self.get()
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"], "no_feasible_fuel_plan")
        self.assertIn("540-mile gap", response.json()["detail"])

    def test_polyline_reference_example(self):
        self.assertEqual(decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@"),
                         [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)])
