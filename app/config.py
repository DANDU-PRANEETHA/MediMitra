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
    sarvam_speaker_te: str = "pooja_te_conversation"  # the "female" Telugu voice (default)
    sarvam_speaker_te_male: str = "tarun_te_narration"  # "male"; Sarvam has no Telugu conversation style for it
    sarvam_speaker_en: str = "simran_en_customer"
    sarvam_speaker_hi: str = ""
    tts_pace: float = 1.0
    # Total time allowed for speech-to-text, including one retry if the connection could not be made.
    stt_timeout_s: float = 12.0

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_fallback_model: str = "gemini-3.1-flash-lite"
    # Operator attestation that GEMINI_API_KEY belongs to a billed (paid-tier) project. Cannot be detected from the key.
    gemini_paid_tier: bool = False
    # Per-request timeout for one Gemini call, and the deadline for a whole answer (all models and tool rounds).
    gemini_timeout_s: float = 20.0
    gemini_turn_deadline_s: float = 45.0

    # Second safety layer: the model's own urgency level and a check of its answer may ADD an emergency card, never
    # remove one. Turn off if it raises too many false alarms; the phrase list on the person's words stays on.
    safety_second_layer: bool = True

    google_maps_api_key: str = ""
    nominatim_user_agent: str = "MediMitraVoice/0.1 (hackathon prototype)"

    # On serverless hosts each instance has its own /tmp database; let a turn continue on a fresh instance.
    resume_sessions: bool = False
    max_turns_per_session: int = 200
    # 16 kHz mono WAV is 32 KB/s: 1.2 MB is ~37 s. Kept under Starlette's 1 MB spool limit for typical turns.
    max_audio_bytes: int = 1_200_000
    max_audio_seconds: float = 35.0
    max_concurrent_turns: int = 4

    # Anonymous identity: HMAC secret for device ids and recovery codes. If empty, a random secret is generated
    # once in data/.device_secret (keep that file; losing it makes every browser identity unrecoverable).
    device_secret: str = ""
    # Privacy notice version shown to users; bump it when the notice changes so users see it again.
    notice_version: str = "2026-11-29"
    # Contact for privacy questions / grievances shown in the notice. Must be set by the operator.
    grievance_contact: str = ""
    # Keep the pseudonymous consent-event trail after a user withdraws consent (proof of consent).
    # OFF by default: the current notice promises full erasure. Turn on only after legal review AND a notice update.
    consent_audit_after_withdrawal: bool = False
    # Days to keep 'notice_presented' events of visitors who never consented (python -m app.admin prune).
    unconsented_event_days: int = 30

    # Encrypted backups (python -m app.admin backup). BACKUP_KEY is a Fernet key from `python -m app.admin genkey`.
    backup_key: str = ""
    # Where `genkey` writes / backups read the key when BACKUP_KEY is empty. Deliberately OUTSIDE the project and the
    # backup folder: the key must never travel with the encrypted backups. Keep a second copy in a password manager.
    backup_key_file: str = "~/.medimitra/backup_key"
    backup_dir: str = "./data/backups"
    backup_retention_days: int = 14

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

    @property
    def data_dir(self) -> Path:
        return Path(self.db_path).parent


@lru_cache
def get_settings() -> Settings:
    return Settings()
