"""Sarvam AI speech-to-text (Saaras) and text-to-speech (Bulbul). Audio is processed in memory only."""
import asyncio
import base64
import re
from dataclasses import dataclass

import httpx

from app.config import Settings, key_ok

TELUGU = re.compile(r"[ఀ-౿]")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
AUDIO_TYPES = ("audio/wav", "audio/x-wav", "audio/wave", "audio/webm", "audio/ogg", "audio/mpeg",
               "audio/mp4", "audio/aac", "audio/flac")


class VoiceError(RuntimeError):
    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str  # BCP-47 like te-IN / en-IN


def wav_seconds(data: bytes) -> float | None:
    """Duration of a PCM WAV from its header, or None if it is not a plain WAV (then the byte limit applies)."""
    if len(data) < 44 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    pos, rate = 12, 0
    block = 0
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        if cid == b"fmt " and size >= 16:
            rate = int.from_bytes(data[pos + 12:pos + 16], "little")  # byte rate
        elif cid == b"data":
            block = min(size, len(data) - pos - 8)
            break
        pos += 8 + size + (size & 1)
    return block / rate if rate else None


def detect_language(text: str, fallback: str = "en-IN") -> str:
    """Pick a TTS language from the script actually used in the text."""
    if TELUGU.search(text):
        return "te-IN"
    if DEVANAGARI.search(text):
        return "hi-IN"
    return fallback if fallback in ("en-IN",) else "en-IN"


def _clean_for_speech(text: str) -> str:
    """Strip markdown-ish symbols the model may add so the voice does not read them out."""
    text = re.sub(r"[*_#`>]+", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


class SarvamVoice:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.s = settings
        self._client = client  # injected (tests)
        self._own: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None

    def _http(self) -> httpx.AsyncClient:
        """One connection pool for every call, so each does not pay for a new TLS handshake. A client belongs to the
        event loop that made it, so a different loop (tests, a restarted worker) gets its own."""
        if self._client is not None:
            return self._client
        loop = asyncio.get_running_loop()
        if self._own is None or self._own[0] is not loop:
            self._own = (loop, httpx.AsyncClient(timeout=30))
        return self._own[1]

    async def aclose(self) -> None:
        if self._own is not None and self._own[0] is asyncio.get_running_loop():
            await self._own[1].aclose()
        self._own = None

    async def _post(self, path: str, **kw) -> httpx.Response:
        if not key_ok(self.s.sarvam_api_key):
            raise VoiceError("Voice is not configured (SARVAM_API_KEY missing).", 503)
        headers = {"api-subscription-key": self.s.sarvam_api_key, **kw.pop("headers", {})}
        url = self.s.sarvam_base_url.rstrip("/") + path
        try:
            r = await self._http().post(url, headers=headers, **kw)
        except httpx.TimeoutException as e:
            raise VoiceError("The voice service took too long. Please try again.", 504) from e
        except httpx.HTTPError as e:
            raise VoiceError("Could not reach the voice service.", 502) from e
        if r.status_code in (401, 403):
            raise VoiceError("Voice service rejected the API key.", 502)
        if r.status_code == 429:
            raise VoiceError("Voice service is busy. Please try again in a moment.", 429)
        if r.status_code >= 400:
            raise VoiceError(f"Voice service error ({r.status_code}).", 502)
        return r

    async def _stt(self, files: dict, data: dict) -> httpx.Response:
        """One retry, only when no connection was made: a request that was sent may already have been billed."""
        try:
            return await self._post("/speech-to-text", files=files, data=data)
        except VoiceError as e:
            if not isinstance(e.__cause__, (httpx.ConnectError, httpx.ConnectTimeout)):
                raise
            return await self._post("/speech-to-text", files=files, data=data)

    async def transcribe(self, audio: bytes, content_type: str, language: str) -> Transcript:
        if not audio:
            raise VoiceError("I did not hear anything. Please try again.", 400)
        if len(audio) > self.s.max_audio_bytes:
            raise VoiceError("That recording is too long. Please keep it under a minute.", 413)
        ctype = (content_type or "audio/wav").split(";")[0].strip().lower()
        if ctype not in AUDIO_TYPES:
            raise VoiceError(f"Unsupported audio type {ctype}.", 400)
        ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp4": "m4a",
               "audio/aac": "aac", "audio/flac": "flac"}.get(ctype, "wav")
        data = {"model": self.s.sarvam_stt_model}
        # "auto" and Tenglish: let Saaras detect the language and keep English words in English.
        if language in ("te-IN", "en-IN", "hi-IN"):
            data.update(language_code=language, mode="transcribe")
        else:
            data.update(mode="codemix")
        try:
            r = await asyncio.wait_for(self._stt({"file": (f"speech.{ext}", audio, ctype)}, data),
                                       timeout=self.s.stt_timeout_s)
        except TimeoutError as e:
            raise VoiceError("The voice service took too long. Please try again.", 504) from e
        body = r.json()
        text = str(body.get("transcript") or "").strip()
        if not text:
            raise VoiceError("I could not catch that. Please speak again a little closer to the phone.", 422)
        return Transcript(text=text, language=body.get("language_code") or detect_language(text))

    async def speak(self, text: str, language: str | None = None, voice: str | None = None) -> bytes:
        text = _clean_for_speech(text)[:2400]
        if not text:
            raise VoiceError("Nothing to say.", 400)
        lang = language or detect_language(text)
        telugu = self.s.sarvam_speaker_te_male if voice == "male" else self.s.sarvam_speaker_te  # nothing else passes
        speaker = {"te-IN": telugu, "en-IN": self.s.sarvam_speaker_en, "hi-IN": self.s.sarvam_speaker_hi}.get(lang, "")
        body: dict[str, object] = {"text": text, "language_code": lang, "model": self.s.sarvam_tts_model,
                                   "pace": self.s.tts_pace, "enable_preprocessing": True,
                                   "speech_sample_rate": 24000, "output_audio_codec": "mp3"}
        if speaker:
            body["speaker"] = speaker
        r = await self._post("/text-to-speech", json=body)
        audios = r.json().get("audios") or []
        if not audios:
            raise VoiceError("The voice service returned no audio.", 502)
        return base64.b64decode("".join(audios))
