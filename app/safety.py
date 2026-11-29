"""Deterministic red-flag detection on what the PATIENT said (never on the assistant's own words).

Adapted from the co-founder's rule list, with two fixes:
- it runs only on patient text, so the assistant asking "any chest pain?" cannot trigger it;
- a negation next to the phrase ("no chest pain", "chest pain ledu", "ఛాతీ నొప్పి లేదు") is ignored.
It errs on the side of escalating: any non-negated mention triggers the alert.
"""
from __future__ import annotations

import re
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
        "gasping", "severe breathlessness", "not breathing", "stopped breathing", "blue lips",
        "lips turning blue", "shortness of breath", "breathing problem",
        "శ్వాస తీసుకోవడం కష్టం", "శ్వాస ఆడటం లేదు", "ఊపిరి ఆడటం లేదు", "oopiri aadadam ledu", "swasa kashtam",
        "सांस लेने में तकलीफ", "सांस नहीं आ रही", "saans lene mein takleef")),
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
        "blood in vomit", "రక్తం వాంతి", "రక్తస్రావం", "raktham vasthundi", "खून की उल्टी")),
    ("Severe allergic reaction", (
        "throat swelling", "throat is closing", "tongue swelling", "lips swelling", "anaphylaxis",
        "can't swallow", "గొంతు వాపు")),
    ("Possible poisoning or overdose", (
        "overdose", "took too many tablets", "swallowed poison", "poison", "pesticide", "snake bite", "snakebite",
        "bitten by a snake", "పాము కాటు", "pamu katu", "విషం", "పురుగుల మందు", "साँप ने काटा")),
    ("Self-harm or crisis", (
        "kill myself", "end my life", "suicide", "self harm", "want to die", "చనిపోవాలని", "ఆత్మహత్య", "आत्महत्या")),
]

NEG_BEFORE = {"no", "not", "never", "without", "dont", "don't", "didn't", "didnt", "nahi", "nahin", "na"}
NEG_AFTER = {"ledu", "ledhu", "లేదు", "లేవు", "kaadu", "కాదు", "nahi", "nahin", "नहीं"}
_WORD = re.compile(r"[\wఀ-౿ऀ-ॿ']+")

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
