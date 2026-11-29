"""United Kingdom. Each Resource cites the official page it was checked on (29 Nov 2026).

NHS 111 differs by nation: England (NHS 111), Scotland (NHS 24 111), Wales (NHS 111 Wales). Northern Ireland's
nidirect pages do not mention 111 and point to GP out-of-hours, so 111 is NOT offered as UK-wide.
"""
from app.regions import EMERGENCY, MENTAL_HEALTH, URGENT_MEDICAL, Region, Resource

REGION = Region(
    code="GB", name="United Kingdom", locales=("en-GB",), distance_unit="mi",
    timezones=("Europe/London", "Europe/Belfast"),
    postal_label="postcode", postal_pattern=r"[A-Z]{1,2}[0-9][A-Z0-9]? ?[0-9][A-Z]{2}", maps_region="uk",
    disclaimer="General health information only, not a diagnosis. In an emergency call 999.",
    resources=(
        Resource("GB", EMERGENCY, "Call 999", "999",
                 "UK national emergency number for life-threatening emergencies (ambulance, police, fire, "
                 "coastguard). 112 also works in the UK.",
                 "England, Scotland, Wales and Northern Ireland",
                 "https://www.gov.uk/guidance/999-and-112-the-uks-national-emergency-numbers", "2026-11-29",
                 not_for="This app cannot call 999 for you."),
        Resource("GB", URGENT_MEDICAL, "NHS 111", "111",
                 "Free NHS line, 24 hours a day, when you think you need medical help right now but it is not "
                 "life-threatening. In England it also has a mental-health option.",
                 "England, Scotland (NHS 24 111) and Wales (NHS 111 Wales); not Northern Ireland, where nidirect "
                 "points to GP out-of-hours",
                 "https://www.england.nhs.uk/urgent-emergency-care/nhs-111/", "2026-11-29",
                 channels=("call", "online"), not_for="Not for life-threatening emergencies - call 999."),
        Resource("GB", MENTAL_HEALTH, "Samaritans 116 123", "116123",
                 "Samaritans (charity): free, 24 hours a day, someone to talk to if you are struggling.",
                 "United Kingdom and Ireland", "https://www.samaritans.org/how-we-can-help/contact-samaritan/",
                 "2026-11-29", say="Samaritans on 116 123",
                 not_for="Not an emergency service; call 999 if someone is in immediate danger."),
    ),
)
