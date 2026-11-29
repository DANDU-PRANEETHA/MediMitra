# Privacy and regulatory readiness — international (29 Nov 2026)

**Engineering review, not legal advice. Nothing here declares MediMitra compliant with any law.** Every "legal review"
item needs a qualified lawyer in that jurisdiction. Statements about laws other than India's DPDP Rules were not
re-checked against the current legal text in this review; they are a list of what to ask about, not conclusions.

## 1. Data categories: what is deleted, what may be retained, and why
| Category | Contents | Where | On "delete" / "withdraw consent" | Retained, and why |
|---|---|---|---|---|
| Conversation content | Question/answer text, title, language, timestamps | `sessions`, `turns` | Deleted at once (one transaction; secure_delete; WAL truncated) | Nothing in the live DB. Encrypted backups up to 14 days (see below). |
| Identity | HMAC of the cookie token | `sessions.device_id`, `consents`, `recovery_codes` | Removed with the rows above; cookie replaced | — |
| Recovery code | HMAC of the code | `recovery_codes` | Deleted | — |
| Consent record | current consent: identity hash, notice version, time | `consents` | Deleted | — |
| Consent events | notice presented / consent given / consent withdrawn, notice version, time, identity hash; **no content** | `consent_events` | Default: this browser's events erased; one anonymous "withdrawn" row (version, time) kept | Option `CONSENT_AUDIT_AFTER_WITHDRAWAL=true` keeps the pseudonymous trail as proof of consent (DPDP s.6(10); GDPR Art. 7(1)). **Off until legal review and a notice update.** Presented-only rows of visitors who never consented: 30 days. |
| Deletion records | SHA-256 of deleted conversation ids + time; no content, no owner | `data/deletions.jsonl` | Added to | Backup retention + 30 days, so a restore can never resurrect deleted content. |
| Security / operational logs | errors, rate-limit hits with a 10-character one-way IP tag; **no transcripts, replies, codes or tokens** | `data/server.log` (launchd) / console | Not affected | **Proposed policy in OPERATIONS.md §4 (90 days, owner-only access); not yet enforced.** If DPDP Rule 6(1)(e) applies (from ~13 May 2027) security logs may need to be kept one year; GDPR/UK GDPR require minimisation. Product-owner + legal decision. |
| Encrypted backups | Full DB snapshot, Fernet-encrypted | `data/backups/*.db.enc` | Not rewritten; deleted rows stay inside older backups until they expire; restore re-applies the ledger | 14 days (`BACKUP_RETENTION_DAYS`). |
| Audio | Voice recording | memory only | Never stored | — |
| Location | GPS or typed place | per request to OpenStreetMap / Google | Not stored on the server (kept in the browser's localStorage) | — |
| Processor copies | Text/audio sent to Sarvam, Gemini; places to map services | providers | Not reachable by our delete | Per each provider's terms (Gemini unpaid tier may retain and use content — see §4). |

## 2. India — DPDP Act 2023 and DPDP Rules 2025 (G.S.R. 846(E), 13 Nov 2025)
Verified from the Rules text (MeitY copy of the Gazette notification).

**Commencement (Rule 1):** Rules 1, 2 and 17–21 on publication (13 Nov 2025). **Rule 4** one year after publication
(~13 Nov 2026). **Rules 3, 5–16, 22 and 23** eighteen months after publication (~13 May 2027). Day-level dates are our
calculation from "one year" / "eighteen months".

**Corrections to the earlier version of this document:**
- **Rule 4 concerns Consent Managers** (registration and obligations). It is in force but does not by itself impose
  duties on MediMitra unless MediMitra works with a registered Consent Manager.
- **Rule 6 is reasonable security safeguards.** Rule 6(1)(e) requires, "for enabling the detection of unauthorised
  access, its investigation, remediation ... and continued processing", retaining "such logs and personal data for a
  period of one year" unless another law requires otherwise. This is the security-log retention provision. How far
  "personal data" in 6(1)(e) reaches (e.g. whether it requires keeping content a user asked to delete) — legal review.
- **Rule 8(3)** requires retaining personal data, associated traffic data and other logs of processing for a minimum
  of one year "for the purposes as specified in the Seventh Schedule". The Seventh Schedule lists: use by the State in
  the interest of sovereignty/integrity/security; use by the State to perform functions or meet obligations under law;
  and assessment for notifying Significant Data Fiduciaries. It is tied to those purposes; it is **not** read here as
  a general requirement to keep every health conversation for a year. The earlier version overstated it. The exact
  interaction with user-requested erasure — legal review.
- The Third Schedule erasure periods apply to large e-commerce, online gaming and social media intermediaries, not to
  a health assistant.

| Area | Current state | Gap / legal review |
|---|---|---|
| Notice (Rule 3, from ~May 2027) | Short + full notice, versioned, re-consent on change | Itemised wording; Telugu/Hindi versions; how to complain to the Board; **grievance contact not filled** |
| Consent | Checkbox, recorded with version/time; withdrawal deletes everything | Standard for health-related text; proof of consent after withdrawal (§1) |
| Children (Rule 10) | Self-declared 18+ | No verifiable parental consent |
| Security (Rule 6) | Hashed identities/codes, HttpOnly/Secure cookie, CSRF, rate limits, encrypted backups | Log retention policy; access control on the Mac; processor contract clauses |
| Breach (Rule 7) | No procedure | Written plan: affected people and Board "without delay"; detailed report within 72 hours |
| Cross-border (Rule 15) | Notice says processing may happen outside India | Watch for government restrictions |

## 3. United Kingdom — UK GDPR and Data Protection Act 2018 (legal review)
- Health information is special-category data: needs an Article 6 lawful basis **and** an Article 9 condition
  (likely explicit consent). Current checkbox wording may not be "explicit consent".
- A Data Protection Impact Assessment is likely expected for health data offered to the public.
- Rights: access, erasure, rectification, portability (no export feature yet), objection.
- Cookies (PECR): the identity cookie is arguably "strictly necessary" for the service the person asked for; confirm.
- International transfers from the UK to India (server) and to US processors need a transfer mechanism.
- Registration/fee with the ICO; privacy notice contact; possibly a UK representative if the operator has no UK
  establishment.
- Medical-device question: software that assesses symptoms may be a medical device (MHRA).

## 4. European Economic Area — GDPR (legal review)
- Same Article 6 + Article 9 analysis; DPIA; records of processing; processor agreements (Art. 28).
- **Article 27 EU representative** may be needed if the service targets people in the EU without an EU establishment.
- Transfers to India/US: adequacy decision or SCCs + transfer assessment.
- ePrivacy cookie rules per member state.
- EU MDR may classify symptom-assessing software as a medical device.
- The country configuration does not yet include any EEA country, so EU users currently see "call your local
  emergency number" (112 is the EU-wide number per the European Commission, but it is not configured until each
  country module is added and checked).

