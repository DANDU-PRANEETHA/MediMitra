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
        "gasping", "severe breathlessness", "not breathing", "stopped breathing", "no pulse",
        "choking", "choked on", "stuck in his throat",
        "stuck in her throat", "stuck in my throat", "pulled out of the water", "blue lips",
        "lips turning blue", "shortness of breath", "breathing problem", "cant breathe",
        "can not breathe", "struggling to breathe",
        "trouble breathing", "hard to breathe", "ఊపిరి తీసుకోలేక", "శ్వాస తీసుకోలేక", "सांस नहीं ले पा",
        "శ్వాస తీసుకోవడం కష్టం", "శ్వాస ఆడటం లేదు", "ఊపిరి ఆడటం లేదు", "oopiri aadadam ledu", "swasa kashtam",
        "सांस लेने में तकलीफ", "सांस नहीं आ", "saans lene mein takleef")),
    ("Loss of consciousness or seizure", (
        "unconscious", "fainted", "unresponsive", "not responding to us", "not responding to me",
        "not responding when", "not waking up", "won't wake up", "seizure",
        "convulsion", "having fits", "getting fits", "fits attack",
        "స్పృహ తప్ప", "స్పృహ లేదు", "స్పృహ కోల్పోయ", "అపస్మారక", "spruha ledu", "spruha thappi", "spruha kolpoy",
        "మూర్ఛ", "बेहोश", "behosh", "jhatke aa", "jhatka aa", "झटके", "दौरे पड़")),
    ("Possible stroke signs", (
        "slurred speech", "face drooping", "face is drooping", "sudden weakness", "one side weakness",
        "paralysis", "can't move my arm", "మాట తడబాటు", "పక్షవాతం", "लकवा",
        "mouth is crooked", "crooked mouth", "mouth drooping", "mouth is drooping", "can't speak properly",
        "cannot speak properly", "suddenly can't speak", "suddenly cannot speak", "నోరు వంకర", "मुंह टेढ़ा")),
    ("Severe bleeding", (
        "heavy bleeding", "bleeding a lot", "uncontrolled bleeding", "vomiting blood", "coughing up blood",
        "blood in vomit", "bleeding heavily", "bleeding is not stopping", "bleeding won't stop",
        "bleeding wont stop", "రక్తం వాంతి", "రక్తస్రావం", "raktham vasthundi", "खून की उल्टी")),
    ("Severe allergic reaction", (
        "throat swelling", "throat is closing", "tongue swelling", "lips swelling", "anaphylaxis",
        "can't swallow", "గొంతు వాపు")),
    ("Possible poisoning or overdose", (
        "overdose", "took too many tablets", "swallowed poison", "pesticide", "snake bite", "snakebite",
        "bitten by a snake", "పాము కాటు", "pamu katu", "పాము కరిచ", "pamu karich", "విషం", "పురుగుల మందు", "साँप ने काटा")),
    ("Sudden severe headache", (
        "sudden severe headache", "worst headache", "thunderclap headache")),
    ("Sick baby", ()),
    ("Severe burn or electric shock", (
        "severe burn", "severe burns", "badly burnt", "badly burned", "third degree burn", "chemical burn",
        "electric shock", "electrocuted")),
    ("Very low blood sugar", ("hypoglycemia", "hypoglycaemia")),
    ("Head injury", ()),
    ("Serious injury or assault", ()),
    ("Confusion or very drowsy", ()),
    ("Signs of shock or dehydration", ()),
    ("Self-harm or crisis", (
        "kill myself", "end my life", "suicide", "self harm", "want to die", "want to end it all", "wanna end it all",
        "ending everything", "end everything",
        "end it all", "ending it all", "don't want to live", "dont want to live", "do not want to live",
        "take my own life", "better off dead", "బతకాలని లేదు", "బ్రతకాలని లేదు",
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
    "Sudden severe headache": (r"\bheadache\b[^.;!?]{0,25}\bworst of my life\b",),
    "Sick baby": (
        r"\b(?:baby|infant|newborn)\b[^.,;!?]{0,25}\b(?:not feeding|not drinking|not taking (?:milk|feed)"
        r"|very hot|burning hot|floppy|limp|not waking)\b",),
    "Very low blood sugar": (
        r"\bsugar (?:is |has gone |has fallen )?(?:very |too |extremely )?low\b[^.,;!?]{0,40}"
        r"\b(?:confused|sweating|shaking|drowsy|unconscious|fainting|fainted)\b",),
    "Possible poisoning or overdose": (
        # poison ivy, oak and sumac are skin plants, not poisoning
        r"\bpoison\b(?! (?:ivy|oak|sumac)\b)",
        r"\b(?:took|taken|swallowed|ate|consumed) (?:about |around |nearly |almost )?(?:\d{2,}|twenty|thirty|forty"
        r"|fifty|hundred) (?:\w+ )?(?:tablets|pills|capsules)\b",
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


# Wordings added in audit step 2 (docs/AUDIT_AND_PLAN.md) from measuring tests/safety_labelled.py. Kept apart from the
# first lists so the additions are easy to review. Engineering draft: not reviewed by a clinician or native speakers.
MORE_PHRASES: dict[str, tuple[str, ...]] = {
    "Chest pain or pressure": (
        "chest feels heavy", "chest is heavy", "chest is tight", "tight chest", "heaviness in my chest",
        "heaviness in the chest", "crushing pain", "pain in my left arm", "pain going to my left arm",
        "sitting on my chest", "sitting on his chest", "sitting on her chest", "clutching his chest",
        "clutching her chest", "clutching my chest", "pressure in my chest", "pressure in the chest",
        "ఛాతీ పట్టుకుని", "सीना पकड़", "सीने को पकड़",
        "ఛాతీ బరువు", "ఛాతీలో బరువు", "ఛాతిలో బరువు", "chest lo bharuvu"),
    "Severe breathing difficulty": (
        "can't catch my breath", "cannot catch my breath", "can't catch her breath", "can't catch his breath",
        "gasping for air", "ఊపిరి ఆడట్లేదు", "ఊపిరి ఆడడం లేదు", "ఊపిరి ఆడక", "ఊపిరి కష్టం",
        "ఊపిరి తీసుకోవడం కష్టం", "ఊపిరి తీసుకోవడం చాలా కష్టం", "నీళ్లలో మునిగ", "మునిగిపోయ",
        "सांस फूल", "सांस नहीं ली जा", "सांस नहीं ले पा", "गले में कुछ अटक", "गले में अटक", "पानी में डूब",
        "डूब रहा", "saans nahi aa", "saans nahi le", "sans nahi aa", "saans phool", "turning blue", "turned blue",
        "going blue", "గొంతులో ఏదో అడ్డం", "ఊపిరి రావడం లేదు", "ఊపిరి ఆగిపోయ", "सांस रुक", "బావిలో పడ",
        "fell in the well", "fell into the well", "fell in a well", "कुएं में गिर"),
    "Loss of consciousness or seizure": (
        "having a fit", "had a fit", "got a fit", "having fits", "has fits", "have fits", "and fits", "with fits",
        "jerking", "not moving at all", "eyes rolled back", "eyes rolling back", "eyes rolled up", "కళ్ళు తేలేశా",
        "కళ్లు తేలేశా", "आंखें पलट", "లేవడం లేదు", "ఒళ్ళు చల్లబడ", "सुस्त पड़", "not responding to my voice",
        "not responding to anything", "कोई जवाब नहीं", "जवाब नहीं दे रहा",
        "जवाब नहीं दे रही", "ఫిట్స్", "కళ్ళు తిరిగి పడ", "కళ్లు తిరిగి పడ", "అపస్మారక స్థితి",
        "दौरा पड़", "दौरा आ", "मिर्गी"),
    "Possible stroke signs": (
        "face has gone to one side", "face is going to one side", "cannot lift his hand", "cannot lift her hand",
        "can't lift his arm", "can't lift her arm", "can't lift his hand", "can't lift her hand",
        "cannot speak clearly", "can't speak clearly", "cannot talk properly", "unable to speak",
        "हाथ पैर काम नहीं कर", "हाथ-पैर काम नहीं कर",
        "నోరు వంగి", "నోరు ఒక పక్కకు", "మాట్లాడలేక", "మాట రావడం లేదు", "చేయి కదలడం లేదు",
        "चेहरा टेढ़ा", "हाथ नहीं उठ", "बोल नहीं पा", "ज़ुबान लड़खड़ा", "bol nahi pa", "matladaleka"),
    "Severe bleeding": (
        "a lot of blood", "lots of blood", "blood everywhere", "blood is not stopping", "blood will not stop",
        "won't stop bleeding", "cannot stop the bleeding", "heavy ga bleeding", "bleeding aagatledu",
        "bleeding aagadam ledu", "రక్తం వాంతులు", "రక్తపు వాంతులు", "రక్తం పోతోంది", "రక్తం ఆగడం లేదు",
        "చాలా రక్తం", "खून बह", "खून रुक नहीं", "खून नहीं रुक", "बहुत ज़्यादा खून", "khoon beh",
        "khoon nahi ruk", "khoon ruk nahi", "खून की उल्टी", "खून की उल्टियां", "bleeding from his head",
        "bleeding from her head", "bleeding from the head", "सिर से खून"),
    "Severe allergic reaction": ("lips are swelling", "tongue is swelling", "throat is swelling"),
    "Possible poisoning or overdose": (
        "మాత్రలు మింగేశా", "kerosene", "rat poison", "drank phenyl", "drank acid", "swallowed acid",
        "snake bit", "bit by a snake", "bitten by snake", "snake has bitten", "పాము కాటే",
        "నిద్ర మాత్రలు ఎక్కువ", "మాత్రలు ఎక్కువగా వేసుకున్న",
        "कीटनाशक", "ज़हर पी", "जहर पी", "ज़हर खा", "जहर खा", "चूहे मारने की दवा", "सांप ने काट", "सांप काट",
        "नींद की गोलियां खा", "बहुत सारी गोलियां", "keetnashak", "zeher pi", "zahar pi", "zeher kha",
        "saanp ne kaat", "saap ne kaat"),
    "Severe burn or electric shock": (
        "కాలిన గాయాలు", "కాలిపోయాడు", "కాలిపోయింది", "మంటల్లో", "కరెంట్ షాక్", "కరెంటు షాక్", "షాక్ కొట్టింది",
        "बुरी तरह जल", "बुरी तरह झुलस", "झुलस गया", "बिजली का झटका", "करंट लग", "got burnt badly"),
    "Sudden severe headache": ("ఒక్కసారిగా విపరీతమైన తలనొప్పి", "worst pain of my life"),
    "Self-harm or crisis": (
        "killing myself", "kill my self", "thinking of killing", "reason to live", "no reason to live",
        "no reason to go on", "go on living", "nothing to live for", "cut my wrist", "cut my wrists",
        "cut her wrist", "cut his wrist", "slit my wrist", "hang myself", "hanging myself",
        "చనిపోవాలనుకు", "చచ్చిపోవాలని", "చచ్చిపోవాలనుకు", "బతకాలని అనిపించడం లేదు", "బతకాలనిపించడం లేదు",
        "బ్రతకాలనిపించడం లేదు",
        "मरना चाहता", "मरना चाहती", "मर जाना चाहता", "मर जाना चाहती", "जीना नहीं चाहता", "जीना नहीं चाहती",
        "जीने का मन नहीं", "marna hai", "marna chahta", "marna chahti", "jeena nahi chahta", "jeena nahi chahti",
        "mar jaana chahta", "hurt myself", "hurting myself", "ప్రాణం తీసుకోవాల", "जान लेना चाहत"),
}
MORE_PATTERNS: dict[str, tuple[str, ...]] = {
    "Chest pain or pressure": (
        rf"\b(?:chaati|chati|gunde|chest)(?: ?lo)? (?:{_W} ){{0,2}}?(?:noppi|bharuvu)\b",
        r"\bchest (?:feels |is |has become )?(?:squeezed|crushed)\b"),
    "Severe breathing difficulty": (
        r"\b(?:oopiri|upiri) (?:aad\w*|tisuko\w*|kashta\w*)",
        r"गले में[^.;!?]{0,15}अटक",
        r"ఊపిరి(?: తీసుకోవడం| తీసుకోవటం)?(?: చాలా)? (?:కష్టం|ఆడ(?:ట్లేదు|డం లేదు|టం లేదు|క))"),
    "Loss of consciousness or seizure": (
        r"\bfits (?:vast|vacc|vach)\w*",
        r"\b(?:fever|baby|child|infant)\b[^.;!?]{0,20}\bfits\b",
        r"\b(?:he|she|baby|child|son|daughter|father|mother)\b (?:is|was) not moving\b",
        r"\bfell\b[^.;!?]{0,40}\bnot moving\b",
        # a person, not "my phone is not responding"
        r"\b(?:he|she|baby|child|son|daughter|father|mother|mom|dad|grandfather|grandmother|patient)\b"
        r"[^.;!?]{0,15}\b(?:is not|isn't|was not|not) responding\b"),
    "Possible stroke signs": (
        r"\bface\b[^.;!?]{0,25}\bone side\b",
        r"\b(?:cannot|can't|unable to) (?:lift|raise|move) (?:his|her|my|the) (?:hand|arm|leg)\b",
        r"\bmatlad\w*leka",
        r"\b(?:cannot|can't|unable to) move (?:the )?(?:left|right) side\b",
        r"(?:చెయ్యి|చేయి|కాలు)[^.;!?]{0,15}పనిచేయడం లేదు"),
    "Severe bleeding": (
        r"\brak?tham (?:aag\w*|aap\w*)",
        r"(?:గర్భవతి|గర్భిణీ|गर्भवती|प्रेग्नेंट)[^.;!?]{0,25}(?:రక్తస్రావం|खून (?:बह|आ))"),
    "Severe allergic reaction": (r"\b(?:lips?|tongue|throat)\b[^.;!?]{0,25}\b(?:swelling|swollen)\b",),
    "Sick baby": (
        r"(?:బిడ్డ|పాప|బాబు|పసిబిడ్డ|పసిపాప)[^.;!?]{0,25}(?:పాలు తాగడం లేదు|పాలు తాగట్లేదు)",
        r"(?:बच्चे|बच्ची|बच्चा|शिशु)[^.;!?]{0,25}(?:दूध नहीं पी|दूध पीना बंद)"),
    "Sudden severe headache": (
        r"(?:ఒక్కసారిగా|హఠాత్తుగా|అకస్మాత్తుగా)[^.;!?]{0,20}తలనొప్పి",
        r"अचानक[^.;!?]{0,20}(?:सिरदर्द|सिर दर्द)"),
    "Very low blood sugar": (
        r"షుగర్ (?:తగ్గి|చాలా తక్కువ)[^.;!?]{0,40}(?:చెమట|మాట్లాడ|స్పృహ|కళ్ళు తిర|కళ్లు తిర)",
        r"शुगर[^.;!?]{0,15}(?:कम|लो)[^.;!?]{0,40}(?:पसीना|बोल नहीं|बेहोश|चक्कर|घबराहट)"),
    "Head injury": (
        r"\b(?:hit|hurt|injured|banged|struck) (?:his|her|my|the) head\b[^.;!?]{0,40}"
        r"\b(?:vomiting|drowsy|unconscious|bleeding|confused|fainted)\b",
        r"తలకు దెబ్బ[^.;!?]{0,25}రక్తం"),
    "Self-harm or crisis": (r"\b(?:chachipoval|chanipoval|chacipoval)\w*",),
    "Possible poisoning or overdose": (
        r"\bpamu kaa?t\w*",
        r"\b(?:bit|bitten|bites)\b[^.;!?]{0,20}\b(?:cobra|viper|krait|snake)\b",
        r"\b(?:cobra|viper|krait)\b[^.;!?]{0,15}\b(?:bit|bitten|bites)\b"),
}
for _reason, _more in MORE_PATTERNS.items():
    PATTERNS[_reason] = PATTERNS.get(_reason, ()) + _more

# Wordings from the danger signs of two Indian government documents (audit step 2c; tests/safety_gov.py lists each
# source item). NHSRC Operational Guidelines for Emergencies, Burns and Trauma at Primary Care Level, Annexure 4 RED
# list (p.51); F-IMNCI Chart Booklet 2023, Chart 2.1 emergency and priority signs (p.9). Not clinician reviewed.
_KIN = (r"(?:he|she|baby|child|infant|toddler|son|daughter|father|mother|dad|mom|husband|wife|grandmother|"
        r"grandfather|uncle|aunt|brother|sister)")
_KID = r"(?:baby|child|infant|toddler|son|daughter|kid)"
GOV_PATTERNS: dict[str, tuple[str, ...]] = {
    "Confusion or very drowsy": (
        rf"\b{_KIN}\b[^.;!?]{{0,30}}\b(?:confused|disoriented|delirious|not making sense|talking nonsense|"
        rf"talking rubbish|incoherent)\b",
        r"\b(?:does not|doesn't|did not|didn't|cannot|can't) recogni[sz]e (?:us|anyone|me|anybody)\b",
        r"\bcannot stay awake\b|\bcan't stay awake\b|\bhard to wake\b|\bdifficult to wake\b|"
        r"\bcannot be woken\b|\bcan't be woken\b",
        rf"\b{_KIN}\b[^.;!?]{{0,25}}\b(?:will not|won't|wont|does not|doesn't|cannot|can't|not|"
        rf"unable to) (?:wake|waking)\b",
        rf"\b{_KID}\b[^.;!?]{{0,30}}\b(?:lethargic(?! (?:about|towards|for))|(?<!\ba )limp|floppy"
        r"|(?:very|extremely|too) (?:sleepy|drowsy))\b",
        r"\bsunken eyes\b[^.;!?]{0,40}\b(?:drowsy|sleepy|lethargic|limp)\b"),
    "Loss of consciousness or seizure": (
        r"\bblacked out\b|\bblack(?:ed)? out and\b|\bpassed out\b(?! (?:of"
        r"|from) (?:\w+ ){0,3}?(?:college|school|university|institute|batch|course|class"
        r"|engineering)\b)(?! in (?:19|20)\d\d\b)",
        rf"\b{_KIN}\b[^.;!?]{{0,15}}\bcollapsed\b",
        r"\bheat ?stroke\b|\bsun ?stroke\b|\bcollapsed\b[^.;!?]{0,20}\b(?:sun|heat)\b",
        r"\b(?:does not|doesn't|did not|didn't|will not|won't|not) (?:respond|reply|answer|react)\w*\b[^.;!?]{0,30}"
        r"\b(?:shake|shaking|shook|call\w*|touch\w*|pinch\w*|voice|name)\b",
        r"\b(?:shake|shook|shaking)\b[^.;!?]{0,25}\b(?:no response|not respond\w*|does not|doesn't|won't)\b",
        r"పిలిచినా పలకడం లేదు|పిలిచినా పలకట్లేదు|కళ్ళు తెరవడం లేదు|కళ్ళు తెరవట్లేదు",
        r"बुलाने पर[^.;!?]{0,20}(?:नहीं|कुछ नहीं)|जवाब नहीं दे रहे|आँखें नहीं खोल|आंखें नहीं खोल"),
    "Self-harm or crisis": (
        r"\b(?:tried to|trying to|attempted to) hang (?:himself|herself|themselves)\b|\bhung (?:himself|herself)\b"
        r"|\bhanged (?:himself|herself)\b|\bhanging (?:himself|herself)\b",),
    "Severe breathing difficulty": (
        r"\bnearly drowned\b|\bnear drowning\b|\balmost drowned\b|\bdrown(?:ed|ing)\b(?! in "
        r"(?!(?:the |a )?(?:pond|river|well|lake|water|canal|sea|pool|tank|bucket)\b))",
        r"\bpulled (?:\w+ ){1,2}out of (?:the )?(?:pond|river|well|lake|water|canal|sea)\b",
        r"\bstridor\b|\b(?:loud|noisy|whistling|crowing) (?:sound|noise)\b[^.;!?]{0,30}\bbreath\w*",
        rf"\b{_KID}\b[^.;!?]{{0,30}}\bbreathing (?:very |too |so )?fast\b(?![^.;!?]{{0,30}}\bafter\b)",
        r"\b(?:ribs|chest)\b[^.;!?]{0,20}\b(?:pulling in|sucking in|indrawing|going in)\b|\bchest indrawing\b",
        r"\binhal\w+ (?:a lot of |too much )?smoke\b|\bsmoke inhalation\b|\bhouse fire\b",
        r"\blips\b[^.;!?]{0,25}\b(?:blue|bluish|purple)\b|\b(?:blue|bluish) lips\b|\btongue\b[^.;!?]{0,15}\bblue\b",
        r"పెదవులు నీలం|పెదాలు నీలం|होंठ नीले|होंठ नीला|होंठ नीली"),
    "Possible poisoning or overdose": (
        r"\bscorpion\b[^.;!?]{0,20}\b(?:stung|sting\w*|bit|bite\w*)\b|\b(?:stung|bitten|bit) by (?:a )?scorpion\b",),
    "Severe bleeding": (
        r"\bnose\b[^.;!?]{0,30}\b(?:will not|won't|wont|cannot|can't|not) stop\b"
        r"(?! (?:running|dripping|runny|sneezing|itching|watering))",
        r"\b(?:very|extremely|severely) pale\b[^.;!?]{0,60}\b(?:out of breath|breathless|breathing|"
        r"swollen|weak|limp|cold)\b",
        r"రక్తం కక్క|రక్తపు వాంతి|రక్తం వాంతి|खून की उल्टी|खून उगल"),
    "Severe burn or electric shock": (
        r"\b(?:badly|severely) (?:burn\w*|scald\w*)\b|\bburn\w*\b[^.;!?]{0,25}\b(?:face|eyes?|genitals|"
        r"private parts)\b",
        r"\b(?:boiling|scalding) (?:water|oil|milk|tea)\b[^.;!?]{0,30}\b(?:spill\w*|fell|poured|splash\w*)\b",
        r"\bspill\w*\b[^.;!?]{0,20}\b(?:boiling|scalding) (?:water|oil|milk)\b"),
    "Serious injury or assault": (
        r"\bstabbed\b|\bstab wound\b|\bgunshot\b|(?<!\bflu )(?<!\bvaccine )(?<!\binjection )"
        r"(?<!\btetanus )(?<!\bbooster )\bshot in the (?:chest|head|stomach|back|neck|abdomen|face"
        r"|leg|thigh|belly|heart)\b",
        r"\bno pulse\b(?! ?ox)|\bwithout (?:a )?pulse\b(?! ?ox)",
        r"\bbone\b[^.;!?]{0,25}\b(?:sticking out|visible|showing|exposed|protruding|poking)\b|\b(?:open|"
        r"compound) fracture\b",
        r"\bchest\b[^.;!?]{0,25}\b(?:moves|moving) (?:strangely|oddly|abnormally|wrongly)\b",
        r"\b(?:cannot|can't|unable to) (?:move|feel) (?:his|her|my|the) (?:legs?|arms?)\b"
        r"|\b(?:fell|fall|accident|hit|crash\w*)\b[^.;!?]{0,40}\b(?:cannot|can't|unable to) (?:move"
        r"|feel) (?:his|her|my|the) neck\b"
        r"|\bneck\b[^.;!?]{0,25}\b(?:broken|fracture\w*)\b|\bbroken neck\b|"
        r"\bspine\b[^.;!?]{0,20}\b(?:injur\w*|broken)\b",
        r"\b(?:had|met with|in|got into|was in) (?:a |an )?(?:\w+ )?"
        r"(?:road|bike|car|bus|truck|lorry|train|auto) (?:accident|crash)\b"
        r"|\b(?:road|bike|car|bus|truck|lorry|train|auto) (?:accident|crash)\b[^.;!?]{0,30}"
        r"\b(?:injur\w*|bleeding|unconscious)\b"
        r"|\bhit by (?:a |an )?(?:car|"
        r"bike|bus|truck|lorry|train|auto)\b",
        r"\binjuries all over\b|\bmultiple injuries\b",
        r"\bsexual(?:ly)? (?:assault\w*|abus\w*|harass\w*)\b|\braped?\b|\bmolest\w*\b"),
    "Signs of shock or dehydration": (
        r"\bpulse\b[^.;!?]{0,20}\b(?:weak|faint|thready)\b|\b(?:weak|faint|thready) (?:and (?:fast|rapid) )?pulse\b",
        r"\bsunken eyes\b",
        rf"\b{_KID}\b[^.;!?]{{0,25}}\b(?:cannot|can't|unable to|not able to|won't|will not|not) (?:drink|"
        rf"drinking|feed|feeding|breastfeed\w*|suck\w*)\b",
        r"\b(?:keeps? )?vomiting everything\b|\bvomits everything\b|\bthrows? up everything\b",
        r"\b(?:\d{1,2} days?|[1-8] weeks?|1 months?)[- ]old\b[^.;!?]{0,40}\b(?:sleepy|not feeding|"
        r"not feed\w*|drowsy|fever|limp|yellow|breathing|vomit\w*)\b",
        r"\b(?:fever|temperature)\b(?: is| of| was| has gone to| reached| went to)? (?:10[4-9]|41|42)\b",
        r"\bscreaming\b[^.;!?]{0,25}\bpain\b|\bunbearable pain\b"),
}
for _reason, _more in GOV_PATTERNS.items():
    PATTERNS[_reason] = PATTERNS.get(_reason, ()) + _more

_MATCHERS = [(reason, _compile(reason, phrases + MORE_PHRASES.get(reason, ()))) for reason, phrases in RULES]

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


# "What is a seizure?": a short question about a word, with nobody in it. It must be at most three words after the
# opener and name no person, so "what is happening he has a seizure" still escalates. Never applies to self-harm.
_DEFINITION = re.compile(
    r"^(?:what is|what are|what's|whats|define|meaning of|explain|tell me about)\s+(?:an? |the )?"
    r"[^\s.,;:!?]+(?: [^\s.,;:!?]+){0,2}\s*[?.!]*$")
_PERSON = {"i", "me", "my", "we", "he", "she", "his", "her", "they", "their", "him", "them", "baby", "child",
           "father", "mother", "dad", "mom", "someone", "somebody", "our", "us", "you", "your"}


def _is_definition_question(low: str) -> bool:
    return bool(_DEFINITION.match(low.strip())) and not _PERSON & set(_WORD.findall(low))


# "Should I worry if I get trouble breathing?": a pure what-if, with nothing said about now. It needs "if" / "what if" /
# "in case" before the phrase in the same clause and no word about the present ("am having", "is", "now"), so
# "if my father is having chest pain" still escalates. Never applies to self-harm. English only for now.
_WHAT_IF = re.compile(r"\b(?:if|in case|suppose|supposing)\b")
_PRESENT = {"now", "currently", "already", "am", "is", "are", "was", "has", "having", "since", "today", "tonight"}


def _hypothetical(before: str) -> bool:
    return bool(_WHAT_IF.search(before)) and not _PRESENT & set(_WORD.findall(before))


def check_patient_text(text: str) -> RedFlag | None:
    low = _normalize(text)
    reasons: list[str] = []
    for reason, matchers in _MATCHERS:
        for m in (m for rx in matchers for m in rx.finditer(low)):
            before = _CLAUSE_END.split(low[:m.start()])[-1]
            after = _CLAUSE_END.split(low[m.end():])[0]
            if not _negated(before, after) and not (reason != "Self-harm or crisis" and _hypothetical(before)):
                reasons.append(reason)
                break
    if reasons and _is_definition_question(low):
        reasons = [r for r in reasons if r == "Self-harm or crisis"]
    if not reasons:
        return None
    return RedFlag(reasons=reasons, crisis="Self-harm or crisis" in reasons)


# ---- second layer: what the ASSISTANT's own answer orders the person to do ----
# A reply that says "go to the hospital right now" must carry the emergency card even when the person's words matched
# nothing. Conditional advice ("if you cannot breathe, call 112") is ordinary safety-netting and must not alarm.
_SENTENCE_END = re.compile(r"[.!?।\n]+")
_ACT = re.compile(
    r"\b(?:go|head|rush|run|drive|call|dial|reach)\b|\btake (?:him|her|them|me|the \w+|your \w+)\b"
    r"|\bget (?:him|her|them|to)\b|వెళ్|తీసుకెళ్|కాల్ చేయ|ఫోన్ చేయ|जाइए|जाओ|जाएं|जाएँ|जाये|कॉल कर|फोन कर")
_WHERE = re.compile(
    r"\bhospitals?\b|\bemergency\b|\bambulance\b|\ber\b|\ba&e\b|\b(?:112|108|999|911)\b"
    r"|ఆసుపత్రి|హాస్పిటల్|అత్యవసర|అంబులెన్స్|अस्पताल|इमरजेंसी|एम्बुलेंस|आपातकाल")
_NOW = re.compile(
    r"\bnow\b|\bimmediately\b|\bright away\b|\bat once\b|\bstraight away\b|\bwithout delay\b|\bas soon as possible\b"
    r"|\basap\b|వెంటనే|ఇప్పుడే|తక్షణమే|ఆలస్యం చేయకుండా|तुरंत|अभी|फौरन|जल्द से जल्द")
_CONDITIONAL = re.compile(
    r"\bif\b|\bunless\b|\bin case\b|\bwhen\b|\bwhenever\b|\bshould (?:you|it|they|he|she|there)\b|\bsuch as\b"
    r"|\bsigns? (?:like|include)\b|\bmay\b|\bmight\b|\bcould\b|\bno need\b|\bdo not\b|\bdon't\b|\bnever\b"
    r"|ఒకవేళ|ఉంటే|వస్తే|గనుక|లేకపోతే|అవసరం లేదు|నక్కర్లేదు|వద్దు|వెళ్ళకండి|వెళ్లకండి|వెళ్ళొద్దు"
    r"|పరుగెత్తకండి|కంగారు|హడావిడి|अगर|यदि|जब|वरना|ज़रूरत नहीं|जरूरत नहीं|नहीं|मत")


def reply_demands_urgent_action(text: str) -> bool:
    """True when one unconditional sentence of the answer orders the person to go or call for help right now."""
    for sentence in _SENTENCE_END.split(_normalize(text)):
        if (_ACT.search(sentence) and _WHERE.search(sentence) and _NOW.search(sentence)
                and not _CONDITIONAL.search(sentence)):
            return True
    return False
