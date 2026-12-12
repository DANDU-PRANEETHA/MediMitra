"""Emergencies that the 11 Dec 2026 audit found missing (docs/AUDIT_AND_PLAN.md, step 1), and the guards that keep the
wider net from raising false alarms on ordinary questions."""
import pytest

from app.safety import check_patient_text


@pytest.mark.parametrize("text", [
    "my father suddenly cannot speak properly and his mouth is crooked",
    "sudden severe headache, the worst of my life",
    "I have a headache, the worst of my life",
    "my baby is not feeding and is very hot",
    "my child is choking",
    "he is drowning",
    "I have severe burns on my arm",
    "my sugar is very low and he is sweating and confused",
    "I took 20 paracetamol tablets",
    "I feel like ending everything",
    "I don't want to live anymore",
    "పాము కరిచింది",
    "మా అమ్మ స్పృహ కోల్పోయింది",
    "bachche ko tez bukhar aur jhatke aa rahe hain",
    "what is happening, he has a seizure",
    "what is this, my mother has chest pain",
])
def test_emergency_is_caught(text):
    assert check_patient_text(text) is not None


@pytest.mark.parametrize("text", [
    "poison ivy rash question",
    "what is a seizure",
    "what is a stroke",
    "explain paralysis",
    "I took 2 tablets of paracetamol",
    "my sugar is low today, what should I eat",
    "my baby is feeding well",
    "my baby has a mild fever of 99",
    "I burnt the toast",
    "I have a headache since morning",
    "there is no choking, only a dry cough",
    "no sudden severe headache",
])
def test_ordinary_text_is_not_escalated(text):
    assert check_patient_text(text) is None


def test_a_question_about_suicide_is_still_treated_as_a_crisis():
    flag = check_patient_text("what is suicide")
    assert flag is not None and flag.crisis


def test_new_self_harm_wordings_are_flagged_as_crisis():
    for text in ("I feel like ending everything", "I want to take my own life"):
        flag = check_patient_text(text)
        assert flag is not None and flag.crisis
