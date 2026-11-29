"""Release readiness gate: lists what still blocks calling a deployment production-ready.

Nothing here can make the service "compliant"; it only checks operator configuration that must exist before real
users are invited beyond a controlled private beta. Run:  .venv/bin/python -m app.admin readiness
"""
from __future__ import annotations

from pathlib import Path

from app.config import Settings


def blockers(s: Settings) -> list[str]:
    out: list[str] = []
    if not s.grievance_contact.strip():
        out.append("GRIEVANCE_CONTACT is not set: the privacy notice has no contact for questions or complaints.")
    if not (s.backup_key or Path(s.backup_key_file).expanduser().exists()):
        out.append("No backup key: encrypted backups are not possible (python -m app.admin genkey, then store a copy "
                   "off this machine).")
    if not s.gemini_paid_tier:
        out.append("GEMINI_PAID_TIER is not confirmed: unpaid Gemini terms allow content to be used for product "
                   "improvement and human review; do not use with real health questions.")
    if not s.ai_ready:
        out.append("GEMINI_API_KEY is not set.")
    if not s.voice_ready:
        out.append("SARVAM_API_KEY is not set.")
    if not s.device_secret and not (s.data_dir / ".device_secret").exists():
        out.append("No device secret yet (created on first start; back up data/.device_secret).")
    return out


def production_ready(s: Settings) -> bool:
    return not blockers(s)
