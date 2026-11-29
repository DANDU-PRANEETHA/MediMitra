import pytest

from app.safety import check_patient_text


@pytest.mark.parametrize("text", [
    "my father has chest pain and sweating",
    "నాన్నగారికి ఛాతీ నొప్పి, చెమటలు పడుతున్నాయి",
    "I can't breathe properly",
    "she fainted and is not waking up",
    "grandpa is not responding to us",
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


def test_emergency_message_uses_region_number_in_every_language():
    from app.regions import get_region
    flag = check_patient_text("chest pain")
    for cc, num in (("IN", "112"), ("GB", "999"), ("US", "911")):
        for lang in ("te-IN", "hi-IN", "en-IN", "xx"):
            msg = flag.message(lang, get_region(cc))
            assert num in msg and "108" not in msg and "102" not in msg
    for lang in ("te-IN", "hi-IN", "en-IN"):
        msg = flag.message(lang, get_region("FR"))
        assert not any(n in msg for n in ("112", "999", "911"))


def test_crisis_message_gives_tele_manas_and_112():
    msg = check_patient_text("I want to end my life").message("te-IN")
    assert "14416" in msg and "112" in msg


@pytest.mark.parametrize("text", ["my son is not breathing", "her lips turning blue", "snake bite on his leg",
                                  "పాము కాటు వేసింది", "he is having fits"])
def test_added_red_flags(text):
    assert check_patient_text(text) is not None


@pytest.mark.parametrize("text", ["this medicine fits my routine", "my phone is not responding",
                                  "is food poisoning contagious"])
def test_fewer_false_alarms(text):
    assert check_patient_text(text) is None
