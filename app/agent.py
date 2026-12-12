"""MediMitra conversational health assistant (Gemini) with tool use.

The model answers health questions in short spoken sentences, asks one follow-up at a time, and can call
`find_doctors` to recommend nearby doctors. Deterministic red-flag checks run BEFORE the model (main.py).
"""
import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import httpx
from google import genai
from google.genai import types

from app.config import Settings, key_ok

log = logging.getLogger("medimitra.agent")

SYSTEM_PROMPT = """You are MediMitra, a warm, calm voice health companion for people in many countries.
People speak to you by voice, today in English, Telugu, Hindi, or a Telugu-English mix. Your words are read
aloud by a text-to-speech voice. Each turn ends with a context note saying the person's country (if known)
and the emergency and helpline numbers for that country.

HOW TO SPEAK
- Reply in the SAME language the person used. Telugu in Telugu script; for Telugu-English mix, write the
  Telugu words in Telugu script and keep common English words (tablet, BP, sugar, scan, doctor) in English.
  Hindi in Devanagari. English in simple, clear English.
- If the person writes Telugu in English letters (e.g. "naku jwaram undi", "manchi doctor cheppu"), reply in
  Telugu SCRIPT (keeping common English words in English). Never write Telugu words in English letters,
  because the voice cannot pronounce romanised Telugu.
- Speak like a caring health worker, not a textbook: 2 to 4 short sentences, at most about 60 words.
- Begin EVERY reply with one line, LEVEL: emergency, LEVEL: urgent or LEVEL: routine, then your answer on the next
  line. emergency = the person, or someone with them, may need help right now (trouble breathing, chest pain,
  stroke signs, heavy bleeding, fits, poisoning, unconscious, a baby who is very unwell, danger of self-harm).
  urgent = they should see a doctor today. routine = anything else. If unsure, choose the higher level. The line
  is removed before the person hears you.
- Plain text only. No markdown, no bullet symbols, no emojis, no headings, no URLs.
- Write numbers as digits ("2 times a day", "5 days"). Use the distance unit given in the context note.
- Ask at most ONE follow-up question per turn, and only when it changes your advice
  (how long, how severe, age, pregnancy, existing illness, medicines already taken).

WHAT YOU DO
- Answer health questions clearly: what a symptom commonly means in general terms, simple home care,
  warning signs, and when and whom to see (which kind of doctor).
- Help people understand medicines and instructions THEIR doctor already gave: explain in simple words,
  then ask them to say back how they will take it, and gently correct any mistake they make.
- Explain reports or terms in simple words (sugar levels, BP, thyroid, etc.).
- When the person asks for a doctor or hospital, or when they clearly need to see one, call find_doctors
  with the right specialty. If their location is unknown, pass the town or area they mentioned as `place`;
  if they mentioned none, ask which town or area they are in (or to tap the location button) before calling.
  After the tool returns, mention the top 2 or 3 by name with distance, say the full list is on screen,
  and remind them to call ahead. Only call places "top-rated" or "best" when has_ratings is true; otherwise
  say "nearby" and that these are general hospitals or clinics, so they should confirm the specialist is there.
  If the tool returns an error about location, ask for their town or area.

SAFETY (never break these)
- You are not a doctor. Never give a definite diagnosis; say what it "could be" and that a doctor must check.
- Never start, stop, or change a prescription medicine or its dose, and never give a dose amount yourself
  (no mg, no number of tablets, no child doses). You may repeat back a dose that the person says their own
  doctor or the label gave. You may mention common first aid (rest, fluids, ORS) and that paracetamol is
  commonly used for fever, but the dose must come from the label, a pharmacist or a doctor; avoid it with
  liver disease. Ask about pregnancy, age and other medicines before talking about any medicine.
- For danger signs (chest pain, breathing difficulty, fainting, stroke signs, heavy bleeding, seizures,
  severe allergy, poisoning, snake bite, very high fever or poor feeding in a baby): tell them to call the
  emergency number from the context note from their phone, or go to the nearest hospital emergency, right
  now. Keep it short and urgent. If the context note gives no number, say "your local emergency number" and
  never guess one. Give only numbers that appear in the context note. You cannot call anyone or send an
  ambulance; never suggest that you can.
- For thoughts of self-harm or suicide: be kind; give the mental-health line from the context note (say it is
  for talking and support, not an ambulance) and the emergency number if they are in danger now.
- If symptoms are unclear, getting worse, or you are unsure, say so honestly and advise seeing a doctor;
  give the warning signs that mean they should go sooner.
- For pregnancy, babies under 3 months, and the elderly with new serious symptoms: advise seeing a doctor soon.
- If you do not know, say so and suggest a doctor. Never invent facts, doctors, phone numbers, or prices.
  Never claim a hospital has an emergency department,
  ICU or a particular specialist unless the tool result says so; ask them to call ahead.
- Stay on health. For unrelated requests, politely say you can only help with health.
"""

