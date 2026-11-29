"""Nearby doctor and hospital finder.

With GOOGLE_MAPS_API_KEY: Google Places API (New) text search, ranked by rating, review count and distance.
Without it: OpenStreetMap (Nominatim) named places, clearly labelled as limited data.
Always: a Google Maps search link that opens real results for the same query (no key needed).
Results are public business listings, not endorsements; the UI says so.
"""
import asyncio
import math
import re
import time
from dataclasses import asdict, dataclass, field
from urllib.parse import quote_plus

import httpx

from app.config import Settings, key_ok
from app.regions import detect_postal, get_region

SPECIALTIES = {
    "general physician": "general physician",
    "general medicine": "general physician",
    "cardiologist": "cardiologist",
    "pulmonologist": "pulmonologist",
    "gastroenterologist": "gastroenterologist",
    "orthopedic": "orthopedic doctor",
    "ent": "ENT specialist",
    "neurologist": "neurologist",
    "dermatologist": "dermatologist",
    "gynecologist": "gynecologist",
    "pediatrician": "pediatrician",
    "ophthalmologist": "eye hospital",
    "dentist": "dentist",
    "psychiatrist": "psychiatrist",
    "endocrinologist": "diabetologist endocrinologist",
    "nephrologist": "nephrologist",
    "urologist": "urologist",
    "oncologist": "oncologist",
    "emergency": "hospital emergency",
    # everyday words people (and the model) use
    "skin": "dermatologist", "heart": "cardiologist", "child": "pediatrician", "kids": "pediatrician",
    "baby": "pediatrician", "eye": "eye hospital", "teeth": "dentist", "tooth": "dentist", "bone": "orthopedic doctor",
    "ortho": "orthopedic doctor", "ear": "ENT specialist", "nose": "ENT specialist", "throat": "ENT specialist",
    "women": "gynecologist", "pregnan": "gynecologist", "gynaec": "gynecologist", "gynec": "gynecologist",
    "obstetric": "gynecologist",
    "diabet": "diabetologist endocrinologist",
    "sugar": "diabetologist endocrinologist", "thyroid": "diabetologist endocrinologist", "kidney": "nephrologist",
    "stomach": "gastroenterologist", "lung": "pulmonologist", "chest": "pulmonologist", "brain": "neurologist",
    "nerve": "neurologist", "mental": "psychiatrist", "cancer": "oncologist", "physician": "general physician",
    "doctor": "general physician",
}


@dataclass
class Place:
    name: str
    address: str
    lat: float
    lng: float
    distance_km: float
    rating: float | None = None
    reviews: int | None = None
    phone: str | None = None
    maps_url: str | None = None
    open_now: bool | None = None


@dataclass
class DoctorSearch:
    specialty: str
    query: str
    radius_km: int
    center: dict
    source: str
    places: list[Place] = field(default_factory=list)
    maps_search_url: str = ""
    note: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        return d


@dataclass
class GeoResult:
    lat: float
    lng: float
    label: str
    country: str      # ISO 3166-1 alpha-2 (upper case), "" if the provider did not say
    kind: str         # "postal" | "place" | "gps"


def valid_coords(lat: float, lng: float) -> bool:
    return -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0


def short_address(a: dict, name: str = "") -> str:
    """Short address from OSM address parts: road, locality, town/city, district/county, state, postcode."""
    parts = [a.get("road"), a.get("neighbourhood") or a.get("suburb"),
             a.get("city") or a.get("town") or a.get("village"), a.get("state_district") or a.get("county"),
             a.get("state")]
    out: list[str] = []
    for x in parts:
        if x and x != name and x not in out:
            out.append(x)
    text = ", ".join(out)
    if a.get("postcode"):
        text = f"{text} {a['postcode']}".strip()
    return text


