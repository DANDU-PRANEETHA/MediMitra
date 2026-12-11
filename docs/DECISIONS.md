# Decisions

1. **New lean app instead of extending either codebase.** The original MediMitra backend (clinic workflow,
   MFA, audit chain) is strong but heavy and had no real voice; the co-founder app had real voice and good
   ideas but safety checks ran on AI output without negation (false alarms), plus simulated booking/cost
   features. This app keeps the best of both: real Sarvam voice + Gemini (co-founder), teach-back and
   strict safety rules (original), and adds the orb UI and doctor finder.
2. **Dropped**: simulated booking, cost estimates, companion features — not real, would not survive judging.
3. **Gemini 3.5 Flash** (~2 s) over 3.8 Flash (very slow in testing); 3.1 Flash-Lite as automatic fallback.
4. **Manual tool calling** (one `find_doctors` tool, ≤2 rounds) for control and testability.
5. **Google Places (New) for "top doctors"**; OpenStreetMap fallback is labelled "limited data" and the
   model is told never to say "top-rated" without ratings.
6. **Request/response voice** (not streaming) — simplest reliable path for the deadline; streaming is a
   later latency upgrade.
7. **Kavitha (bulbul:v4-flash) at 1.0 pace**, chosen by the team.
8. *(Superseded by 11.)* **Anonymous device ids instead of logins** for conversation history: no personal data, works today; real
   accounts (with consent and data-protection duties) can come later.
9. **Silence never ends a conversation quickly**: a 10 s nudge and a 45 s pause replace the 12 s hard stop.
10. **Radius lives in the doctor card**, where it has an effect, instead of the always-visible dock.
11. **Anonymous identity in an HttpOnly cookie** (server-generated 256-bit token; DB stores only an HMAC). Replaces the
    localStorage id, which page scripts could read. No registration. Fixed product decision.
12. **Optional recovery codes** (~103 bits, HMAC-stored, single use, rotated on use) instead of accounts. Recovery
    *moves* history to a new identity; it is not multi-device sync.
13. **Keep conversations until the user deletes them**; deletion ledger + secure_delete + WAL truncation; encrypted
    backups kept 14 days. Fixed product decision.
14. *(Superseded by 17.)* **112 as the one emergency number**, Tele-MANAS 14416 for mental-health support; no 108/102 (state-specific).
    Emergency replies are deterministic and work without Gemini or Sarvam.
15. **Stay on Mac + Cloudflare Tunnel** for the private beta; recommend a named tunnel (needs owner approval).
16. Orphaned pre-identity conversations are kept, hidden, and handled only by operator commands.
17. **Global, country-aware configuration** (product-owner decision, 29 Nov 2026): India, UK, US configured; any
    other country uses an international fallback with no numbers. The country comes from GPS/typed location or a
    manual choice, and is only suggested from the device time zone.
18. **Languages are offered only when tested end to end** (Sarvam STT -> Gemini -> Sarvam TTS); English is "partial"
    because the only English voice has an Indian accent.
19. **Patched dependency line** (29 Nov 2026): FastAPI 0.165 / Starlette 1.10 / python-multipart 0.0.34 after
    pip-audit; direct pins in `requirements.txt`, full set in `requirements.lock`.
20. **Consent events are recorded without content; keeping them after withdrawal is opt-in**
    (`CONSENT_AUDIT_AFTER_WITHDRAWAL`, default off) until legal review, because the current notice promises erasure.
21. **Backup key lives outside the project and never with the backups**; losing it makes backups unreadable by design.
22. **White + red visual theme**; the orb is the only strongly coloured element (product-owner request).
23. **A typed emergency is never refused by a limit** (6 Dec 2026). Over the rate limit or question cap it is answered
    with the call card only: nothing saved, no hospital search, no voice. Consent and ownership are still required.
24. **A negation only counts next to the phrase, within the same clause**; when unsure the rules escalate.
25. **Speech-to-text has a 12 s budget** (`STT_TIMEOUT_S`) with one retry only if no connection was made.
26. **The emergency reply is sent before anything optional** (6 Dec 2026). Voice (`/api/tts`) and hospitals
    (`/api/doctors`) are fetched by the page afterwards and only added below the card.
27. **A request with no answer warns at 12 s and ends at 60 s**; a tap can cancel only after the warning, so an
    accidental double tap does not. Nothing is resent automatically.
28. **The page and scripts are served `Cache-Control: no-cache`**, so the browser revalidates them on each load.
29. **Stage timings are numbers only** (11 Dec 2026): per-turn milliseconds in the response and one log line; no text,
    session id or place. The "still thinking" line is reassurance, not a progress report, because the server does not
    yet say which stage it is in.
30. **Fonts are bundled, not loaded from Google** (11 Dec 2026): no third party sees a visitor's IP address, the page
    does not wait on one, and the content security policy allows only this server for styles and fonts.
31. **Teal brand, red only for danger** (11 Dec 2026): a red orb on every answer looked like an alarm and weakened the
    emergency signal. Palette chosen with the UI/UX skill's healthcare data and checked by contrast ratio. No video.
32. **Telugu voice: Pooja, conversation style** (11 Dec 2026): chosen by the owner after listening to the four voices Sarvam
    lists for Telugu on bulbul:v4-flash. The header has a Female / Male choice (saved in the browser, validated on the server: only
    "female" or "male" are accepted). Male is Tarun (narration style); the two speakers are `SARVAM_SPEAKER_TE` and
    `SARVAM_SPEAKER_TE_MALE`. It applies to Telugu only. Sarvam has no Telugu Tarun conversation voice (checked against the API's own list).
33. **Second safety layer, add-only** (11 Dec 2026): the phrase list on the person's words stays first and works with no provider.
    After the model answers, three things can add the emergency card, and none can remove or soften it: (a) the model starts its
    answer with `LEVEL: emergency|urgent|routine` (removed before the person hears it; only `emergency` raises the card);
    (b) an unconditional sentence in the answer that orders going to hospital or calling for help right now; (c) a card shown in
    the last six history entries (about three exchanges) is shown again as a reminder. Conditional advice ("if you cannot
    breathe, call 112") never alarms. `SAFETY_SECOND_LAYER=false` turns (a) and (b) off; (c) and the phrase list stay on.
    Why: a measured 23% catch rate of the phrase list on unseen sentences. No new vendor and no new text leaves the server.
    Not yet measured against the real model (needs paid calls); not clinically reviewed.
34. **Quick emergency check** (11 Dec 2026): an always-visible "Emergency check" button opens four big yes/no questions
    (not responding, breathing, heavy bleeding, fit). Any "yes" shows the region's emergency number as one large call button
    plus one first-aid line; four "no" shows a "call if still worried" line. It needs no microphone, no model and no request
    beyond the page's own files; the wording is in `app/static/quickcheck.json` (English, Telugu, Hindi) and the number always
    comes from the person's region, never from the file. Only the emergency number is shown, not the mental-health line.
    Limits: the first-aid lines are plain, widely taught steps drawn partly from the F-IMNCI treat column (position the
    unconscious, protect the neck, press on bleeding, no tourniquet) and partly general first aid, so a doctor must review
    them; Telugu and Hindi were not checked by native speakers; not tried on a real phone.
