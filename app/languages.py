"""Which languages work end to end, per provider (checked 29 Nov 2026 against provider docs).

A language is only offered in the UI when every step works AND has been tested live: speech-to-text (Sarvam
Saaras), answer generation (Gemini), text-to-speech (Sarvam Bulbul). Others are listed with their gap so nobody
mistakes "the provider has it" for "the app supports it".

Sources:
- Sarvam STT: https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe (22 Indian languages + en-IN;
  saaras:v4 also recognises "Global English accents"; language "unknown" = auto-detect).
- Sarvam TTS: https://docs.sarvam.ai/api-reference-docs/text-to-speech/convert (11 codes: bn, en, gu, hi, kn, ml,
  mr, od, pa, ta, te - all "-IN"; English voices are Indian English).
- Gemini: answers in many languages; Google's general language list could not be fetched (the Live API page lists
  99 languages). Treated as "works, verify per language".
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

FULL = "supported"          # offered in the UI; tested live end to end
PARTIAL = "partial"         # works with a known limitation (stated)
PROVIDER_ONLY = "not enabled"  # provider supports it; MediMitra has not enabled or tested it
NONE = "unsupported"        # at least one step has no provider support


@dataclass(frozen=True)
class Language:
    code: str
    label: str
    stt: str
    llm: str
    tts: str
    status: str
    note: str = ""


LANGUAGES: tuple[Language, ...] = (
    Language("te-IN", "తెలుగు (Telugu)", "sarvam", "gemini", "sarvam", FULL),
    Language("hi-IN", "हिन्दी (Hindi)", "sarvam", "gemini", "sarvam", FULL),
    Language("en-IN", "English", "sarvam", "gemini", "sarvam", PARTIAL,
             "Recognition handles global English accents (saaras:v4); the spoken voice has an Indian English "
             "accent - there is no UK/US voice with the current provider."),
    Language("mix", "Tenglish (Telugu-English mix)", "sarvam", "gemini", "sarvam", FULL),
    *(Language(c, n, "sarvam", "gemini", "sarvam", PROVIDER_ONLY,
               "Provider supports it; prompts, safety phrases and voice not yet tested.")
      for c, n in (("ta-IN", "Tamil"), ("kn-IN", "Kannada"), ("ml-IN", "Malayalam"), ("bn-IN", "Bengali"),
                   ("mr-IN", "Marathi"), ("gu-IN", "Gujarati"), ("pa-IN", "Punjabi"), ("od-IN", "Odia"))),
    Language("ur-IN", "Urdu", "sarvam", "gemini", "none", NONE, "Sarvam text-to-speech has no Urdu voice."),
    *(Language(c, n, "none", "gemini", "none", NONE, "No speech-to-text or voice with the current provider.")
      for c, n in (("es", "Spanish"), ("fr", "French"), ("ar", "Arabic"), ("pt", "Portuguese"),
                   ("de", "German"), ("zh", "Chinese"))),
)

UI_CODES = ("auto",) + tuple(x.code for x in LANGUAGES if x.status in (FULL, PARTIAL))


def table() -> list[dict]:
    return [asdict(x) for x in LANGUAGES]
