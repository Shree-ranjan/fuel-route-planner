import csv
import gzip
from collections import defaultdict
from statistics import median

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from planner.models import FuelStation, Place
from planner.services.places import STATE_CODES, normalize


class Command(BaseCommand):
    help = "Load US places and the fuel price list, geocoding stations offline."

    @transaction.atomic
    def handle(self, *args, **options):
        coords = self._load_places()
        rows = defaultdict(list)
        with open(settings.FUEL_PRICES_CSV, encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                rows[int(row["OPIS Truckstop ID"])].append(row)

        stations, foreign, unmatched = [], 0, []
        for opis_id, group in rows.items():
            row = {k: " ".join(v.split()) for k, v in group[0].items()}
            if row["State"] not in STATE_CODES:
                foreign += 1  # Canadian stations
                continue
            found = coords.get((normalize(row["City"]), row["State"]))
            if found is None:
                unmatched.append(f"{row['City']}, {row['State']}")
                continue
            stations.append(FuelStation(
                opis_id=opis_id,
                name=row["Truckstop Name"],
                address=row["Address"],
                city=row["City"],
                state=row["State"],
                # Some stations are listed several times at different prices.
                price=median(float(r["Retail Price"]) for r in group),
                latitude=found[0],
                longitude=found[1],
            ))
        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(stations, batch_size=1000)
        self.stdout.write(self.style.SUCCESS(
            f"Loaded {len(stations)} stations. Skipped {foreign} outside the USA "
            f"and {len(unmatched)} that could not be geocoded."
        ))
        if unmatched:
            self.stdout.write("Not geocoded: " + "; ".join(sorted(set(unmatched))))

    def _load_places(self):
        """Fill the Place table; return {(key, state): (lat, lon)}."""
        places, best = [], {}
        with gzip.open(settings.PLACES_CSV, "rt", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                place = Place(
                    key=normalize(row["name"]),
                    name=row["name"],
                    state=row["state"],
                    zip_code=row["zip"],
                    latitude=float(row["lat"]),
                    longitude=float(row["lon"]),
                    population=int(row["population"]),
                )
                places.append(place)
                # Prefer the most populous entry when a name repeats in a state.
                key = (place.key, place.state)
                if key not in best or place.population > best[key].population:
                    best[key] = place
        Place.objects.all().delete()
        Place.objects.bulk_create(places, batch_size=2000)
        self.stdout.write(f"Loaded {len(places)} places.")
        return {k: (p.latitude, p.longitude) for k, p in best.items()}
