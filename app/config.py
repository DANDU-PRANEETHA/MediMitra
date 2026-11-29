"""Settings loaded from the environment / .env. Missing keys never crash startup."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def key_ok(value: str | None) -> bool:
    v = (value or "").strip().lower()
    return bool(v) and not v.startswith(("your_", "changeme", "replace", "example"))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    db_path: str = "./data/medimitra_voice.db"

    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai"
    sarvam_stt_model: str = "saaras:v4"
    sarvam_tts_model: str = "bulbul:v4-flash"
    # Voice per reply language (v4-flash persona ids). Kavitha was chosen by the team.
    sarvam_speaker_te: str = "kavitha_te_conversation"
    sarvam_speaker_en: str = "simran_en_customer"
    sarvam_speaker_hi: str = ""
    tts_pace: float = 1.0

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_fallback_model: str = "gemini-3.1-flash-lite"

    google_maps_api_key: str = ""
    nominatim_user_agent: str = "MediMitraVoice/0.1 (hackathon prototype)"

    # On serverless hosts each instance has its own /tmp database; let a turn continue on a fresh instance.
    resume_sessions: bool = False
    max_turns_per_session: int = 80
    max_audio_bytes: int = 6 * 1024 * 1024

    @property
    def voice_ready(self) -> bool:
        return key_ok(self.sarvam_api_key)

    @property
    def ai_ready(self) -> bool:
        return key_ok(self.gemini_api_key)

    @property
    def maps_ready(self) -> bool:
        return key_ok(self.google_maps_api_key)

    @property
    def db_file(self) -> Path:
        return Path(self.db_path)


@lru_cache
def get_settings() -> Settings:
    return Settings()
