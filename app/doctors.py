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

    async def geocode(self, place: str) -> tuple[float, float, str] | None:
        """Turn a spoken place name ("Guntur", "Kukatpally Hyderabad") into coordinates."""
        place = (place or "").strip()
        if not place:
            return None
        if key_ok(self.s.google_maps_api_key):
            r = await self._req("GET", "https://maps.googleapis.com/maps/api/geocode/json",
                                params={"address": place, "region": "in", "key": self.s.google_maps_api_key})
            res = r.json().get("results") or []
            if res:
                loc = res[0]["geometry"]["location"]
                return loc["lat"], loc["lng"], res[0].get("formatted_address", place)
        res = await self._nominatim({"q": place, "limit": 1, "countrycodes": "in"})
        if res:
            return float(res[0]["lat"]), float(res[0]["lon"]), res[0].get("display_name", place)
        return None

    @staticmethod
    def maps_link(query: str, lat: float, lng: float) -> str:
        return f"https://www.google.com/maps/search/?api=1&query={quote_plus(f'{query} near {lat:.5f},{lng:.5f}')}"

    async def search(self, specialty: str, lat: float, lng: float, radius_km: int = 25,
                     limit: int = 5) -> DoctorSearch:
        radius_km = max(2, min(int(radius_km or 25), 100))
        query = normalize_specialty(specialty)
        result = DoctorSearch(specialty=specialty or "general physician", query=query, radius_km=radius_km,
                              center={"lat": lat, "lng": lng}, source="",
                              maps_search_url=self.maps_link(query, lat, lng))
        try:
            if key_ok(self.s.google_maps_api_key):
                result.places = await self._google(query, lat, lng, radius_km)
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

    async def _google(self, query: str, lat: float, lng: float, radius_km: int) -> list[Place]:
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
                                  "regionCode": "IN", **area})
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
                                            "extratags": 1, "addressdetails": 0}):
                name = (p.get("name") or "").strip()
                if len(name) < 4 or name.lower() in ("hospital", "clinic", "#hospital") or name in seen:
                    continue
                seen.add(name)
                plat, plng = float(p["lat"]), float(p["lon"])
                d = haversine_km(lat, lng, plat, plng)
                if d > radius_km:
                    continue
                tags = p.get("extratags") or {}
                out.append(Place(name=name, address=p.get("display_name", ""), lat=plat, lng=plng,
                                 distance_km=round(d, 1), phone=tags.get("phone") or tags.get("contact:phone"),
                                 maps_url=self.maps_link(name, plat, plng)))
            if len(out) >= 5:
                break
        out.sort(key=lambda x: x.distance_km)
        return out