## 5. United States (legal review)
- HIPAA probably does not apply (MediMitra is not a covered entity or business associate) — confirm.
- **FTC Act s.5** (deceptive/unfair practices: privacy claims must be accurate) and the **FTC Health Breach
  Notification Rule** (may cover apps holding consumer health information) — confirm applicability.
- **State consumer-health-data laws** (e.g. Washington My Health My Data Act, Nevada, Connecticut) can require
  separate consent, a consumer-health-data privacy policy and deletion rights regardless of company size.
- State comprehensive privacy laws (e.g. California CCPA/CPRA) depend on thresholds.
- Children under 13: COPPA.
- 988 and 911 are listed only as contacts; MediMitra does not connect calls.
- FDA: general wellness vs. clinical decision support vs. device — confirm.

## 6. Other intended markets
Not configured. Before opening a country: verify emergency and helpline numbers on official sources (add a region
module), check its data-protection law, health-advice/telemedicine rules, cross-border transfer rules, and language
support (see `app/languages.py`).

## 7. Processors and transfers (all markets)
- **Google Gemini:** Google's terms (effective 23 Mar 2026) say unpaid-service content may be used to improve Google
  products and read by human reviewers, and tell users not to submit sensitive or personal information to unpaid
  services. **The key in use is on a quota-limited tier: use a paid key before any real user.** Paid tier: not used for
  product improvement; logged for a limited period for abuse detection; may be stored/cached in any country.
- **Sarvam AI:** policy says personal data may be processed outside India; API content is governed by a separate DPA
  (not signed).
- **Cloudflare** (tunnel/TLS), **OpenStreetMap Nominatim** / **Google Maps** (place lookups).
- No data processing agreements are in place.

## 8. Outstanding matters for qualified legal review
1. Lawful basis / explicit consent for health-related text in each market; adequacy of the consent checkbox.
2. Whether user-controlled indefinite retention is permitted, and DPDP Rule 6(1)(e) / 8(3) interaction with erasure.
3. Keeping a minimal proof-of-consent record after withdrawal.
4. Security-log retention period (currently unmanaged).
5. Children: age assurance and parental consent (DPDP Rule 10, UK/EU age rules, COPPA).
6. Grievance officer / DPO / UK and EU representatives; published contact details.
7. Processor agreements (Sarvam, Google, Cloudflare) and international transfer mechanisms.
8. Breach-response procedure covering DPDP (72 h report), UK/EU GDPR (72 h to regulator), US state/FTC rules.
9. Medical-device / health-advice regulation per market (CDSCO, MHRA, EU MDR, FDA).
10. Cookie consent requirements for the identity cookie under PECR / ePrivacy.
