"""India. Sources checked 29 Nov 2026.

- 112: MHA "ERSS 2.0 Guidelines" (Jan 2026) - "nationwide single emergency number", implemented in all States/UTs.
- Tele-MANAS: DGHS National Mental Health Programme page - "toll-free helpline number 1800-89-14416 or short code
  14416", 24x7, all States/UTs.
108/102 ambulance numbers are run by individual states (the ERSS guidelines describe 108 as regional) and are NOT
listed. Add a state-specific number only after checking that state's official source.
"""
from app.regions import EMERGENCY, MENTAL_HEALTH, Region, Resource

ERSS = "https://www.mha.gov.in/files/inline-documents/GuidelinesERSS20_03112026.pdf"
DGHS = "https://dghs.mohfw.gov.in/national-mental-health-programme.php"

REGION = Region(
    code="IN", name="India", locales=("te-IN", "hi-IN", "en-IN"), distance_unit="km",
    timezones=("Asia/Kolkata", "Asia/Calcutta"),
    postal_label="PIN code", postal_pattern=r"[1-9][0-9]{5}", maps_region="in",
    disclaimer="General health information only, not a diagnosis. In an emergency call 112.",
    resources=(
        Resource("IN", EMERGENCY, "Call 112", "112",
                 "India's national emergency number (police, fire and medical help).",
                 "All States and Union Territories of India", ERSS, "2026-11-29",
                 not_for="This app cannot call 112 for you."),
        Resource("IN", MENTAL_HEALTH, "Tele-MANAS 14416", "14416",
                 "Free 24x7 tele-mental-health support and counselling (Tele-MANAS, Government of India).",
                 "All States and Union Territories of India", DGHS, "2026-11-29", alt="1800-89-14416",
                 say="Tele MANAS 14416",
                 not_for="It is not an ambulance service; call 112 if someone is in immediate danger."),
    ),
)
