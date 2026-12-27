# Fuel Route Planner

A Django API that takes a start and a finish in the USA and returns the driving
route, the most cost-effective places to refuel, the total fuel cost and a link to
an interactive map.

## Run it

Needs Python 3.12 or later. No API keys.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py load_data     # about 2 seconds, works offline
python manage.py runserver
```

Then open
<http://127.0.0.1:8000/api/route/map/?start=New York, NY&finish=Los Angeles, CA>
or import `postman_collection.json` into Postman. Run the tests with
`python manage.py test` (they need no network).

## API

`GET /api/route/?start=<place>&finish=<place>`

A place can be `Dallas, TX`, `Dallas, Texas`, `75201`, `32.78,-96.80` or a street
address that includes the state. A city without a state resolves to the most
populous US match (`London` means London, OH), and the response says which place was
used.

| Field | Meaning |
|---|---|
| `total_fuel_cost`, `total_gallons` | Whole trip at 10 mpg |
| `distance_miles`, `duration_hours` | From the routing service |
| `fuel_stops[]` | Station, price, gallons to buy, cost and mile along the route |
| `map_url` | The same plan on an interactive map |
| `route` | GeoJSON `LineString`, about one point per mile |
| `warnings[]` | Anything estimated or relaxed for this trip |

Errors are `{"error": code, "detail": message}`: 400 for bad input, 422 when there
is no driving route or no feasible fuel plan, 502 when an external service fails.
Missing parameters return DRF's standard field errors with status 400.

## How it works

1. **Geocode offline.** Cities and ZIP codes come from a local GeoNames table. Only
   street addresses call Nominatim.
2. **Route.** One call to the public OSRM server, then cached for 24 hours. The map
   page reuses that cached route.
3. **Find stations** within 10 miles of the route, using an in-memory grid. The
   corridor widens to 25 and then 50 miles only if no plan is feasible.
4. **Optimise** with dynamic programming (`planner/services/optimizer.py`). It finds
   the exact cheapest plan for the 500-mile range, and the tests check it against a
   brute-force solver on 1,500 random cases.

So a request normally makes **one** external call, at most three (two street
addresses), and none when repeated.

## Assumptions

- **The tank starts empty and is filled near the start**, at the cheapest listed
  station within the first 25 miles. Every gallon used is therefore paid for, and
  total gallons equal miles / 10. If no station is that close, the nearest one's
  price is used and a warning says so.
- **An extra stop must save at least $5.** Otherwise the cheapest plan makes many
  tiny purchases. `STOP_PENALTY_USD = 0` gives the pure minimum. The $5 is never
  included in the reported cost.
- **Stations are placed at their city's centre**, because the file has no coordinates
  and its addresses are mostly highway exits. Distance off the route is
  approximate, and the detour is not charged.
- **Stations listed more than once** at different prices use the median price.
- **112 Canadian stations are skipped.** The other 6,626 are all geocoded.

## Known limits

- The price file has very few stations in California and none in southern Oregon, so
  Seattle to San Diego has a 997-mile gap and returns a 422 that explains it.
- A US coordinate check uses the nearest US place, so points just across the border
  can pass.
- The public OSRM and OSM tile servers are for light use. Point `OSRM_URL` at your
  own instance for production, and set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0` and
  `DJANGO_ALLOWED_HOSTS`.

## Data credits

Routes: [OSRM](https://project-osrm.org). Map and addresses: © OpenStreetMap
contributors. Places: [GeoNames](https://www.geonames.org), CC BY 4.0
(`scripts/build_places.py` rebuilds the file).
