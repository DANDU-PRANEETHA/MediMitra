"""United States. Each Resource cites the official page it was checked on (29 Nov 2026)."""
from app.regions import EMERGENCY, MENTAL_HEALTH, Region, Resource

REGION = Region(
    code="US", name="United States", locales=("en-US", "es-US"), distance_unit="mi",
    timezones=("America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles", "America/Phoenix",
               "America/Anchorage", "America/Adak", "Pacific/Honolulu", "America/Detroit", "America/Boise",
               "America/Indiana/Indianapolis", "America/Kentucky/Louisville", "America/Juneau"),
    postal_label="ZIP code", postal_pattern=r"[0-9]{5}(-[0-9]{4})?", maps_region="us",
    disclaimer="General health information only, not a diagnosis. In an emergency call 911.",
    resources=(
        Resource("US", EMERGENCY, "Call 911", "911",
                 "US emergency number: 'If you need emergency assistance, dial 911 immediately' (911.gov). "
                 "Text-to-911 is not available everywhere; call if you can.",
                 "United States", "https://www.911.gov/calling-911/frequently-asked-questions/", "2026-11-29",
                 not_for="This app cannot call 911 for you."),
        Resource("US", MENTAL_HEALTH, "988 Lifeline", "988",
                 "988 Suicide & Crisis Lifeline: free, confidential, 24/7 support by call, text or chat for "
                 "suicidal thoughts, mental-health or substance-use crises; you do not have to be suicidal to call.",
                 "United States and its territories", "https://988lifeline.org/get-help/", "2026-11-29",
                 channels=("call", "text", "chat"), say="988",
                 not_for="Not an ambulance: call 911 for a medical emergency. 988 contacts 911 only when risk of "
                         "harm is imminent."),
    ),
)
