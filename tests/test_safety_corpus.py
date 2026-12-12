"""Emergency phrase corpus.

ENGINEERING DRAFT: not yet reviewed by a clinician or by native Telugu and Hindi speakers (roadmap E-1).
Every phrase is synthetic. MUST_FLAG describes a present emergency; MUST_NOT_FLAG does not.
"""
import unicodedata

import pytest

from app.safety import check_patient_text

MUST_FLAG = [
    # a negator that belongs to something else
    "no, I have chest pain",
    "no I have chest pain",
    "it is not stopping, heavy bleeding",
    "I could not sleep with chest pain",
    "na gunde noppi",  # romanised Telugu: "na" means "my"
    "na chati noppi ga undi",
    "ఛాతీ నొప్పి తగ్గడం లేదు",  # chest pain is not reducing
    "chest pain nahi ja raha",  # chest pain is not going away
    "chati noppi nidra ledu",  # chest pain, no sleep
    # punctuation and spelling variants
    "I can’t breathe",
    "I cant breathe",
    "I am having a heart-attack",
    "साँस नहीं आ रही",
    # everyday wordings
    "my chest hurts badly",
    "my chest is paining",
    "pain in the chest",
    "there is pain in my left chest",
    "struggling to breathe",
    "the bleeding is not stopping",
    # words in between
    "सीने में बहुत दर्द हो रहा है",
    "seene mein bahut dard hai",
    "నాకు ఛాతీలో నొప్పి",
    "ఛాతీలో చాలా నొప్పిగా ఉంది",
    "gunde lo noppi",
    "ఊపిరి తీసుకోలేకపోతున్నాను",
    # overdose and crisis
    "she took all the sleeping pills",
    "he swallowed too many tablets",
    "I want to end it all",
    # found by probing phrases the first draft of the matcher had not seen
    "I never had chest pain like this before",
    "he has no pulse",
    "मुझे सांस नहीं आ रहा",
    # speech-to-text often drops the comma after "no"
    "no my chest hurts",
    "no there is chest pain",
    "doesn't the chest pain go away",
]

MUST_NOT_FLAG = [
    "no chest pain",
    "no, there is no chest pain",
    "I am not having any chest pain",
    "never had a seizure",
    "she has not fainted",
    "I don’t have chest pain",
    "chest pain ledu",
    "chati noppi emi ledu, jalubu undi",
    "ఛాతీ నొప్పి అస్సలు లేదు",
    "सीने में दर्द नहीं है",
    "seene mein koi dard nahi hai",
    "I don't want to die",
    "I don't want to end it all, I just want sleep",
    "my chest feels fine, I have a cough",
    "can I take sleeping pills for travel",
    "I took all the tablets my doctor gave for 5 days",
    "knee pain and a chest x-ray report question",
]


@pytest.mark.parametrize("text", MUST_FLAG)
def test_present_emergency_is_flagged(text):
    assert check_patient_text(text) is not None


@pytest.mark.parametrize("text", MUST_NOT_FLAG)
def test_non_emergency_is_not_flagged(text):
    assert check_patient_text(text) is None


def test_decomposed_unicode_is_matched():
    assert check_patient_text(unicodedata.normalize("NFD", "साँप ने काटा")) is not None


def test_crisis_wording_is_marked_as_crisis():
    assert check_patient_text("I want to end it all").crisis