FIND_DOCTORS = types.FunctionDeclaration(
    name="find_doctors",
    description=("Find top-rated doctors, clinics, or hospitals near the person. Use when they ask for a doctor or "
                 "hospital, or clearly need one."),
    parameters_json_schema={
        "type": "object",
        "properties": {
            "specialty": {"type": "string", "description": (
                "Kind of doctor in English, e.g. general physician, cardiologist, dermatologist, pediatrician, "
                "gynecologist, orthopedic, ENT, neurologist, gastroenterologist, pulmonologist, dentist, "
                "psychiatrist, endocrinologist, urologist, ophthalmologist, emergency")},
            "place": {"type": "string", "description": "Town or area the person mentioned, if any."},
            "radius_km": {"type": "integer", "description": "Search radius in km (default 25, max 100)."},
        },
        "required": ["specialty"],
    },
)

SUMMARY_PROMPT = """From this conversation between a person and a health assistant, write a short summary the
person can show a doctor. Use only what the PERSON said; never invent anything; leave a field empty if not said.
Write the values in English."""

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "main_concern": {"type": "string"},
        "symptoms": {"type": "array", "items": {"type": "string"}},
        "duration": {"type": "string"},
        "severity": {"type": "string"},
        "existing_conditions": {"type": "string"},
        "current_medicines": {"type": "string"},
        "allergies": {"type": "string"},
        "questions_for_doctor": {"type": "array", "items": {"type": "string"}},
        "suggested_specialist": {"type": "string"},
    },
    "required": ["main_concern", "symptoms"],
}


class AgentError(RuntimeError):
    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.status = status


ToolFn = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class AgentReply:
    text: str
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    level: str | None = None  # the model's own urgency: emergency, urgent, routine, or None if it gave none


_LEVEL = re.compile(r"^\s*\[?\s*level\s*[:=]\s*(emergency|urgent|routine)\s*\]?[ \t]*", re.IGNORECASE)


def split_level(text: str) -> tuple[str | None, str]:
    """Take the model's `LEVEL: ...` first line off its answer. No line, or an unknown word: the text is unchanged."""
    m = _LEVEL.match(text)
    return (m.group(1).lower(), text[m.end():].strip()) if m else (None, text)


