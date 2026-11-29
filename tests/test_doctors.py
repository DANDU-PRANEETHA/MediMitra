import asyncio

import httpx

from app.config import Settings
from app.doctors import DoctorFinder, Place, haversine_km, normalize_specialty, score

GUNTUR = (16.3067, 80.4365)


def finder(handler, **kw) -> DoctorFinder:
    s = Settings(_env_file=None, google_maps_api_key=kw.get("maps", ""))
    f = DoctorFinder(s, client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    f._last_nominatim = -10.0
    return f


def test_haversine_known_distance():
    # Guntur to Vijayawada is roughly 30 km apart.
    assert 25 < haversine_km(*GUNTUR, 16.5062, 80.6480) < 35


def test_specialty_normalisation():
    assert "dermatolog" in normalize_specialty("skin doctor")
    assert normalize_specialty("") != ""


def test_score_prefers_well_reviewed_over_few_perfect_reviews():
    many = Place("A", "", 0, 0, distance_km=5, rating=4.6, reviews=900)
    few = Place("B", "", 0, 0, distance_km=2, rating=5.0, reviews=2)
    assert score(many, 25) > score(few, 25)


def test_google_results_filtered_and_ranked():
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["X-Goog-Api-Key"] == "k-test"
        return httpx.Response(200, json={"places": [
            {"displayName": {"text": "Few Reviews Clinic"}, "location": {"latitude": 16.31, "longitude": 80.44},
             "rating": 5.0, "userRatingCount": 3},
            {"displayName": {"text": "Trusted Hospital"}, "location": {"latitude": 16.33, "longitude": 80.45},
             "rating": 4.5, "userRatingCount": 1200, "nationalPhoneNumber": "0863 222"},
            {"displayName": {"text": "Closed Place"}, "location": {"latitude": 16.30, "longitude": 80.43},
             "businessStatus": "CLOSED_PERMANENTLY", "rating": 4.9, "userRatingCount": 500},
            {"displayName": {"text": "Far Away"}, "location": {"latitude": 17.5, "longitude": 78.4},
             "rating": 4.9, "userRatingCount": 5000},
        ]})

    res = asyncio.run(finder(handler, maps="k-test").search("cardiologist", *GUNTUR, radius_km=25))
    names = [p.name for p in res.places]
    assert res.source == "Google Maps"
    assert names == ["Trusted Hospital", "Few Reviews Clinic"]
    assert "google.com/maps" in res.maps_search_url


def test_radius_over_50_uses_rectangle_restriction():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        import json
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"places": []})

    res = asyncio.run(finder(handler, maps="k-test").search("ent", *GUNTUR, radius_km=100))
    assert "locationRestriction" in seen and res.radius_km == 100
    assert res.note  # tells the person nothing was found


def test_osm_fallback_skips_unnamed_and_sorts_by_distance():
    def handler(req: httpx.Request) -> httpx.Response:
        assert "nominatim" in req.url.host and req.headers["User-Agent"]
        return httpx.Response(200, json=[
            {"name": "", "lat": "16.31", "lon": "80.44"},
            {"name": "Far Care Hospital", "lat": "16.40", "lon": "80.50", "extratags": {"phone": "123"}},
            {"name": "Near Clinic", "lat": "16.307", "lon": "80.437"},
        ])

    res = asyncio.run(finder(handler).search("general physician", *GUNTUR, radius_km=25))
    assert [p.name for p in res.places] == ["Near Clinic", "Far Care Hospital"]
    assert res.places[1].phone == "123"
    assert "OpenStreetMap" in res.source


def test_network_failure_returns_maps_link_not_crash():
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    res = asyncio.run(finder(handler).search("dentist", *GUNTUR))
    assert res.source == "unavailable" and res.places == [] and res.maps_search_url
