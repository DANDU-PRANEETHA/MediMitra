"""Country-aware configuration: emergency and support contacts, postal formats, units, time zones, map providers.

One module per region (india.py, uk.py, us.py, international.py). Nothing else in the app hardcodes a phone number:
safety messages, the AI prompt, emergency cards and the UI footer all read from here.

Rules for adding a country:
- every Resource needs an official source URL and the date it was checked (`verified`);
- never add a number that was not confirmed on an official source; leave the country unconfigured instead,
  and the international fallback ("call your local emergency number") is used;
- say exactly what a helpline is for (`purpose`) and what it is not for (`not_for`).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

# Resource kinds
EMERGENCY = "emergency"                  # life-threatening: ambulance / police / fire
URGENT_MEDICAL = "urgent_medical"        # urgent but not life-threatening medical advice (e.g. NHS 111)
MENTAL_HEALTH = "mental_health"          # crisis / emotional support lines (not ambulances)


@dataclass(frozen=True)
class Resource:
    country: str
    kind: str
    label: str              # short button text, e.g. "Call 999"
    number: str             # dialable for tel: links
    purpose: str
    scope: str              # where it works
    source: str             # official URL
    verified: str           # ISO date the source was checked
    alt: str = ""           # alternative number
    channels: tuple[str, ...] = ("call",)
    not_for: str = ""       # what it does NOT do
    say: str = ""           # how to say it inside a sentence ("Tele MANAS on 14416"); defaults to label


@dataclass(frozen=True)
class Region:
    code: str               # ISO 3166-1 alpha-2, or "INTL"
    name: str
    locales: tuple[str, ...]  # BCP-47 locales commonly used there
    distance_unit: str      # "km" or "mi"
    timezones: tuple[str, ...]  # IANA zones used only to SUGGEST the region; the person can change it
    postal_label: str = ""
    postal_pattern: str = ""  # full-match regex on the upper-cased, trimmed input
    maps_region: str = ""   # Google region bias (ccTLD); "" = none
    disclaimer: str = ""
    resources: tuple[Resource, ...] = field(default_factory=tuple)

    @property
    def configured(self) -> bool:
        return self.code != "INTL"

    def emergency(self) -> Resource | None:
        return next((r for r in self.resources if r.kind == EMERGENCY), None)

    def of_kind(self, kind: str) -> list[Resource]:
        return [r for r in self.resources if r.kind == kind]

    def postal_match(self, text: str) -> str | None:
        if not self.postal_pattern:
            return None
        t = " ".join(text.upper().split())
        return t if re.fullmatch(self.postal_pattern, t) else None

    def emergency_buttons(self) -> list[dict[str, str]]:
        e = self.emergency()
        return [{"label": e.label, "tel": e.number, "kind": "emergency"}] if e else []

    def crisis_buttons(self) -> list[dict[str, str]]:
        out = [{"label": r.label, "tel": r.number, "kind": "support"} for r in self.of_kind(MENTAL_HEALTH)]
        e = self.emergency()
        if e:
            out.append({"label": f"{e.label} if in danger now", "tel": e.number, "kind": "emergency"})
        return out

    def public(self) -> dict:
        d = asdict(self)
        d["configured"] = self.configured
        return d

    def prompt_note(self) -> str:
        """Facts for the AI. The AI must use only these numbers."""
        if not self.configured:
            return ("The person's country is not known or not configured. Do NOT give any emergency or helpline "
                    "number; tell them to call their local emergency number or go to the nearest emergency department.")
        parts = [f"The person is in {self.name}."]
        for r in self.resources:
            parts.append(f"{r.label}: {r.purpose}" + (f" Not for: {r.not_for}." if r.not_for else "")
                         + f" Scope: {r.scope}.")
        parts.append("Use only these numbers; never give other phone numbers. Distances in "
                     + ("miles." if self.distance_unit == "mi" else "kilometres."))
        return " ".join(parts)


from app.regions import india, international, uk, us  # noqa: E402  (modules use the classes above)

REGIONS: dict[str, Region] = {r.code: r for r in (india.REGION, uk.REGION, us.REGION)}
INTERNATIONAL: Region = international.REGION
ALIASES = {"UK": "GB"}

LISTINGS_NOTE = ("These are map listings. Whether a hospital has a 24-hour emergency department or a specialist is "
                 "not verified - call the hospital first, or your emergency number in an emergency.")


def get_region(code: str | None) -> Region:
    c = (code or "").strip().upper()
    c = ALIASES.get(c, c)
    return REGIONS.get(c, INTERNATIONAL)


def all_regions() -> list[dict]:
    return [r.public() for r in (*REGIONS.values(), INTERNATIONAL)]


def detect_postal(text: str) -> tuple[str, str] | None:
    """(country code, normalised postal code) if the text is exactly a postcode of a configured country."""
    for r in REGIONS.values():
        m = r.postal_match(text.replace(" ", "") if r.code in ("IN", "US") else text)
        if m:
            return r.code, m
    return None
