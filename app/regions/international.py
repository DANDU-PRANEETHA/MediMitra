"""Fallback for unknown or not-yet-configured countries: no phone numbers are guessed."""
from app.regions import Region

REGION = Region(
    code="INTL", name="Other country", locales=("en",), distance_unit="km", timezones=(),
    disclaimer="General health information only, not a diagnosis. In an emergency call your local emergency number.",
)
