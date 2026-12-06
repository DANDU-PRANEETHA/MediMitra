"""Deterministic red-flag detection on what the PATIENT said (never on the assistant's own words).

Adapted from the co-founder's rule list, with two fixes:
- it runs only on patient text, so the assistant asking "any chest pain?" cannot trigger it;
- a negation next to the phrase ("no chest pain", "chest pain ledu", "ఛాతీ నొప్పి లేదు") is ignored. The negator has to
  sit next to the phrase inside the same clause: "no, I have chest pain" and "chest pain nahi ja raha" still trigger.
It errs on the side of escalating: any non-negated mention triggers the alert.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.regions import Region

RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Chest pain or pressure", (
        "chest pain", "chest tightness", "chest pressure", "pain in chest", "pain in my chest", "heart pain",
        "heart attack", "ఛాతీ నొప్పి", "ఛాతి నొప్పి", "గుండె నొప్పి", "chati noppi", "chaati noppi",
        "gunde noppi", "सीने में दर्द", "seene mein dard", "chhati mein dard")),
    ("Severe breathing difficulty", (
        "difficulty breathing", "can't breathe", "cannot breathe", "unable to breathe", "not able to breathe",
        "gasping", "severe breathlessness", "not breathing", "stopped breathing", "no pulse", "blue lips",
        "lips turning blue", "shortness of breath", "breathing problem", "cant breathe",
        "can not breathe", "struggling to breathe",
        "trouble breathing", "hard to breathe", "ఊపిరి తీసుకోలేక", "శ్వాస తీసుకోలేక", "सांस नहीं ले पा",
        "శ్వాస తీసుకోవడం కష్టం", "శ్వాస ఆడటం లేదు", "ఊపిరి ఆడటం లేదు", "oopiri aadadam ledu", "swasa kashtam",
        "सांस लेने में तकलीफ", "सांस नहीं आ", "saans lene mein takleef")),
    ("Loss of consciousness or seizure", (
        "unconscious", "passed out", "fainted", "unresponsive", "not responding to us", "not responding to me",
        "not responding when", "not waking up", "won't wake up", "seizure",
        "convulsion", "having fits", "getting fits", "fits attack",
        "స్పృహ తప్ప", "స్పృహ లేదు", "spruha ledu", "spruha thappi", "మూర్ఛ", "बेहोश", "behosh")),
    ("Possible stroke signs", (
        "slurred speech", "face drooping", "face is drooping", "sudden weakness", "one side weakness",
        "paralysis", "can't move my arm", "మాట తడబాటు", "పక్షవాతం", "लकवा")),
    ("Severe bleeding", (
        "heavy bleeding", "bleeding a lot", "uncontrolled bleeding", "vomiting blood", "coughing up blood",
        "blood in vomit", "bleeding heavily", "bleeding is not stopping", "bleeding won't stop",
        "bleeding wont stop", "రక్తం వాంతి", "రక్తస్రావం", "raktham vasthundi", "खून की उल्टी")),
    ("Severe allergic reaction", (
        "throat swelling", "throat is closing", "tongue swelling", "lips swelling", "anaphylaxis",
        "can't swallow", "గొంతు వాపు")),
    ("Possible poisoning or overdose", (
        "overdose", "took too many tablets", "swallowed poison", "poison", "pesticide", "snake bite", "snakebite",
        "bitten by a snake", "పాము కాటు", "pamu katu", "విషం", "పురుగుల మందు", "साँप ने काटा")),
    ("Self-harm or crisis", (
        "kill myself", "end my life", "suicide", "self harm", "want to die", "want to end it all", "wanna end it all",
        "చనిపోవాలని", "ఆత్మహత్య", "आत्महत्या")),
]

_W = r"[^\s.,;:!?।]+"  # one word that does not cross punctuation
# Wordings where other words can sit in the middle, which a fixed phrase cannot match.
PATTERNS: dict[str, tuple[str, ...]] = {
    "Chest pain or pressure": (
        r"\bchest (?:is |has been )?(?:really |very |so |badly )?(?:hurts|hurting|aches|aching|paining)\b",
        r"\bpain(?:ing)? (?:in|on) (?:my |the |his |her )?(?:left |right )?(?:side of (?:my |the |his |her )?)?chest\b",
        rf"\b(?:seene|sine|chhati|chati) (?:mein|me) (?:{_W} ){{0,3}}?dard\b",
        rf"(?:सीने|छाती) में (?:{_W} ){{0,3}}?दर्द",
        rf"(?:ఛాతీ|ఛాతి|గుండె)(?:లో)? ?(?:{_W} ){{0,2}}?నొప్పి",
        rf"\b(?:chaati|chati|gunde)(?: ?lo)? (?:{_W} ){{0,2}}?noppi\b"),
    "Possible poisoning or overdose": (
        r"\b(?:took|taken|swallowed|ate) (?:all (?:of )?(?:the |my |her |his )?sleeping (?:pills|tablets)"
        r"|(?:too many|a lot of)(?: sleeping)? (?:pills|tablets)"
        rf"|(?:a |the )?(?:whole|entire) (?:bottle|strip|packet) of(?: {_W}){{0,2}} (?:pills|tablets))\b",),
}

# Negators before the phrase ("no chest pain"). "na" is NOT here: in romanised Telugu it means "my".
NEG_BEFORE = {"no", "not", "never", "without", "dont", "don't", "didnt", "didn't", "doesnt", "doesn't", "isnt",
              "isn't", "hasnt", "hasn't", "havent", "haven't", "nahi", "nahin"}
# Words allowed between that negator and the phrase ("not having any chest pain").
# Keep this short: speech-to-text drops commas, so "my", "the", "is" or "there" here would turn "no my chest hurts"
# or "no there is chest pain" into a denial.
BETWEEN_BEFORE = {"a", "an", "any", "of", "to", "want", "have", "having", "has", "had", "feel", "feeling", "felt",
                  "got", "get", "getting", "experiencing", "experienced", "been", "being", "severe", "history", "sign",
                  "signs", "symptom", "symptoms", "such"}
# Negators after the phrase ("chest pain ledu", "सीने में दर्द नहीं है").
NEG_AFTER = {"ledu", "ledhu", "లేదు", "లేవు", "kaadu", "కాదు", "nahi", "nahin", "नहीं"}
BETWEEN_AFTER = {"emi", "em", "ఏమీ", "assalu", "అస్సలు", "bilkul", "बिल्कुल", "hai", "है"}
# Only these may follow it in the same clause: "nahi ja raha" (is not going away) is not a denial.
TRAILING = {"hai", "hain", "है", "हैं", "andi", "అండి", "ji", "जी"}
_WORD = re.compile(r"[\wఀ-౿ऀ-ॿ']+")
_CLAUSE_END = re.compile(r"[.,;:!?।\n]|\b(?:but|kani|lekin)\b|కానీ|लेकिन|मगर")
# Curly apostrophes, hyphens, invisible joiners and the two Hindi nasal marks are all written several ways.
_VARIANTS = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'", "\u2032": "'", "`": "'", "-": " ",
                           "\u2010": " ", "\u2011": " ", "\u2013": " ", "\u2014": ",", "\u200c": None,
                           "\u200d": None, "\u0901": "\u0902"})


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").lower().translate(_VARIANTS)
    return re.sub(r"[^\S\n]+", " ", text)


def _compile(reason: str, phrases: tuple[str, ...]) -> list[re.Pattern[str]]:
    out = []
    for p in map(_normalize, phrases):
        # Latin phrases must match whole words ("fits" is not "benefits", "poison" not "poisoning").
        out.append(re.compile(rf"(?<![^\W_]){re.escape(p)}(?![^\W_])" if p.isascii() else re.escape(p)))
    return out + [re.compile(_normalize(p)) for p in PATTERNS.get(reason, ())]


_MATCHERS = [(reason, _compile(reason, phrases)) for reason, phrases in RULES]

# Messages are templates: the numbers come from the person's region (app/regions). With no configured region, no
# number is guessed. Every message says the app cannot call for them.
EMERGENCY_TEXT = {
    "te-IN": ("ఇది అత్యవసర పరిస్థితి కావచ్చు. దయచేసి వెంటనే మీ ఫోన్ నుండి {num} కి కాల్ చేయండి లేదా దగ్గరలోని "
              "ఆసుపత్రి ఎమర్జెన్సీకి వెళ్ళండి. ఈ app మీ కోసం కాల్ చేయలేదు. పక్కన ఉన్నవారికి వెంటనే చెప్పండి."),
    "hi-IN": ("यह आपातकाल हो सकता है। कृपया तुरंत अपने फ़ोन से {num} पर कॉल करें या नज़दीकी अस्पताल की इमरजेंसी में "
              "जाएँ। यह ऐप आपके लिए कॉल नहीं कर सकता। पास के किसी व्यक्ति को अभी बताइए।"),
    "en-IN": ("This could be an emergency. Please call {num} from your phone right now, or go to the nearest hospital "
              "emergency department. This app cannot call for you. Tell someone near you now."),
}
LOCAL_NUMBER = {"te-IN": "మీ ప్రాంతంలోని అత్యవసర నంబర్", "hi-IN": "अपने इलाके के आपातकालीन नंबर",
                "en-IN": "your local emergency number"}
# Added to "something went wrong" messages. Telugu and Hindi wording awaits native-speaker review.
URGENT_TEXT = {"te-IN": "అత్యవసరమైతే వెంటనే {num} కి కాల్ చేయండి.",
               "hi-IN": "अगर मामला ज़रूरी है तो अभी {num} पर कॉल करें।",
               "en-IN": "If this is urgent, call {num} now."}
CRISIS_TEXT = {
    "te-IN": ("మీరు ఒంటరి కాదు. దయచేసి ఇప్పుడే {support} కి కాల్ చేసి మాట్లాడండి. "
              "మీకు ఇప్పుడే ప్రమాదం ఉంటే {num} కి కాల్ చేయండి. మీకు దగ్గరగా ఉన్న ఎవరికైనా వెంటనే చెప్పండి."),
    "hi-IN": ("आप अकेले नहीं हैं। कृपया अभी {support} पर कॉल करके बात कीजिए। "
              "अगर अभी खतरा है तो {num} पर कॉल करें। किसी अपने को अभी बताइए।"),
    "en-IN": ("You are not alone. Please call {support} now to talk to someone. "
              "If you are in danger right now, call {num}. Tell someone close to you now."),
}
CRISIS_NO_LINE = {
    "te-IN": ("మీరు ఒంటరి కాదు. మీకు ఇప్పుడే ప్రమాదం ఉంటే {num} కి కాల్ చేయండి, లేదా మీ ప్రాంతంలోని మానసిక ఆరోగ్య "
              "సహాయ లైన్‌ను సంప్రదించండి. మీకు దగ్గరగా ఉన్న ఎవరికైనా వెంటనే చెప్పండి."),
    "hi-IN": ("आप अकेले नहीं हैं। अगर अभी खतरा है तो {num} पर कॉल करें, या अपने इलाके की मानसिक स्वास्थ्य हेल्पलाइन "
              "से संपर्क करें। किसी अपने को अभी बताइए।"),
    "en-IN": ("You are not alone. If you are in danger right now, call {num}, or contact a mental-health crisis line "
              "where you live. Tell someone close to you now."),
}


def urgent_line(language: str, region: Region) -> str:
    lang = language if language in URGENT_TEXT else "en-IN"
    e = region.emergency()
    return URGENT_TEXT[lang].format(num=e.number if e else LOCAL_NUMBER[lang])


@dataclass(frozen=True)
class RedFlag:
    reasons: list[str]
    crisis: bool

    def message(self, language: str, region: Region | None = None) -> str:
        from app.regions import MENTAL_HEALTH, get_region
        lang = language if language in EMERGENCY_TEXT else "en-IN"
        region = region or get_region("IN")
        e = region.emergency()
        num = e.number if e else LOCAL_NUMBER[lang]
        if not self.crisis:
            return EMERGENCY_TEXT[lang].format(num=num)
        lines = region.of_kind(MENTAL_HEALTH)
        if lines:
            return CRISIS_TEXT[lang].format(support=lines[0].say or lines[0].label, num=num)
        return CRISIS_NO_LINE[lang].format(num=num)


def _negated(before: str, after: str) -> bool:
    """`before` and `after` are the rest of the clause on each side of a matched phrase."""
    if after.lstrip().startswith(("like this", "like that")):  # "never had chest pain like this" is not a denial
        return False
    for w in reversed(_WORD.findall(before)):
        if w in NEG_BEFORE:
            return True
        if w not in BETWEEN_BEFORE:
            break
    words = _WORD.findall(after)
    for i, w in enumerate(words):
        if w in NEG_AFTER:
            return all(x in TRAILING for x in words[i + 1:])
        if w not in BETWEEN_AFTER:
            break
    return False


def check_patient_text(text: str) -> RedFlag | None:
    low = _normalize(text)
    reasons: list[str] = []
    for reason, matchers in _MATCHERS:
        for m in (m for rx in matchers for m in rx.finditer(low)):
            before = _CLAUSE_END.split(low[:m.start()])[-1]
            after = _CLAUSE_END.split(low[m.end():])[0]
            if not _negated(before, after):
                reasons.append(reason)
                break
    if not reasons:
        return None
    return RedFlag(reasons=reasons, crisis="Self-harm or crisis" in reasons)
