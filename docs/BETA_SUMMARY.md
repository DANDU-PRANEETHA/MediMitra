# MediMitra beta: executive summary (6 Dec 2026)

Full plan: [BETA_ROADMAP.md](BETA_ROADMAP.md).

**Update, 6 Dec 2026:** the first four rows of the table below (missed phrases, limits before the safety check, no
timeout, delayed emergency card) are fixed on branch `fix/emergency-path`, with offline tests and a hand check in a
desktop browser. Real phones are untested, and the phrase list still needs clinical and native-speaker review. The
other rows are open, and the verdict stands.

## Verdict
**Not ready for a beta with real health questions.** The foundations (deterministic safety step, anonymous identity,
deletion ledger, offline test suite) are sound and should be kept. The gaps are in emergency handling, three privacy
behaviours and operations.

At commit `f70244a`, 91 tests passed and lint was clean. The problems below are in areas those tests do not cover.

## What must be fixed first
Reproduced with fake providers and synthetic text unless marked "code reading".

| Problem | Effect |
|---|---|
| 13 of 17 stress-test emergency phrases not flagged | "na gunde noppi" (my heart pain) is read as a negation |
| Rate limit or conversation cap runs before the safety check | Typed "chest pain" gets "too many requests" |
| Browser request has no timeout (code reading) | Can sit on "Thinking" with no emergency prompt |
| Emergency reply waits for hospital search and voice | The call card is delayed by non-essential work |
| Coordinates are sent to Gemini | The privacy notice does not say so |
| Doctor summary skips the current-consent check | Text reaches the model without current consent |
| Backup restore brings back withdrawn consent and recovery codes | "Delete everything" is partly undone |
| No live backup; device secret not in backups (code reading) | A lost Mac cannot be recovered from |

The 13 of 17 figure comes from phrases chosen to find weaknesses. It is not a real-world miss rate.

## Recommendation
1. **Order:** emergency fixes, then privacy fixes, then timing, then hosting and operations, then device and language
   testing, then streaming.
2. **Hosting:** Mac plus a named Cloudflare Tunnel for a closed beta. The Vercel entry point would not preserve
   consent, history, deletion records or rate limits as the code stands.
3. **Scope:** invite-only, adults, India, about 20 testers.
4. **Streaming:** later. Start by streaming the answer and voice; replace speech recognition only if measurements show
   it is worth it.

**Effort:** about 3 to 5 weeks for one developer before the beta (an estimate), plus waits for clinical, legal and
native-speaker review.

## Beta Ready means
All P0 items accepted; the agreed emergency phrase set passes fully and is clinically reviewed; call buttons appear
even when providers or the network fail; privacy notice matches real data flows; real iPhone and Android tested;
restore drill passed; stable URL with alerts. Full checklist: roadmap section 11.

## Your decisions
Hosting and domain; beta country and size; invite gate; paid Gemini and spend caps; paid test calls; where keys and
backups live; metrics and log retention; naming clinical, legal and language reviewers; adding Playwright for tests.
Details: roadmap section 12.

## Not verified
Live providers, browsers and real phones, load, dependency audit, whether a Vercel deployment is live, and vendor
streaming support.