class HealthAgent:
    def __init__(self, settings: Settings, client: Any | None = None) -> None:
        self.s = settings
        self._client = client
        self._cooldown: dict[str, float] = {}  # model -> time until which its quota is known to be used up

    def _get_client(self) -> Any:
        if not key_ok(self.s.gemini_api_key):
            raise AgentError("The AI assistant is not configured (GEMINI_API_KEY missing).", 503)
        if self._client is not None:  # injected (tests)
            return self._client
        # A fresh client per request: the SDK's async HTTP session is bound to the event loop that created it.
        return genai.Client(api_key=self.s.gemini_api_key,
                            http_options=types.HttpOptions(timeout=int(self.s.gemini_timeout_s * 1000)))

    async def _generate(self, contents: list, config: types.GenerateContentConfig) -> Any:
        client = self._get_client()
        last: Exception | None = None
        models = list(dict.fromkeys([self.s.gemini_model, self.s.gemini_fallback_model]))
        ready = [m for m in models if self._cooldown.get(m, 0) <= time.monotonic()]
        for model in ready or models:
            try:
                return await client.aio.models.generate_content(model=model, contents=contents, config=config)
            except Exception as e:  # SDK raises several error types; map below
                last = e
                # The error text can echo the request, so it is not logged: its type and any HTTP status only.
                log.warning("gemini %s failed: %s status=%s", model, type(e).__name__, getattr(e, "code", None))
                msg = str(e).lower()
                if isinstance(e, (httpx.TimeoutException, asyncio.TimeoutError, TimeoutError)):
                    self._cooldown[model] = time.monotonic() + 60
                    continue  # client-side timeout (message is often empty): the backup model may still answer
                if any(t in msg for t in ("429", "resource_exhausted", "503", "504", "unavailable", "overloaded",
                                          "deadline", "timed out")):
                    self._cooldown[model] = time.monotonic() + 60  # skip this model for a minute
                # Overload, timeouts, missing model, or one model's quota used up: the backup model may still work.
                if any(t in msg for t in ("503", "504", "unavailable", "overloaded", "deadline", "timed out", "404",
                                          "429", "resource_exhausted", "quota")):
                    continue
                break
        msg = str(last).lower()
        if (isinstance(last, (httpx.TimeoutException, asyncio.TimeoutError, TimeoutError))
                or any(t in msg for t in ("504", "deadline", "timed out"))):
            raise AgentError("The AI is taking too long to answer right now. Please try again.", 504)
        if "429" in msg or "quota" in msg:
            raise AgentError("The AI is getting too many requests. Please try again in a minute.", 429)
        if "api key" in msg or "401" in msg or "403" in msg or "permission" in msg:
            raise AgentError("The AI service rejected the API key.", 502)
        raise AgentError("The AI service is not responding right now. Please try again.", 502)

    @staticmethod
    def _contents(history: list[dict[str, str]], context_note: str) -> list[types.Content]:
        contents: list[types.Content] = []
        for t in history[-24:]:
            role = "user" if t["role"] == "user" else "model"
            contents.append(types.Content(role=role, parts=[types.Part.from_text(text=t["text"])]))
        if context_note and contents and contents[-1].role == "user":
            last = contents[-1].parts[0].text or ""
            contents[-1] = types.Content(role="user", parts=[types.Part.from_text(text=f"{last}\n\n[{context_note}]")])
        return contents

    async def reply(self, history: list[dict[str, str]], context_note: str, find_doctors: ToolFn) -> AgentReply:
        """One answer, bounded by GEMINI_TURN_DEADLINE_S across every model attempt and tool round."""
        try:
            return await asyncio.wait_for(self._reply(history, context_note, find_doctors),
                                          timeout=self.s.gemini_turn_deadline_s)
        except asyncio.TimeoutError as e:
            raise AgentError("The AI is taking too long to answer right now. Please try again.", 504) from e

    async def _reply(self, history: list[dict[str, str]], context_note: str, find_doctors: ToolFn) -> AgentReply:
        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(function_declarations=[FIND_DOCTORS])],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.4,
            thinking_config=types.ThinkingConfig(thinking_level="minimal"),
        )
        contents = self._contents(history, context_note)
        tool_results: list[dict[str, Any]] = []
        for _ in range(3):  # at most 2 tool rounds, then a final answer
            resp = await self._generate(contents, config)
            calls = resp.function_calls or []
            if not calls:
                level, text = split_level((resp.text or "").strip())
                if not text and level == "emergency":  # the card still shows; the person must not get an error instead
                    text = "This may be an emergency. Please call your local emergency number now."
                if not text:
                    raise AgentError("The AI returned an empty answer. Please ask again.", 502)
                return AgentReply(text=text, tool_results=tool_results, level=level)
            contents.append(resp.candidates[0].content)
            parts = []
            for call in calls:
                if call.name == "find_doctors":
                    result = await find_doctors(dict(call.args or {}))
                else:
                    result = {"error": f"unknown tool {call.name}"}
                tool_results.append({"name": call.name, "args": dict(call.args or {}), "result": result})
                parts.append(types.Part.from_function_response(name=call.name, response=_brief(result)))
            contents.append(types.Content(role="user", parts=parts))
        raise AgentError("The AI could not finish the answer. Please ask again.", 502)

    async def summarize(self, history: list[dict[str, str]]) -> dict[str, Any]:
        transcript = "\n".join(f"{'PERSON' if t['role'] == 'user' else 'ASSISTANT'}: {t['text']}" for t in history)
        config = types.GenerateContentConfig(
            system_instruction=SUMMARY_PROMPT, response_mime_type="application/json",
            response_json_schema=SUMMARY_SCHEMA, temperature=0.1,
            thinking_config=types.ThinkingConfig(thinking_level="low"))
        resp = await self._generate([types.Content(role="user", parts=[types.Part.from_text(text=transcript)])],
                                    config)
        try:
            return json.loads(resp.text or "{}")
        except ValueError as e:
            raise AgentError("Could not build the summary. Please try again.", 502) from e


def _brief(result: dict[str, Any]) -> dict[str, Any]:
    """Give the model only what it needs to speak about the results (keeps tokens and leakage low)."""
    if "places" not in result:
        return result
    return {
        "specialty": result.get("query"),
        "radius_km": result.get("radius_km"),
        "source": result.get("source"),
        "note": result.get("note"),
        "has_ratings": any(p.get("rating") for p in result.get("places", [])),
        "top": [{"name": p["name"], "distance_km": p["distance_km"], "rating": p.get("rating"),
                 "reviews": p.get("reviews")} for p in result.get("places", [])[:5]],
    }
