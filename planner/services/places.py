"""Turn user input into coordinates.

Cities, ZIP codes and "lat,lon" are resolved from the local database with no
network call. Only full street addresses fall back to Nominatim.
"""
import re
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from ..models import Place
from .errors import LocationNotFound, UpstreamError
from .geo import haversine

STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "district of columbia": "DC", "florida": "FL", "georgia": "GA", "hawaii": "HI",
    "idaho": "ID", "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI",
    "south carolina": "SC", "south dakota": "SD", "tennessee": "TN", "texas": "TX",
    "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}
STATE_CODES = set(STATES.values())
_PREFIXES = {"st": "saint", "ste": "sainte", "mt": "mount", "ft": "fort"}
# "New York" the city is "New York City" in GeoNames.
_ALIASES = {("newyork", "NY"): "newyorkcity", ("newyork", None): "newyorkcity"}
_LATLON = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")


@dataclass(frozen=True)
class Location:
    label: str
    latitude: float
    longitude: float


def normalize(name):
    """'St. Louis' and 'Saint Louis' -> 'saintlouis'."""
    words = re.sub(r"[^a-z0-9 ]", "", name.lower().replace("-", " ")).split()
    if len(words) > 1:
        words[0] = _PREFIXES.get(words[0], words[0])
    return "".join(words)


def geocode(text):
    """Resolve text to a Location, using the network only for street addresses."""
    text = " ".join(text.split())
    if match := _LATLON.match(text):
        return _from_coordinates(float(match[1]), float(match[2]))
    if re.fullmatch(r"\d{5}(-\d{4})?", text):
        place = Place.objects.filter(zip_code=text[:5]).first()
        if place is None:
            raise LocationNotFound(f"Unknown US ZIP code '{text}'.")
        return Location(f"{place} {place.zip_code}", place.latitude, place.longitude)
    if location := _from_city(text):
        return location
    if not _names_us_state(text):
        # Nominatim only searches the USA, so it would match "Kathmandu" to a
        # business in Kentucky and "Toronto, ON" to a street in Indiana.
        raise LocationNotFound(
            f"'{text}' was not recognised as a place in the USA. Use a city, ZIP "
            "code or address that ends with a US state, for example 'Austin, TX'."
        )
    return _from_nominatim(text)


def _from_coordinates(lat, lon):
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise LocationNotFound("Coordinates must be 'latitude,longitude'.")
    nearby = Place.objects.filter(
        latitude__range=(lat - 0.75, lat + 0.75), longitude__range=(lon - 1, lon + 1)
    )
    nearest = min(
        nearby,
        key=lambda p: haversine(lat, lon, p.latitude, p.longitude),
        default=None,
    )
    if nearest is None:
        raise LocationNotFound(f"'{lat},{lon}' is not within the USA.")
    return Location(f"{lat},{lon} (near {nearest})", lat, lon)


def _names_us_state(text):
    """True if the text ends with a US state, optionally followed by a ZIP."""
    text = re.sub(r",?\s*\d{5}(-\d{4})?$", "", _strip_country(text))
    return _split_state(text)[1] is not None


def _strip_country(text):
    return re.sub(r",?\s+(USA|US|United States)\.?$", "", text, flags=re.I).strip(" ,")


def _split_state(text):
    text = _strip_country(text)
    if "," in text:
        city, _, state = text.rpartition(",")
        state = state.strip().lower()
        code = STATES.get(state) or state.upper()
        return (city.strip(), code) if code in STATE_CODES else (text, None)
    city, _, last = text.rpartition(" ")
    if city and last.upper() in STATE_CODES:  # "Dallas TX"
        return city, last.upper()
    return text, None


def _from_city(text):
    city, state = _split_state(text)
    if "," in city:
        return None
    key = normalize(city)
    key = _ALIASES.get((key, state), key)
    places = Place.objects.filter(key=key)
    if state:
        places = places.filter(state=state)
    # Without a state the most populous match wins; the response echoes the choice.
    place = places.order_by("-population", "id").first()
    return place and Location(str(place), place.latitude, place.longitude)


def _from_nominatim(text):
    cache_key = "geocode:" + text.lower().encode("utf-8").hex()[:200]
    if cached := cache.get(cache_key):
        return cached
    try:
        response = requests.get(
            settings.NOMINATIM_URL,
            params={"q": text, "format": "jsonv2", "limit": 1, "countrycodes": "us"},
            headers={"User-Agent": settings.HTTP_USER_AGENT},
            timeout=settings.HTTP_TIMEOUT,
        )
        response.raise_for_status()
        results = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise UpstreamError("The geocoding service is unavailable.") from exc
    if not results:
        raise LocationNotFound(f"Could not find '{text}' in the USA.")
    hit = results[0]
    location = Location(hit["display_name"], float(hit["lat"]), float(hit["lon"]))
    cache.set(cache_key, location)
    return location
