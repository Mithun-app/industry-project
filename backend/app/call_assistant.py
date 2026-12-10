"""In-browser voice call assistant and Twilio telephony webhook handlers."""
from __future__ import annotations

import html
import re
from typing import Any

from .assistant import answer_question
from .config import get_twilio_config
from .email_service import send_email_async
from .operations import (
    append_call_turn,
    close_call_session,
    create_call_session,
    get_call_session,
    record_query,
)

_ESCALATION_PATTERN = re.compile(r"\b(escalate|email supervisor|send email|notify supervisor|mail this)\b", re.IGNORECASE)


def _format_spoken_text(result: dict[str, Any]) -> str:
    parts: list[str] = []
    warnings = result.get("safety_warnings") or []
    if warnings:
        first_warning = warnings[0]
        snippet = re.sub(r"\s+", " ", first_warning.get("snippet") or "").strip()
        if snippet:
            parts.append(f"Safety warning from {first_warning.get('source')}: {snippet[:260]}")
    answer = re.sub(r"\s+", " ", result.get("answer") or "").strip()
    if answer:
        parts.append(answer[:420])
    citations = result.get("citations") or []
    if citations:
        sources = ", ".join(dict.fromkeys(c.get("source", "") for c in citations if c.get("source")))
        if sources:
            parts.append(f"Sources cited: {sources}.")
    return " ".join(parts) or "I could not find grounded documentation for that question."


async def process_voice_turn(
    *,
    session_id: str,
    utterance: str,
    plant: str = "Chennai Utilities",
    caller: str = "Operator",
    channel: str = "browser",
) -> dict[str, Any]:
    """Process one spoken operator turn, return spoken answer, and handle voice escalation."""
    session = get_call_session(session_id) or create_call_session(
        session_id=session_id, channel=channel, caller=caller, plant=plant
    )
    append_call_turn(session["id"], "caller", utterance)

    result = await answer_question(utterance, plant=plant if plant.lower() != "all" else None)
    record_query(utterance, f"call_{result['answer_mode']}", result["has_evidence"], plant=plant, role=caller)
    spoken_text = _format_spoken_text(result)
    safety_flagged = bool(result.get("safety_warnings"))
    append_call_turn(session["id"], "assistant", spoken_text, safety_flagged=safety_flagged)

    escalated_email: dict[str, Any] | None = None
    if _ESCALATION_PATTERN.search(utterance):
        escalated_email = await send_email_async(
            category="call_escalation",
            subject=f"[Forge Call Escalation] {plant} — {caller}",
            body=(
                f"Operator {caller} requested escalation during a {channel} call.\n"
                f"Plant: {plant}\n"
                f"Session ID: {session['id']}\n"
                f"Utterance: {utterance}\n\n"
                f"Assistant response:\n{spoken_text}"
            ),
        )

    return {
        "session_id": session["id"],
        "spoken_text": spoken_text,
        "answer": result["answer"],
        "citations": result["citations"],
        "safety_warnings": result["safety_warnings"],
        "has_evidence": result["has_evidence"],
        "escalated_email": escalated_email,
    }


async def finalize_call_session(session_id: str, *, email_summary: bool = True) -> dict[str, Any] | None:
    session = get_call_session(session_id)
    if not session:
        return None
    email_result: dict[str, Any] | None = None
    if email_summary and session.get("turns"):
        lines = [
            f"Call Session ID: {session['id']}",
            f"Channel: {session['channel']} | Caller: {session['caller']} | Plant: {session['plant']}",
            f"Started: {session['started_at']}",
            "",
            "Transcript:",
        ]
        for turn in session["turns"]:
            flag = " [SAFETY]" if turn.get("safety_flagged") else ""
            lines.append(f"- {turn['speaker'].upper()}{flag}: {turn['text']}")
        email_result = await send_email_async(
            category="call_summary",
            subject=f"[Forge Call Transcript] {session['plant']} — {session['caller']}",
            body="\n".join(lines),
        )
    closed = close_call_session(session_id, summary_emailed=bool(email_result))
    if closed is not None:
        closed["email_result"] = email_result
    return closed


def build_twilio_welcome_twiml(gather_url: str, plant: str = "Chennai Utilities") -> str:
    safe_url = html.escape(gather_url, quote=True)
    safe_plant = html.escape(plant)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Gather input="speech" action="{safe_url}" method="POST" speechTimeout="auto" language="en-IN">'
        f"<Say voice=\"alice\">Forge Industrial Voice Assistant for {safe_plant}. "
        "State your equipment question, safety check, or say escalate to email the supervisor.</Say>"
        "</Gather>"
        "<Say voice=\"alice\">No input received. Please call again or use the Forge app.</Say>"
        "</Response>"
    )


def build_twilio_reply_twiml(spoken_text: str, gather_url: str) -> str:
    safe_url = html.escape(gather_url, quote=True)
    safe_text = html.escape(spoken_text)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f"<Say voice=\"alice\">{safe_text}</Say>"
        f'<Gather input="speech" action="{safe_url}" method="POST" speechTimeout="auto" language="en-IN">'
        "<Say voice=\"alice\">Ask another question or hang up to end the call.</Say>"
        "</Gather>"
        "<Say voice=\"alice\">Goodbye.</Say>"
        "</Response>"
    )


async def trigger_outbound_twilio_call(*, to_number: str, webhook_url: str) -> dict[str, Any]:
    cfg = get_twilio_config()
    if not cfg.is_configured:
        raise RuntimeError(
            "Twilio credentials (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_CALLER_NUMBER) are not configured in .env."
        )
    import httpx

    api_url = f"https://api.twilio.com/2010-04-01/Accounts/{cfg.account_sid}/Calls.json"
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(
            api_url,
            auth=(cfg.account_sid, cfg.auth_token),
            data={"To": to_number, "From": cfg.caller_number, "Url": webhook_url},
        )
        response.raise_for_status()
        payload = response.json()
    return {"sid": payload.get("sid"), "status": payload.get("status", "queued"), "to": to_number}
