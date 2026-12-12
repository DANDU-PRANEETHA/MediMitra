"""A pure "what if I get X" question is not an emergency; anything said about now, or about self-harm, still is."""
import pytest

from app.safety import check_patient_text

ORDINARY = [
    "Should I worry if I get trouble breathing with a cold?",
    "If you develop trouble breathing please see a doctor.",
    "If your symptoms do not improve, or if you develop a high fever or trouble breathing, please see a doctor.",
    "what if I get chest pain after running",
    "In case I get difficulty breathing at night what should I do",
]
STILL_EMERGENCY = [
    "I have trouble breathing",
    "my father can't breathe, what if it gets worse",
    "if I am having trouble breathing what do I do",
    "if my father is having chest pain right now what do I do",
    "he is not breathing, what if he dies",
    "trouble breathing now, what if it gets worse",
    "what if I kill myself",
    "I will kill myself if I get bad news",
    "if I don't get help now I will end my life",
]


@pytest.mark.parametrize("text", ORDINARY)
def test_a_pure_hypothetical_does_not_raise_the_card(text):
    assert check_patient_text(text) is None


@pytest.mark.parametrize("text", STILL_EMERGENCY)
def test_anything_about_now_or_self_harm_still_does(text):
    assert check_patient_text(text) is not None
