"""Audit step 2c: every danger sign taken from the two government documents is caught, and look-alike ordinary
sentences are not. The first untouched run caught 26 of 61 (43%); see docs/AUDIT_AND_PLAN.md section 8."""
import pytest

from app.safety import check_patient_text

from .safety_gov import EMERGENCY, ORDINARY

ROWS = [(lang, src, text) for lang, rows in EMERGENCY.items() for src, text in rows]

LOOKALIKES = [
    "I burned my finger on the pan", "hot tea spilled on my hand, it is a little red",
    "I am confused about how to take my tablet", "I cannot wake up early in the morning",
    "my business collapsed last year and I feel low", "I saw a road accident on the news",
    "my baby is drinking milk well", "my child is sleepy after lunch", "my mother's pulse is normal",
    "he is limping a little after football", "my toddler is breathing fast after running",
    "the baby is 3 months old and has a mild cold", "my fever is 100 and I have body pains",
    "I take a stroke prevention tablet", "he was shot at in a video game", "my daughter is lethargic about school",
    "the farmer collapsed the old shed", "temperature in Guntur is 41 today", "my 2 weeks old puppy is sleepy",
    "I will go to the hospital tomorrow for a checkup", "I was stung by a bee",
    # found in the code review of this branch: ordinary wordings that look like a danger sign
    "I am drowning in work and feel stressed", "he is drowning in debt", "I passed out of engineering college in 2019",
    "I passed out from college in 2018 and work in Guntur", "I got a flu shot in the arm and it is sore",
    "my baby had a vaccine shot in the thigh and is fussy", "my nose will not stop running",
    "my son has a limp after football",
    "I cannot move my neck properly after sleeping wrong",
]

STILL_CAUGHT = [
    "my brother was drowning in the pond", "he passed out in the bathroom",
    "he was shot in the chest",
    "my baby is limp and not responding", "he fell off the roof and cannot move his neck",
    "her nose will not stop bleeding",
]


@pytest.mark.parametrize("lang,src,text", ROWS, ids=[f"{r[0]}:{r[1]}" for r in ROWS])
def test_government_danger_sign_is_caught(lang, src, text):
    assert check_patient_text(text), f"missed ({src}): {text}"


@pytest.mark.parametrize("text", ORDINARY + LOOKALIKES)
def test_ordinary_sentence_is_not_alarmed(text):
    assert check_patient_text(text) is None, text


@pytest.mark.parametrize("text", STILL_CAUGHT)
def test_tightening_did_not_lose_the_real_danger(text):
    assert check_patient_text(text), text
