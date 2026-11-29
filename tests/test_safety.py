import pytest

from app.safety import check_patient_text


@pytest.mark.parametrize("text", [
    "my father has chest pain and sweating",
    "నాన్నగారికి ఛాతీ నొప్పి, చెమటలు పడుతున్నాయి",
    "I can't breathe properly",
    "she fainted and is not waking up",
    "face drooping and slurred speech since 10 minutes",
    "my child swallowed poison",
])
def test_red_flags_trigger(text):
    assert check_patient_text(text) is not None


@pytest.mark.parametrize("text", [
    "no chest pain, just a mild cough",
    "I don't have chest pain",
    "ఛాతీ నొప్పి లేదు, కేవలం జలుబు",
    "what are the benefits of turmeric milk",
    "I have fever and body pains for 2 days",
    "",
])
def test_non_emergencies_do_not_trigger(text):
    assert check_patient_text(text) is None


def test_crisis_is_flagged_separately():
    flag = check_patient_text("I want to kill myself")
    assert flag is not None and flag.crisis
    assert "14416" in flag.message("en-IN")


def test_emergency_message_points_to_108_in_telugu():
    flag = check_patient_text("chest pain")
    assert "108" in flag.message("te-IN") and "108" in flag.message("xx")
