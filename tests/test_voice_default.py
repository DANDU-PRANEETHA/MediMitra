"""The Telugu voice: Pooja (conversation style) by default; the male voice Tarun is chosen with one setting."""
from app.config import Settings

AVAILABLE_TELUGU = {"kavitha_te_conversation", "kavitha_te_narration", "pooja_te_conversation", "tarun_te_narration"}


def test_telugu_default_is_pooja_in_conversation_style():
    assert Settings(_env_file=None).sarvam_speaker_te == "pooja_te_conversation"


def test_the_default_is_a_voice_sarvam_lists_for_telugu():
    assert Settings(_env_file=None).sarvam_speaker_te in AVAILABLE_TELUGU


def test_the_male_voice_is_chosen_with_one_setting(monkeypatch):
    monkeypatch.setenv("SARVAM_SPEAKER_TE", "tarun_te_narration")
    assert Settings(_env_file=None).sarvam_speaker_te == "tarun_te_narration"