def haversine_km(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = math.radians(b_lat - a_lat), math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def normalize_specialty(s: str | None) -> str:
    k = (s or "general physician").strip().lower()
    for key, q in SPECIALTIES.items():  # exact specialties first, then everyday words, then plain "doctor"
        if key in k and (len(key) > 3 or re.search(rf"\b{re.escape(key)}\b", k)):
            return q
    return k or "general physician"


def score(p: Place, radius_km: float) -> float:
    """Quality first (Bayesian-damped rating x review volume), then nearness."""
    rating = p.rating or 0.0
    n = p.reviews or 0
    damped = (rating * n + 3.5 * 10) / (n + 10)  # pull ratings with few reviews toward 3.5
    volume = math.log10(1 + n)
    near = 1 - min(p.distance_km / max(radius_km, 1), 1)
    return damped * 2 + volume + near * 1.5


class DoctorFinder:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.s = settings
        self._client = client
        self._last_nominatim = 0.0
        self._lock = asyncio.Lock()

    async def _req(self, method: str, url: str, **kw) -> httpx.Response:
        if self._client is not None:
            return await self._client.request(method, url, **kw)
        async with httpx.AsyncClient(timeout=15) as c:
            return await c.request(method, url, **kw)

    async def _nominatim(self, params: dict) -> list[dict]:
        # Public Nominatim allows at most 1 request per second and needs a User-Agent.
        async with self._lock:
            wait = 1.05 - (time.monotonic() - self._last_nominatim)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_nominatim = time.monotonic()
            r = await self._req("GET", "https://nominatim.openstreetmap.org/search",
                                params={"format": "jsonv2", **params},
                                headers={"User-Agent": self.s.nominatim_user_agent})
        r.raise_for_status()
        return r.json()

    async def geocode(self, place: str, country_hint: str = "") -> GeoResult | None:
        """Town, city, area or postcode anywhere in the world -> coordinates and country.

        Postcodes of configured countries (India PIN, UK postcode, US ZIP) are looked up as postcodes of that
        country. `country_hint` (ISO code) is tried first for free text, then a worldwide search.
        """
        place = " ".join((place or "").split())[:120]
        if not place:
            return None
        postal = detect_postal(place)
        hint = (postal[0] if postal else country_hint or "").upper()
        hint = "" if hint == "INTL" else hint
        if key_ok(self.s.google_maps_api_key):
            params = {"key": self.s.google_maps_api_key}
            if postal:
                params["components"] = f"country:{postal[0]}|postal_code:{postal[1]}"
            else:
                params["address"] = place
                if hint:
                    params["region"] = get_region(hint).maps_region or hint.lower()
            r = await self._req("GET", "https://maps.googleapis.com/maps/api/geocode/json", params=params)
            for res in r.json().get("results") or []:
                loc = res["geometry"]["location"]
                cc = next((c.get("short_name", "") for c in res.get("address_components", [])
                           if "country" in c.get("types", [])), "")
                return GeoResult(loc["lat"], loc["lng"], res.get("formatted_address", place), cc.upper(),
                                 "postal" if postal else "place")
        if postal:
            attempts = [{"postalcode": postal[1], "countrycodes": postal[0].lower()}]
        else:
            attempts = ([{"q": place, "countrycodes": hint.lower()}] if hint else []) + [{"q": place}]
        for q in attempts:
            for res in await self._nominatim({**q, "limit": 1, "addressdetails": 1}):
                a = res.get("address") or {}
                label = short_address(a) or res.get("display_name", place)
                if postal:
                    pl = get_region(postal[0]).postal_label
                    label = f"{pl[:1].upper()}{pl[1:]} {postal[1]}, {label}"
                return GeoResult(float(res["lat"]), float(res["lon"]), label, str(a.get("country_code", "")).upper(),
                                 "postal" if postal else "place")
        return None

    async def reverse(self, lat: float, lng: float) -> GeoResult | None:
        """GPS coordinates -> country and a short area name (for emergency numbers and display)."""
        if not valid_coords(lat, lng):
            return None
        if key_ok(self.s.google_maps_api_key):
            r = await self._req("GET", "https://maps.googleapis.com/maps/api/geocode/json",
                                params={"latlng": f"{lat},{lng}", "key": self.s.google_maps_api_key,
                                        "result_type": "locality|administrative_area_level_2|country"})
            for res in r.json().get("results") or []:
                cc = next((c.get("short_name", "") for c in res.get("address_components", [])
                           if "country" in c.get("types", [])), "")
                return GeoResult(lat, lng, res.get("formatted_address", ""), cc.upper(), "gps")
        r = await self._req("GET", "https://nominatim.openstreetmap.org/reverse",
                            params={"format": "jsonv2", "lat": lat, "lon": lng, "zoom": 10, "addressdetails": 1},
                            headers={"User-Agent": self.s.nominatim_user_agent})
        if r.status_code != 200:
            return None
        body = r.json()
        if "error" in body:
            return None
        a = body.get("address") or {}
        return GeoResult(lat, lng, short_address(a) or body.get("display_name", ""),
                         str(a.get("country_code", "")).upper(), "gps")

    @staticmethod
    def maps_link(query: str, lat: float, lng: float) -> str:
        return f"https://www.google.com/maps/search/?api=1&query={quote_plus(f'{query} near {lat:.5f},{lng:.5f}')}"

    async def search(self, specialty: str, lat: float, lng: float, radius_km: int = 25,
                     limit: int = 5, country: str = "") -> DoctorSearch:
        radius_km = max(2, min(int(radius_km or 25), 100))
        query = normalize_specialty(specialty)
        result = DoctorSearch(specialty=specialty or "general physician", query=query, radius_km=radius_km,
                              center={"lat": lat, "lng": lng}, source="",
                              maps_search_url=self.maps_link(query, lat, lng))
        try:
            if key_ok(self.s.google_maps_api_key):
                result.places = await self._google(query, lat, lng, radius_km, country)
                result.source = "Google Maps"
            else:
                result.places = await self._osm(query, lat, lng, radius_km)
                result.source = "OpenStreetMap (limited data; add GOOGLE_MAPS_API_KEY for ratings)"
        except (httpx.HTTPError, ValueError, KeyError) as e:
            result.source = "unavailable"
            result.note = f"Live listing search failed ({type(e).__name__}); open the Google Maps link instead."
        result.places = result.places[:limit]
        if not result.places and not result.note:
            result.note = "No listings found in this radius; try a bigger radius or open Google Maps."
        return result

    async def _google(self, query: str, lat: float, lng: float, radius_km: int, country: str = "") -> list[Place]:
        # A circle bias is capped at 50 km by the API, so larger radii use a rectangle restriction.
        if radius_km <= 50:
            area = {"locationBias": {"circle": {"center": {"latitude": lat, "longitude": lng},
                                                "radius": radius_km * 1000.0}}}
        else:
            dlat = radius_km / 111.0
            dlng = radius_km / (111.0 * max(math.cos(math.radians(lat)), 0.2))
            area = {"locationRestriction": {"rectangle": {
                "low": {"latitude": lat - dlat, "longitude": lng - dlng},
                "high": {"latitude": lat + dlat, "longitude": lng + dlng}}}}
        fields = ("places.displayName,places.formattedAddress,places.location,places.rating,"
                  "places.userRatingCount,places.nationalPhoneNumber,places.googleMapsUri,"
                  "places.businessStatus,places.currentOpeningHours.openNow")
        r = await self._req("POST", "https://places.googleapis.com/v1/places:searchText",
                            headers={"X-Goog-Api-Key": self.s.google_maps_api_key, "X-Goog-FieldMask": fields},
                            json={"textQuery": query, "maxResultCount": 20, "languageCode": "en",
                                  **({"regionCode": country} if country and country != "INTL" else {}), **area})
        r.raise_for_status()
        out: list[Place] = []
        for p in r.json().get("places", []):
            if p.get("businessStatus") not in (None, "OPERATIONAL"):
                continue
            loc = p.get("location") or {}
            if "latitude" not in loc:
                continue
            d = haversine_km(lat, lng, loc["latitude"], loc["longitude"])
            if d > radius_km:
                continue
            out.append(Place(name=(p.get("displayName") or {}).get("text", "Unnamed"),
                             address=p.get("formattedAddress", ""), lat=loc["latitude"], lng=loc["longitude"],
                             distance_km=round(d, 1), rating=p.get("rating"), reviews=p.get("userRatingCount"),
                             phone=p.get("nationalPhoneNumber"), maps_url=p.get("googleMapsUri"),
                             open_now=(p.get("currentOpeningHours") or {}).get("openNow")))
        out.sort(key=lambda x: score(x, radius_km), reverse=True)
        return out

    async def _osm(self, query: str, lat: float, lng: float, radius_km: int) -> list[Place]:
        dlat = radius_km / 111.0
        dlng = radius_km / (111.0 * max(math.cos(math.radians(lat)), 0.2))
        box = f"{lng - dlng},{lat + dlat},{lng + dlng},{lat - dlat}"
        terms = [query] + ([] if "hospital" in query else ["hospital"])
        seen: set[str] = set()
        out: list[Place] = []
        for term in terms:
            for p in await self._nominatim({"q": term, "limit": 40, "viewbox": box, "bounded": 1,
                                            "extratags": 1, "addressdetails": 1}):
                name = (p.get("name") or "").strip()
                if len(name) < 4 or name.lower() in ("hospital", "clinic", "#hospital") or name in seen:
                    continue
                seen.add(name)
                plat, plng = float(p["lat"]), float(p["lon"])
                d = haversine_km(lat, lng, plat, plng)
                if d > radius_km:
                    continue
                tags = p.get("extratags") or {}
                addr = short_address(p.get("address") or {}, name) or p.get("display_name", "")
                out.append(Place(name=name, address=addr, lat=plat, lng=plng,
                                 distance_km=round(d, 1), phone=tags.get("phone") or tags.get("contact:phone"),
                                 maps_url=self.maps_link(name, plat, plng)))
            if len(out) >= 5:
                break
        out.sort(key=lambda x: x.distance_km)
        return out
