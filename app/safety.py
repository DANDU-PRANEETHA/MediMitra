"""Deterministic red-flag detection on what the PATIENT said (never on the assistant's own words).

Adapted from the co-founder's rule list, with two fixes:
- it runs only on patient text, so the assistant asking "any chest pain?" cannot trigger it;
- a negation next to the phrase ("no chest pain", "chest pain ledu", "ఛాతీ నొప్పి లేదు") is ignored.
It errs on the side of escalating: any non-negated mention triggers the alert.
"""
import re
from dataclasses import dataclass

RULES: list[tuple[str, tuple[str, ...]]] = [
    ("Chest pain or pressure", (
        "chest pain", "chest tightness", "chest pressure", "pain in chest", "pain in my chest", "heart pain",
        "heart attack", "ఛాతీ నొప్పి", "ఛాతి నొప్పి", "గుండె నొప్పి", "chati noppi", "chaati noppi",
        "gunde noppi", "सीने में दर्द", "seene mein dard", "chhati mein dard")),
    ("Severe breathing difficulty", (
        "difficulty breathing", "can't breathe", "cannot breathe", "unable to breathe", "not able to breathe",
        "gasping", "severe breathlessness", "shortness of breath", "breathing problem",
        "శ్వాస తీసుకోవడం కష్టం", "శ్వాస ఆడటం లేదు", "ఊపిరి ఆడటం లేదు", "oopiri aadadam ledu", "swasa kashtam",
        "सांस लेने में तकलीफ", "सांस नहीं आ रही", "saans lene mein takleef")),
    ("Loss of consciousness or seizure", (
        "unconscious", "passed out", "fainted", "not responding", "seizure", "convulsion", "fits",
        "స్పృహ తప్ప", "స్పృహ లేదు", "spruha ledu", "spruha thappi", "మూర్ఛ", "बेहोश", "behosh")),
    ("Possible stroke signs", (
        "slurred speech", "face drooping", "face is drooping", "sudden weakness", "one side weakness",
        "paralysis", "can't move my arm", "మాట తడబాటు", "పక్షవాతం", "लकवा")),
    ("Severe bleeding", (
        "heavy bleeding", "bleeding a lot", "uncontrolled bleeding", "vomiting blood", "coughing up blood",
        "blood in vomit", "రక్తం వాంతి", "రక్తస్రావం", "raktham vasthundi", "खून की उल्टी")),
    ("Severe allergic reaction", (
        "throat swelling", "throat is closing", "tongue swelling", "lips swelling", "anaphylaxis",
        "can't swallow", "గొంతు వాపు")),
    ("Possible poisoning or overdose", (
        "overdose", "took too many tablets", "swallowed poison", "poison", "pesticide", "విషం", "పురుగుల మందు")),
    ("Self-harm or crisis", (
        "kill myself", "end my life", "suicide", "self harm", "want to die", "చనిపోవాలని", "ఆత్మహత్య", "आत्महत्या")),
]

NEG_BEFORE = {"no", "not", "never", "without", "dont", "don't", "didn't", "didnt", "nahi", "nahin", "na"}
NEG_AFTER = {"ledu", "ledhu", "లేదు", "లేవు", "kaadu", "కాదు", "nahi", "nahin", "नहीं"}
_WORD = re.compile(r"[\wఀ-౿ऀ-ॿ']+")

EMERGENCY_TEXT = {
    "te-IN": ("ఇది అత్యవసర పరిస్థితి కావచ్చు. దయచేసి వెంటనే 108 కి కాల్ చేయండి లేదా దగ్గరలోని ఆసుపత్రి "
              "ఎమర్జెన్సీకి వెళ్ళండి. ఒంటరిగా ఉండకండి, పక్కన ఉన్నవారికి చెప్పండి."),
    "hi-IN": ("यह आपातकाल हो सकता है। कृपया तुरंत 108 पर कॉल करें या नज़दीकी अस्पताल की इमरजेंसी में जाएँ।"),
    "en-IN": ("This could be an emergency. Please call 108 right now or go to the nearest hospital emergency. "
              "Do not stay alone; tell someone near you."),
}
CRISIS_TEXT = {
    "te-IN": ("మీరు ఒంటరి కాదు. దయచేసి ఇప్పుడే 112 కి లేదా Tele MANAS 14416 కి కాల్ చేయండి. "
              "మీకు దగ్గరగా ఉన్న ఎవరికైనా వెంటనే చెప్పండి."),
    "hi-IN": "आप अकेले नहीं हैं। कृपया अभी 112 या Tele MANAS 14416 पर कॉल करें और किसी अपने को बताइए।",
    "en-IN": ("You are not alone. Please call 112 or Tele MANAS on 14416 right now, "
              "and tell someone close to you."),
}


@dataclass(frozen=True)
class RedFlag:
    reasons: list[str]
    crisis: bool

    def message(self, language: str) -> str:
        lang = language if language in EMERGENCY_TEXT else "en-IN"
        return (CRISIS_TEXT if self.crisis else EMERGENCY_TEXT)[lang]


def _negated(words_before: list[str], words_after: list[str]) -> bool:
    return any(w in NEG_BEFORE for w in words_before[-3:]) or any(w in NEG_AFTER for w in words_after[:2])


def check_patient_text(text: str) -> RedFlag | None:
    low = (text or "").lower()
    reasons: list[str] = []
    for reason, phrases in RULES:
        for p in phrases:
            start = 0
            while (i := low.find(p, start)) != -1:
                start = i + len(p)
                # Latin phrases must match whole words ("fits" is not "benefits", "poison" not "poisoning").
                if p.isascii() and ((i > 0 and low[i - 1].isalnum()) or (start < len(low) and low[start].isalnum())):
                    continue
                before = _WORD.findall(low[:i])
                after = _WORD.findall(low[start:])
                if not _negated(before, after):
                    if reason not in reasons:
                        reasons.append(reason)
                    break
    if not reasons:
        return None
    return RedFlag(reasons=reasons, crisis="Self-harm or crisis" in reasons)
